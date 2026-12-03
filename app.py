"""Streamlit interface for the Northstar internal assistant."""

import json
import os
import time
import uuid
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from company_assistant.api import EMPLOYEES
from company_assistant.feedback import REASONS, record_feedback
from company_assistant.llm import GROQ_MODELS, ollama_models
from company_assistant.models import Answer
from company_assistant.service import AssistantService, state_dir

METHODS = {  # label, explanation
    "hybrid": ("Hybrid", "Words + meaning (fused by rank), then the agent. Default."),
    "semantic": ("Semantic", "Meaning only (MiniLM + Qdrant), then the agent."),
    "lexical": ("Lexical", "Word overlap only. Baseline without a model: never says \"I don't know\"."),
}

STATUS_NOTICE = {
    # Polaris's own voice: honest, humble, discreet and polite.
    "insufficient_evidence": (st.info, "I looked, but none of the sources you can see answer this. "
                                       "I'd rather tell you than guess."),
    "forbidden": (st.warning, "That one is restricted for your role, so I can't open it for you."),
    "error": (st.error, "I couldn't produce an answer I can stand behind. The trace shows why."),
}


@st.cache_resource
def get_service() -> AssistantService:
    """One service per Streamlit server: one index folder and one action store."""
    load_dotenv(Path(__file__).resolve().parent / ".env")
    return AssistantService(
        state_dir() / "index" / "streamlit",
        actions_path=state_dir() / "actions",
        live_repository=os.getenv("GITHUB_REPOSITORY"),
    )


def render_approval(proposal_id: str) -> None:
    """Approval controls, separate from the chat input; only the requester can decide."""
    proposal = get_service().actions.proposals.get(proposal_id)
    if proposal is None:
        return
    st.markdown(f"**Action status:** `{proposal.status}`")
    if proposal.status != "pending_approval":
        return
    st.caption("Check the draft before approving: the model can get facts wrong.")
    employee = EMPLOYEES[st.session_state.employee_id]
    actions = get_service().actions
    try:
        with st.form(f"edit-{proposal_id}"):
            title = st.text_input("Title", value=str(proposal.payload["title"]))
            body = st.text_area("Body", value=str(proposal.payload["body"]))
            if st.form_submit_button("Save edit"):
                actions.edit(proposal_id, employee, title, body)
                st.rerun()
        approve, reject = st.columns(2)
        if approve.button("Approve", key=f"approve-{proposal_id}", type="primary"):
            actions.approve(proposal_id, employee)
            st.rerun()
        if reject.button("Reject", key=f"reject-{proposal_id}"):
            actions.reject(proposal_id, employee)
            st.rerun()
    except (PermissionError, ValueError) as error:
        st.error(str(error))


def render_feedback(answer_id: str, answer: Answer) -> None:
    """Saved on the thumb click (a separate send button lost votes in user testing).

    A thumbs-down can add an optional fixed reason; the latest record per answer counts.
    Stores no conversation text.
    """
    st.caption("Was I helpful?")
    rating = st.feedback("thumbs", key=f"rating-{answer_id}")
    if rating is None:
        return
    reason = None
    if rating == 0:
        reason = st.selectbox("What was wrong? (optional)", [None, *REASONS], key=f"reason-{answer_id}")
    if st.session_state.rated.get(answer_id) != (rating, reason):
        record_feedback(answer_id, rating == 1, reason, answer.retrieval_mode,
                        state_dir() / "feedback" / "feedback.jsonl")
        st.session_state.rated[answer_id] = (rating, reason)
    st.caption("Thanks! I saved your feedback.")


@st.cache_data(ttl=60, show_spinner=False)
def model_catalog() -> dict[tuple[str, str], str]:
    """Where the agent can run, with model sizes: Groq cloud (key set) and a local Ollama."""
    cloud = {("groq", name): size for name, size in GROQ_MODELS.items()} if os.getenv("GROQ_API_KEY") else {}
    return cloud | {("ollama", name): size for name, size in ollama_models().items()}


def describe(choice: tuple[str, str]) -> str:
    provider, name = choice
    where = "local (Ollama)" if provider == "ollama" else f"{provider.capitalize()} cloud"
    return f"{name.split('/')[-1]} · {model_catalog().get(choice, '?')} · {where}"


def narrate(trace: list[str]) -> list[str]:
    """Polaris tells, in its own words, what it did; the raw trace stays available below."""
    said = []
    for step in trace:
        if step.startswith("Tool call: "):
            tool, _, args = step.removeprefix("Tool call: ").partition("(")
            try:  # the trace stores the tool arguments as JSON followed by ")"
                query = json.loads(args[:-1]) if args.endswith(")") else {}
            except ValueError:
                query = {}
            said.append({
                "search_company_knowledge": f"🔎 I searched company knowledge for “{query.get('query', '')}”.",
                "search_work_items": f"🗂️ I looked through work items for “{query.get('query', '')}”.",
                "get_support_case": f"🗄️ I looked up {query.get('case_id', 'the case')} in the support database.",
                "propose_action": "📝 I drafted an action for you to approve.",
            }.get(tool, f"🧰 I used {tool}."))
        elif step.startswith("Evidence validation passed"):
            said.append("✅ I checked that every source I cite is real and allowed for you.")
        elif step.startswith("Rejected:"):
            said.append("⚠️ My draft failed my own source check, so I held it back.")
        elif "not live" in step:
            said.append("📦 GitHub was not reachable, so I used the local export.")
        elif step.startswith("Loaded") and "live GitHub" in step:
            said.append("🌐 I read the latest issues from live GitHub.")
        elif step.startswith("Lexical baseline selected"):
            said.append("🔤 Baseline mode: I only matched words, without my model.")
        elif step.startswith("Agent unavailable"):
            said.append("😕 My model was not available, so I fell back to word matching.")
    return said or ["🤔 I worked through your question."]


def typing(text: str):
    """Let Polaris 'type' its answer, word by word."""
    for word in text.split(" "):
        yield word + " "
        time.sleep(0.025)


def render_answer(answer: Answer, answer_id: str, run_on: str | None = None) -> None:
    """Render the complete answer so citations survive Streamlit reruns."""

    # the lexical baseline never calls a model; an agent failure also falls back to it
    model = "none" if answer.retrieval_mode == "lexical" else f"`{run_on or 'default'}`"
    st.caption(f"Status: `{answer.status}` | Retrieval: `{answer.retrieval_mode}` | Model: {model}")
    if answer.status in STATUS_NOTICE:
        show, message = STATUS_NOTICE[answer.status]
        show(message)
    if any("not live" in step for step in answer.trace):
        st.warning("GitHub data is not live. " + next(s for s in answer.trace if "not live" in s))
    st.markdown(answer.text)
    if answer.citations:
        with st.expander(f":material/menu_book: Where I found this ({len(answer.citations)})"):
            for citation in answer.citations:
                date = citation.occurred_at.date().isoformat() if citation.occurred_at else "No date"
                name = f"**{citation.source_id}**"
                if citation.source_path.startswith("https://"):
                    name = f"[{citation.source_id}]({citation.source_path})"  # opens the live issue
                st.markdown(f"- {name} - {citation.title} (`{citation.source_type}`, {date})")
    with st.expander(":material/route: How I worked this out"):
        for line in narrate(answer.trace):
            st.markdown(line)
        st.caption("Technical trace")
        for step in answer.trace:
            st.caption(f"- {step}")
    if answer.action_proposal:
        st.warning("I've drafted this for you. Nothing happens until you approve it.", icon=":material/edit_note:")
        st.markdown(f"**Action:** {answer.action_proposal.action_type}")
        st.markdown(f"**Destination:** {answer.action_proposal.destination}")
        render_approval(answer.action_proposal.proposal_id)
    render_feedback(answer_id, answer)


LOGO = Path(__file__).resolve().parent / "assets" / "polaris-logo.svg"
AVATAR = str(LOGO.with_name("polaris-avatar.svg"))  # Polaris's face in the chat
TALKING = str(LOGO.with_name("polaris-talking.svg"))  # same face, mouth moves while an answer types out
st.set_page_config(page_title="Polaris · Northstar Labs", page_icon=str(LOGO), layout="centered")
st.logo(str(LOGO), size="large")
with st.sidebar:
    st.subheader(":material/badge: Signed in (demo)")
    with st.container(border=True):
        employee_id = st.radio(  # click-only: no free-text field next to "signed in"
            "Switch profile", options=list(EMPLOYEES),
            format_func=lambda key: EMPLOYEES[key].display_name,
        )
        employee = EMPLOYEES[employee_id]
        st.badge(employee.role, icon=":material/person:", color="blue")
        st.caption("Choosing a profile is impersonation for the demo, not authentication.")

# A new profile starts a new conversation, so one employee's answers never reach another.
if st.session_state.get("employee_id") != employee_id:
    st.session_state.employee_id = employee_id
    st.session_state.messages = []
st.session_state.setdefault("rated", {})

st.title("Polaris")
st.caption(f"Signed in as **{employee.display_name}** · Northstar Labs internal assistant")

with st.sidebar:

    st.subheader(":material/manage_search: Retrieval method")
    mode = st.segmented_control(
        "Retrieval method", list(METHODS), format_func=lambda key: METHODS[key][0],
        default="hybrid", required=True, label_visibility="collapsed", width="stretch",
    )
    st.caption(METHODS[mode][1])

    st.subheader(":material/dns: Where it runs")
    choices = list(model_catalog())
    configured = (os.getenv("LLM_PROVIDER", "groq"), os.getenv("GROQ_MODEL", next(iter(GROQ_MODELS))))
    choice = st.radio(
        "Agent model", choices, format_func=describe, disabled=mode == "lexical",
        index=choices.index(configured) if configured in choices else 0,
    ) if choices else None
    if not any(provider == "ollama" for provider, _ in choices):
        st.caption("Start Ollama on this computer to list local models here.")
    local = choice is not None and choice[0] == "ollama"
    with st.container(border=True):
        if mode == "lexical" or choice is None:
            model_state = ":gray-badge[Not used]"
        else:
            model_state = ":green-badge[Local]" if local else f":orange-badge[{choice[0].capitalize()} cloud]"
        size = model_catalog().get(choice, "") if choice else ""
        st.markdown(f":material/smart_toy: **Agent model** {model_state}  \n`{choice[1] if choice else 'none'}` · {size}")
        st.markdown(":material/hub: **Embeddings** :green-badge[Local]  \n`all-MiniLM-L6-v2` · 22M params")
        st.markdown(":material/database: **Vector index** :green-badge[Local]  \nQdrant, one local folder")
        if mode != "lexical" and choice:
            st.caption("Questions stay on this computer; small local models make more tool mistakes."
                       if local else f"Questions and retrieved text are sent to {choice[0].capitalize()}.")

    st.subheader(":material/sync: Data")
    with st.container(border=True):
        synced = get_service().index.last_indexed()
        st.markdown(f"**Index synced**  \n{synced.replace('T', ' ')[:16] + ' UTC' if synced else 'not yet'}")
        repo = get_service().live_repository
        st.markdown(f"**Live GitHub**  \n[{repo}](https://github.com/{repo})" if repo else "**Live GitHub**  \nnot configured")

    with st.expander(":material/star: Meet Polaris"):
        st.image(AVATAR, width=72)
        st.markdown(
            "Named after the North Star, the star that shows the way.\n\n"
            "- **Honest:** every fact comes with its source\n"
            "- **Humble:** says \"I don't know\" instead of guessing\n"
            "- **Discreet:** never opens what your role may not see\n"
            "- **Polite:** asks before doing anything for you"
        )

    if mode == "lexical":
        st.warning("No model, no tools, no approvals. It lists matching evidence and never abstains.",
                   icon=":material/warning:", title="Baseline mode")
    else:
        st.info("The agent cites its sources. Actions are only proposed and run after your approval.",
                icon=":material/verified_user:", title="Agent mode")

for message in st.session_state.messages:
    with st.chat_message(message["role"], avatar=AVATAR if message["role"] == "assistant" else None):
        if message["role"] == "user":
            st.markdown(message["content"])
        else:
            render_answer(Answer.model_validate(message["answer"]), message["answer_id"], message.get("run_on"))

question = st.chat_input("Ask Polaris about projects, customers, policies or work items")
if not question:  # big Polaris listens while you type; past turns above keep the small avatar
    face, words = st.columns([1, 5], vertical_alignment="center")
    face.image(AVATAR, width=130)
    if st.session_state.messages:
        words.markdown("Anything else I can help with? I'm listening. 🙂")
    else:
        words.markdown(f"Hi {employee.display_name.split()[0]}! I'm **Polaris**, your guide through "
                       "Northstar's knowledge. Ask me about customers, projects, policies or work items.  \n"
                       "I'll always show where I found things, and I'll tell you when I don't know. ✨")
else:
    history = [  # short-term context: the last three exchanges of this employee's conversation
        {"role": m["role"], "content": m.get("content") or m["answer"]["text"]}
        for m in st.session_state.messages[-6:]
    ]
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)
    face, words = st.columns([1, 5])  # big talking Polaris while the answer is live; the redraw shrinks it
    face.image(TALKING, width=130)
    with words:
        with st.status(":shimmer[Polaris is thinking...]", type="compact", expanded=True) as status:
            answer = get_service().ask(question, EMPLOYEES[employee_id], history=history, mode=mode,
                                       provider=choice[0] if choice else None,
                                       model_name=choice[1] if choice else None)
            for line in narrate(answer.trace):
                st.markdown(line)
                time.sleep(0.3)
            status.update(label="Here's how I worked it out", expanded=False,
                          state="error" if answer.status == "error" else "complete")
        st.write_stream(typing(answer.text))
    st.session_state.messages.append(
        {"role": "assistant", "answer": answer.model_dump(mode="json"), "answer_id": uuid.uuid4().hex[:12],
         "run_on": describe(choice) if choice else None}
    )
    st.rerun()

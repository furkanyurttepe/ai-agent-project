"""Streamlit interface for the Northstar internal assistant."""

import os
import uuid
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from company_assistant.api import EMPLOYEES
from company_assistant.feedback import REASONS, record_feedback
from company_assistant.llm import PROVIDERS
from company_assistant.models import Answer
from company_assistant.service import AssistantService, state_dir

METHODS = {
    "hybrid": "Hybrid: words + meaning, then the agent (default)",
    "semantic": "Semantic: meaning only (MiniLM + Qdrant), then the agent",
    "lexical": "Lexical baseline: word overlap only, no model",
}

STATUS_NOTICE = {
    "insufficient_evidence": (st.info, "No permitted evidence answers this. Nothing was guessed."),
    "forbidden": (st.warning, "This information is restricted for your role."),
    "error": (st.error, "No reliable answer was produced. See the trace for the reason."),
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
    st.caption("Feedback saved.")


def chat_model() -> tuple[str, str]:
    """The configured provider and model name (never the key)."""
    provider = os.getenv("LLM_PROVIDER", "groq").strip().lower()
    return provider, os.getenv(f"{provider.upper()}_MODEL", PROVIDERS.get(provider, ("", "?"))[1])


def render_answer(answer: Answer, answer_id: str) -> None:
    """Render the complete answer so citations survive Streamlit reruns."""

    used_model = answer.retrieval_mode != "lexical"  # the lexical baseline never calls a model
    provider, model = chat_model()
    st.caption(f"Status: `{answer.status}` | Retrieval: `{answer.retrieval_mode}` | "
               f"Model: `{model}` on {provider.capitalize()}" if used_model else
               f"Status: `{answer.status}` | Retrieval: `lexical` | Model: none")
    if answer.status in STATUS_NOTICE:
        show, message = STATUS_NOTICE[answer.status]
        show(message)
    if any("not live" in step for step in answer.trace):
        st.warning("GitHub data is not live. " + next(s for s in answer.trace if "not live" in s))
    st.markdown(answer.text)
    if answer.citations:
        with st.expander(f"Sources ({len(answer.citations)})"):
            for citation in answer.citations:
                date = citation.occurred_at.date().isoformat() if citation.occurred_at else "No date"
                name = f"**{citation.source_id}**"
                if citation.source_path.startswith("https://"):
                    name = f"[{citation.source_id}]({citation.source_path})"  # opens the live issue
                st.markdown(f"- {name} - {citation.title} (`{citation.source_type}`, {date})")
    with st.expander("Execution trace"):
        for step in answer.trace:
            st.markdown(f"- {step}")
    if answer.action_proposal:
        st.warning("Action awaiting separate approval")
        st.markdown(f"**Action:** {answer.action_proposal.action_type}")
        st.markdown(f"**Destination:** {answer.action_proposal.destination}")
        render_approval(answer.action_proposal.proposal_id)
    render_feedback(answer_id, answer)


st.set_page_config(page_title="Northstar Assistant", page_icon="N", layout="centered")
st.title("Northstar Internal Assistant")
st.caption("Permission-aware company knowledge prototype")

employee_id = st.selectbox(
    "Fictional employee profile",
    options=list(EMPLOYEES),
    format_func=lambda key: f"{EMPLOYEES[key].display_name} - {EMPLOYEES[key].role}",
)

# A new profile starts a new conversation, so one employee's answers never reach another.
if st.session_state.get("employee_id") != employee_id:
    st.session_state.employee_id = employee_id
    st.session_state.messages = []
st.session_state.setdefault("rated", {})

with st.sidebar:
    st.header("Prototype status")
    employee = EMPLOYEES[employee_id]
    st.markdown(f"**Signed in as (demo):** {employee.display_name}  \n**Role:** `{employee.role}`")
    st.caption("Profile selection is impersonation for the demo, not authentication.")
    st.markdown(f"**Index last synced:** {get_service().index.last_indexed() or 'not yet'}")
    st.markdown(f"**Live GitHub source:** {get_service().live_repository or 'not configured'}")

    st.header("Retrieval method")
    mode = st.radio("Search with", list(METHODS), format_func=METHODS.get, label_visibility="collapsed")

    st.header("Where it runs")
    provider, model = chat_model()
    st.markdown(
        f"- **Agent model:** `{model}` on **{provider.capitalize()}** (cloud). "
        "Questions and retrieved text are sent there.\n"
        "- **Embeddings:** `all-MiniLM-L6-v2`, local on this computer\n"
        "- **Vector index:** Qdrant, a local folder\n"
        "- **Lexical baseline:** no model, runs locally"
    )
    if mode == "lexical":
        st.warning("Baseline mode: no model, no tools, no approvals. It lists evidence and never abstains.")
    else:
        st.info("A tool-using agent answers and cites its sources. "
                "Actions are only proposed; they run after your separate approval.")

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        if message["role"] == "user":
            st.markdown(message["content"])
        else:
            render_answer(Answer.model_validate(message["answer"]), message["answer_id"])

if question := st.chat_input("Ask about projects, customers, policies, or work items"):
    history = [  # short-term context: the last three exchanges of this employee's conversation
        {"role": m["role"], "content": m.get("content") or m["answer"]["text"]}
        for m in st.session_state.messages[-6:]
    ]
    st.session_state.messages.append({"role": "user", "content": question})
    with st.spinner("Searching permitted sources..."):
        answer = get_service().ask(question, EMPLOYEES[employee_id], history=history, mode=mode)
    st.session_state.messages.append(
        {"role": "assistant", "answer": answer.model_dump(mode="json"), "answer_id": uuid.uuid4().hex[:12]}
    )
    st.rerun()

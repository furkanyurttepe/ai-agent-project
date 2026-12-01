"""Minimal supplied interface for the Northstar internal assistant project."""

import os
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from company_assistant.api import EMPLOYEES
from company_assistant.models import Answer
from company_assistant.service import AssistantService


@st.cache_resource
def get_service() -> AssistantService:
    """One service per Streamlit server: one index folder and one action store."""
    load_dotenv(Path(__file__).resolve().parent / ".env")
    return AssistantService(Path("data/index/streamlit"), live_repository=os.getenv("GITHUB_REPOSITORY"))


def render_approval(proposal_id: str) -> None:
    """Approval controls, separate from the chat input; only the requester can decide."""
    proposal = get_service().actions.proposals.get(proposal_id)
    if proposal is None:
        return
    st.markdown(f"**Action status:** `{proposal.status}`")
    if proposal.status != "pending_approval":
        return
    approve, reject = st.columns(2)
    employee = EMPLOYEES[st.session_state.employee_id]
    try:
        if approve.button("Approve", key=f"approve-{proposal_id}"):
            get_service().actions.approve(proposal_id, employee)
            st.rerun()
        if reject.button("Reject", key=f"reject-{proposal_id}"):
            get_service().actions.reject(proposal_id, employee)
            st.rerun()
    except (PermissionError, ValueError) as error:
        st.error(str(error))


def render_answer(answer: Answer) -> None:
    """Render the complete answer so citations survive Streamlit reruns."""

    st.caption(f"Status: `{answer.status}` | Retrieval: `{answer.retrieval_mode}`")
    st.markdown(answer.text)
    if answer.citations:
        with st.expander("Sources"):
            for citation in answer.citations:
                date = (
                    citation.occurred_at.date().isoformat()
                    if citation.occurred_at
                    else "No date"
                )
                st.markdown(
                    f"- **{citation.source_id}** - {citation.title} "
                    f"(`{citation.source_type}`, {date})"
                )
    with st.expander("Execution trace"):
        for step in answer.trace:
            st.markdown(f"- {step}")
    if answer.action_proposal:
        st.warning("Action awaiting separate approval")
        st.markdown(f"**Action:** {answer.action_proposal.action_type}")
        st.markdown(f"**Destination:** {answer.action_proposal.destination}")
        st.json(answer.action_proposal.payload)
        render_approval(answer.action_proposal.proposal_id)


st.set_page_config(page_title="Northstar Assistant", page_icon="N", layout="centered")
st.title("Northstar Internal Assistant")
st.caption("Permission-aware company knowledge prototype")

employee_id = st.selectbox(
    "Fictional employee profile",
    options=list(EMPLOYEES),
    format_func=lambda key: f"{EMPLOYEES[key].display_name} - {EMPLOYEES[key].role}",
)

with st.sidebar:
    st.header("Prototype status")
    st.info(
        "A tool-using agent answers with hybrid retrieval and cites its sources. "
        "Actions are only proposed; they run after your separate approval."
    )

# A new profile starts a new conversation, so one employee's answers never reach another.
if st.session_state.get("employee_id") != employee_id:
    st.session_state.employee_id = employee_id
    st.session_state.messages = []

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        if message["role"] == "user":
            st.markdown(message["content"])
        else:
            render_answer(Answer.model_validate(message["answer"]))

if question := st.chat_input("Ask about projects, customers, policies, or work items"):
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    history = [  # short-term context: the last three exchanges of this employee's conversation
        {"role": m["role"], "content": m.get("content") or m["answer"]["text"]}
        for m in st.session_state.messages[-7:-1]
    ]
    with st.spinner("Searching permitted sources..."):
        answer = get_service().ask(question, EMPLOYEES[employee_id], history=history)
    with st.chat_message("assistant"):
        render_answer(answer)
    st.session_state.messages.append(
        {"role": "assistant", "answer": answer.model_dump(mode="json")}
    )

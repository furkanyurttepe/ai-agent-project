"""FastAPI boundary for the internal assistant application layer."""

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field

from company_assistant.feedback import record_feedback
from company_assistant.models import ActionProposal, Answer, EmployeeContext, EmployeeRole, RetrievalMode
from company_assistant.service import AssistantService, state_dir

app = FastAPI(title="Polaris: Northstar Labs internal assistant", version="0.1.0")

EMPLOYEES = {
    "maya": EmployeeContext(
        employee_id="maya", display_name="Maya Chen", role="customer_success"
    ),
    "leo": EmployeeContext(
        employee_id="leo", display_name="Leo Martins", role="engineering"
    ),
    "priya": EmployeeContext(
        employee_id="priya", display_name="Priya Shah", role="people_operations"
    ),
    "omar": EmployeeContext(
        employee_id="omar", display_name="Omar Haddad", role="finance"
    ),
}


class AskRequest(BaseModel):
    question: str = Field(min_length=1)
    employee_id: str
    conversation_id: str | None = None
    mode: RetrievalMode = Field(
        default="hybrid",
        description="hybrid or semantic: the agent answers; lexical: word-overlap baseline, no model",
    )


class HealthResponse(BaseModel):
    status: str
    employee_roles: list[EmployeeRole]


@app.get("/health")
def health() -> HealthResponse:
    """Return a small readiness response without calling a model."""

    return HealthResponse(
        status="ok",
        employee_roles=[
            "customer_success",
            "engineering",
            "people_operations",
            "finance",
        ],
    )


@lru_cache(maxsize=1)
def service() -> AssistantService:
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    return AssistantService(
        state_dir() / "index" / "api",
        actions_path=state_dir() / "actions",
        live_repository=os.getenv("GITHUB_REPOSITORY"),
    )


def _employee(employee_id: str) -> EmployeeContext:
    employee = EMPLOYEES.get(employee_id)
    if employee is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unknown employee profile.")
    return employee


@app.post("/ask", response_model=Answer)
def ask(request: AskRequest) -> Answer:
    """Answer for one known fictional employee with the chosen retrieval method."""

    return service().ask(request.question, _employee(request.employee_id), mode=request.mode)


class DecisionRequest(BaseModel):
    employee_id: str


class EditRequest(DecisionRequest):
    title: str = Field(min_length=1)
    body: str


def _decide(decision, proposal_id: str, employee_id: str, *args: str) -> ActionProposal:
    """Approval is a separate request from /ask, made by the requesting employee."""
    try:
        return decision(proposal_id, _employee(employee_id), *args)
    except KeyError as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown proposal.") from error
    except PermissionError as error:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error


@app.post("/actions/{proposal_id}/approve", response_model=ActionProposal)
def approve(proposal_id: str, request: DecisionRequest) -> ActionProposal:
    return _decide(service().actions.approve, proposal_id, request.employee_id)


@app.post("/actions/{proposal_id}/reject", response_model=ActionProposal)
def reject(proposal_id: str, request: DecisionRequest) -> ActionProposal:
    return _decide(service().actions.reject, proposal_id, request.employee_id)


class FeedbackRequest(BaseModel):
    answer_id: str = Field(min_length=1, max_length=64)
    useful: bool
    reason: str | None = None
    retrieval_mode: RetrievalMode = "hybrid"


@app.post("/feedback")
def feedback(request: FeedbackRequest) -> dict[str, object]:
    """Store one rating with a fixed reason category; never the conversation."""
    try:
        return record_feedback(request.answer_id, request.useful, request.reason, request.retrieval_mode,
                               state_dir() / "feedback" / "feedback.jsonl")
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from error


@app.post("/actions/{proposal_id}/edit", response_model=ActionProposal)
def edit(proposal_id: str, request: EditRequest) -> ActionProposal:
    return _decide(service().actions.edit, proposal_id, request.employee_id, request.title, request.body)

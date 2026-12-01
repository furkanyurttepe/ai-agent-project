"""Human approval boundary: the agent may only propose; a person approves elsewhere."""

import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from company_assistant.models import ActionProposal, EmployeeContext

ACTIONS_PATH = Path("data/actions")
# Who may request a team issue; People Operations has no work-item workflow here.
ACTION_ROLES = {"customer_success", "engineering", "finance"}
DESTINATION = "GitHub issue in the team repository (simulated: written to outbox.jsonl)"


class ActionStore:
    """Holds proposals and writes every state change to an append-only audit log."""

    def __init__(self, path: Path = ACTIONS_PATH, executor: Callable[[ActionProposal], None] | None = None):
        path.mkdir(parents=True, exist_ok=True)
        self.audit_path = path / "audit.jsonl"
        self.outbox_path = path / "outbox.jsonl"
        self.executor = executor or self._write_outbox
        self.proposals: dict[str, ActionProposal] = {}

    def _log(self, event: str, proposal: ActionProposal, employee: EmployeeContext, detail: str = "") -> None:
        record = {
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
            "event": event,
            "proposal_id": proposal.proposal_id,
            "status": proposal.status,
            "by": employee.employee_id,
            "detail": detail,
        }
        with self.audit_path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(record) + "\n")

    def _write_outbox(self, proposal: ActionProposal) -> None:
        with self.outbox_path.open("a", encoding="utf-8") as file:
            file.write(proposal.model_dump_json() + "\n")

    def propose(self, employee: EmployeeContext, title: str, body: str) -> ActionProposal:
        if employee.role not in ACTION_ROLES:
            raise PermissionError("This role cannot request actions.")
        proposal = ActionProposal(
            proposal_id=f"ACT-{uuid.uuid4().hex[:8]}",
            action_type="create_github_issue",
            destination=DESTINATION,
            payload={"title": title, "body": body},
            requested_by=employee.employee_id,
        )
        self.proposals[proposal.proposal_id] = proposal
        self._log("proposed", proposal, employee)
        return proposal

    def _pending_for(self, proposal_id: str, employee: EmployeeContext) -> ActionProposal:
        """Recheck identity and state immediately before any decision."""
        proposal = self.proposals[proposal_id]
        if proposal.status != "pending_approval":
            raise ValueError(f"{proposal_id} is {proposal.status}, not pending.")
        if employee.employee_id != proposal.requested_by or employee.role not in ACTION_ROLES:
            self._log("refused", proposal, employee, "approver is not the requester or lacks the role")
            raise PermissionError("Only the requesting employee can decide on this action.")
        return proposal

    def edit(self, proposal_id: str, employee: EmployeeContext, title: str, body: str) -> ActionProposal:
        proposal = self._pending_for(proposal_id, employee)
        proposal.payload = {"title": title, "body": body}
        self._log("edited", proposal, employee)
        return proposal

    def reject(self, proposal_id: str, employee: EmployeeContext) -> ActionProposal:
        proposal = self._pending_for(proposal_id, employee)
        proposal.status = "rejected"
        self._log("rejected", proposal, employee)
        return proposal

    def approve(self, proposal_id: str, employee: EmployeeContext) -> ActionProposal:
        proposal = self._pending_for(proposal_id, employee)
        proposal.status = "approved"
        self._log("approved", proposal, employee)
        try:
            self.executor(proposal)
        except Exception as error:
            proposal.status = "failed"
            self._log("failed", proposal, employee, type(error).__name__)
        else:
            proposal.status = "executed"
            self._log("executed", proposal, employee)
        return proposal

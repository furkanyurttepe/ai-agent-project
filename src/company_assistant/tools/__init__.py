"""Narrow tools bound to one employee: the model supplies arguments, never identity."""

import re
import sqlite3
from pathlib import Path
from typing import Literal

from langchain_core.tools import BaseTool, tool

from company_assistant.actions import ActionStore
from company_assistant.database import DATABASE_PATH
from company_assistant.database import get_support_case as lookup_support_case
from company_assistant.index import SemanticIndex, hybrid_search
from company_assistant.models import CompanyDocument, EmployeeContext
from company_assistant.retrieval import lexical_search
from company_assistant.security import filter_permitted

# Access matrix: support cases are customer data for Customer Success and Finance only.
SUPPORT_CASE_ROLES = {"customer_success", "finance"}
CASE_ID = re.compile(r"CASE-\d{1,6}")


def brief(document: CompanyDocument) -> dict[str, str | None]:
    """What the model sees of one record: enough to cite and judge freshness."""
    return {
        "source_id": document.source_id,
        "title": document.title,
        "source_type": document.source_type,
        "author": document.author,
        "date": document.occurred_at.date().isoformat() if document.occurred_at else None,
        "status": str(document.metadata.get("status") or document.metadata.get("state") or ""),
        "text": " ".join(document.content.split())[:800],
    }


def build_tools(
    employee: EmployeeContext,
    documents: list[CompanyDocument],
    index: SemanticIndex,
    database_path: Path = DATABASE_PATH,
    actions: ActionStore | None = None,
    mode: Literal["hybrid", "semantic"] = "hybrid",
) -> list[BaseTool]:
    """Create the tool set for one employee; identity is fixed here, not by the model."""

    # Groq rejects a tool message with empty content, so "nothing found" must be explicit.
    no_results = {"result": "none_found", "detail": "No matching records. Say so; do not guess."}

    @tool
    def search_company_knowledge(query: str) -> list[dict[str, str | None]] | dict[str, str]:
        """Search the company messages, emails, documents and issues this employee may see.

        Combines exact-word and meaning-based search. Returns up to 4 records with
        source IDs. "none_found" means there is no evidence: say so, do not guess.
        """
        try:
            results = (
                hybrid_search(query, documents, employee, index) if mode == "hybrid"
                else index.search(query, employee)
            )
            return [brief(r.document) for r in results] or no_results
        except Exception as error:  # the model must see a failure, never invented data
            return {"error": "search_unavailable", "detail": type(error).__name__}

    @tool
    def search_work_items(
        query: str, state: Literal["open", "closed", "all"] = "all"
    ) -> list[dict[str, str | None]] | dict[str, str]:
        """Find GitHub issues (local export and live repository) this employee may see.

        Use for engineering work, blockers, owners and open or closed status.
        Returns up to 8 issues with source IDs; "none_found" means none were found.
        """
        issues = [
            d
            for d in filter_permitted(documents, employee)
            if d.source_type == "github" and state in ("all", d.metadata.get("state"))
        ]
        return [brief(r.document) for r in lexical_search(query, issues, employee, limit=8)] or no_results

    @tool
    def get_support_case(case_id: str) -> dict[str, str]:
        """Look up one customer support case by its ID, for example CASE-481.

        Returns status, severity, owner and update date with source ID DB-<case id>.
        Returns an "error" field when the case is not permitted, not found or unavailable.
        """
        if employee.role not in SUPPORT_CASE_ROLES:
            return {"error": "not_permitted", "detail": "Support cases are not available to this role."}
        case_id = case_id.strip().upper()
        if not CASE_ID.fullmatch(case_id):
            return {"error": "invalid_case_id", "detail": "Use the form CASE-123."}
        try:
            case = lookup_support_case(case_id, database_path)
        except sqlite3.Error:
            return {"error": "unavailable", "detail": "Support-case database unavailable; do not guess the status."}
        if case is None:
            return {"error": "not_found", "detail": f"No support case {case_id}."}
        return {key: str(value) for key, value in case.items()}

    tools: list[BaseTool] = [search_company_knowledge, search_work_items, get_support_case]
    if actions is None:
        return tools

    @tool
    def propose_action(title: str, body: str) -> dict[str, str]:
        """Draft a GitHub issue for the team. This NEVER executes anything.

        Returns a proposal that waits for the employee to approve, edit or reject it
        in the interface. Tell the employee it is pending approval, not done.
        """
        try:
            proposal = actions.propose(employee, title, body)
        except PermissionError as error:
            return {"error": "not_permitted", "detail": str(error)}
        return {"proposal_id": proposal.proposal_id, "status": proposal.status,
                "detail": "Not executed. Waiting for the employee's approval in the interface."}

    # Deliberately no approve tool: approval only comes from a separate user interaction.
    return [*tools, propose_action]

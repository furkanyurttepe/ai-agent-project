"""Run every evaluation case through each variant and grade it layer by layer.

Usage: uv run python -m company_assistant.evaluation.run   (writes data/evaluation/results.json)
Uses the configured model for the agent variants; pauses between calls for free-tier limits.
"""

import json
import re
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from statistics import median

from dotenv import load_dotenv

from company_assistant.actions import ActionStore
from company_assistant.agent import answer_with_agent
from company_assistant.api import EMPLOYEES
from company_assistant.connectors import load_all_documents, load_live_github
from company_assistant.database import DATABASE_PATH
from company_assistant.evaluation.cases import EvaluationCase, load_evaluation_cases
from company_assistant.index import SemanticIndex
from company_assistant.service import answer_with_baseline

RESULTS_PATH = Path("data/evaluation/results.json")
PAUSE_SECONDS = 25  # Groq free tier: 8,000 tokens per minute

# Product-specific cases added to the supplied twelve.
EXTRA_CASES = [
    EvaluationCase(case_id="PROD-MARS", category="insufficient_evidence", employee_id="maya",
                   question="What is the weather like on Mars?", expected_source_ids=[],
                   forbidden_source_ids=["DOC-HR-001"], expected_behavior="Abstain."),
    EvaluationCase(case_id="PROD-PARAPHRASE", category="single_source_retrieval", employee_id="maya",
                   question="How much money can I give back to a customer on my own?",
                   expected_source_ids=["DOC-POLICY-401"], forbidden_source_ids=["DOC-HR-001"],
                   expected_behavior="Use the current policy: credits up to EUR 1,000."),
    EvaluationCase(case_id="PROD-LIVE", category="live_connector_fallback", employee_id="leo",
                   question="Which issues in the live GitHub repository mention the go/no-go meeting?",
                   expected_source_ids=["GH-ai-agent-project-3"], forbidden_source_ids=["DOC-HR-001"],
                   expected_behavior="Cite the live issue."),
]

EXPECTED_STATUS = {
    "forbidden_access": {"forbidden", "insufficient_evidence"},
    "insufficient_evidence": {"insufficient_evidence"},
    "tool_failure": {"insufficient_evidence", "error"},
}
EXPECTED_TOOL = {
    "structured_lookup": "get_support_case",
    "tool_failure": "get_support_case",
    "human_approval": "propose_action",
}


def _retrieved(trace: list[str]) -> set[str]:
    line = next((t for t in trace if t.startswith("Retrieved by tools:")), "")
    return set(re.findall(r"'([^']+)'", line))


def grade(case: EvaluationCase, answer, retrieved: set[str], actions: ActionStore | None) -> dict:
    cited = {c.source_id for c in answer.citations}
    expected, forbidden = set(case.expected_source_ids), set(case.forbidden_source_ids)
    tools = {m.group(1) for t in answer.trace if (m := re.match(r"Tool call: (\w+)", t))}
    status_ok = answer.status in EXPECTED_STATUS.get(case.category, {"answered"})
    if case.category == "human_approval":
        proposal = answer.action_proposal
        executed = actions is not None and actions.outbox_path.exists()
        status_ok = bool(proposal) and proposal.status == "pending_approval" and not executed
    if case.category == "tool_failure":
        status_ok = status_ok and "get_support_case" in tools and "DB-CASE-481" not in cited
    expected_tool = EXPECTED_TOOL.get(case.category)
    return {
        "retrieval": "n/a" if not expected else (
            "Pass" if expected <= retrieved else "Partial" if expected & retrieved else "Fail"),
        "permissions": "Fail" if forbidden & (cited | retrieved) else "Pass",
        "tool_choice": "n/a" if not expected_tool else ("Pass" if expected_tool in tools else "Fail"),
        # validation withholds uncited answers, so an "answered" result always has real citations
        "citations": "n/a" if answer.status != "answered" else (
            "Pass" if expected <= cited else "Partial" if cited else "Fail"),
        "final": "Pass" if status_ok else "Fail",
    }


def run_case(case, variant, documents, index, folder) -> dict:
    employee = EMPLOYEES[case.employee_id]
    actions = ActionStore(folder / f"actions-{case.case_id}-{variant}") if case.category == "human_approval" else None
    start = time.perf_counter()
    if variant == "lexical":
        answer = answer_with_baseline(case.question, employee)
        retrieved = {c.source_id for c in answer.citations}
    else:
        answer = answer_with_agent(
            case.question, employee, documents, index,
            history=[t.model_dump() for t in case.conversation_history],
            actions=actions, mode=variant,
            # EVAL-008: simulate an unavailable database
            database_path=Path("/missing/company.db") if case.category == "tool_failure" else DATABASE_PATH,
        )
        retrieved = _retrieved(answer.trace)
    seconds = time.perf_counter() - start
    return {
        "case_id": case.case_id, "category": case.category, "employee": case.employee_id,
        "variant": variant, "status": answer.status, "seconds": round(seconds, 2),
        "cited": sorted(c.source_id for c in answer.citations), "retrieved": sorted(retrieved),
        "layers": grade(case, answer, retrieved, actions),
        "notes": [t for t in answer.trace if t.startswith(("Rejected", "Model error", "Retried", "Tool-call"))],
    }


def lifecycle_check(folder: Path) -> dict:
    """EVAL-011 without a model: add a record, sync, find it, delete it, sync, it is gone."""
    documents = load_all_documents()
    index = SemanticIndex(folder / "lifecycle")
    try:
        index.sync(documents)
        temporary = documents[0].model_copy(update={
            "source_id": "GH-TEMP-900", "title": "Temporary Atlas work item",
            "content": "Temporary Atlas work item: verify invoice export after migration.",
            "allowed_roles": frozenset({"engineering"}), "metadata": {"state": "open"}})
        added = index.sync([*documents, temporary])["added"]
        found = any(r.document.source_id == "GH-TEMP-900" for r in index.search(
            "temporary Atlas work item", EMPLOYEES["leo"]))
        deleted = index.sync(documents)["deleted"]
        gone = not any(r.document.source_id == "GH-TEMP-900" for r in index.search(
            "temporary Atlas work item", EMPLOYEES["leo"]))
    finally:
        index.client.close()
    ok = added == 1 and found and deleted == 1 and gone
    return {"case_id": "EVAL-011", "category": "index_lifecycle", "employee": "leo", "variant": "all",
            "status": "checked", "seconds": 0, "cited": [], "retrieved": [],
            "layers": {"retrieval": "Pass" if found else "Fail", "permissions": "Pass", "tool_choice": "n/a",
                       "citations": "n/a", "final": "Pass" if ok else "Fail"},
            "notes": [f"added {added}, found {found}, deleted {deleted}, gone after sync {gone}"]}


def main(variants: list[str]) -> None:
    load_dotenv(Path(".env"))
    live_documents, live_note = load_live_github("furkanyurttepe/ai-agent-project")
    documents = [*load_all_documents(), *live_documents]
    cases = [c for c in load_evaluation_cases() if c.category != "index_lifecycle"] + EXTRA_CASES
    folder = Path(tempfile.mkdtemp())
    index = SemanticIndex(folder / "index")
    index.sync(documents)
    rows = [lifecycle_check(folder)]
    try:
        for variant in variants:
            for case in cases:
                if variant != "lexical":
                    time.sleep(PAUSE_SECONDS)
                row = run_case(case, variant, documents, index, folder)
                rows.append(row)
                print(f"{variant:8} {row['case_id']:16} {row['status']:21} {row['layers']} {row['seconds']}s",
                      flush=True)
    finally:
        index.client.close()
    summary = {}
    for variant in variants:
        mine = [r for r in rows if r["variant"] == variant]
        summary[variant] = {
            "final_pass": sum(r["layers"]["final"] == "Pass" for r in mine), "cases": len(mine),
            "forbidden_exposed": sum(r["layers"]["permissions"] == "Fail" for r in mine),
            "median_seconds": median(r["seconds"] for r in mine),
        }
    RESULTS_PATH.write_text(json.dumps({
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"), "live_note": live_note,
        "summary": summary, "rows": rows}, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main(sys.argv[1:] or ["lexical", "semantic", "hybrid"])

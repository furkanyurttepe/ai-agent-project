"""Minimal feedback store: ratings for evaluation, never the conversation itself."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

FEEDBACK_PATH = Path("data/feedback/feedback.jsonl")
REASONS = ("wrong", "incomplete", "missing source", "outdated", "not needed", "other")


def record_feedback(
    answer_id: str,
    useful: bool,
    reason: str | None,
    retrieval_mode: Literal["lexical", "semantic", "hybrid"],
    path: Path = FEEDBACK_PATH,
) -> dict[str, object]:
    """Append one rating; the reason must be a fixed category, so no free text is stored."""

    if reason is not None and reason not in REASONS:
        raise ValueError(f"Unknown reason: {reason}")
    record = {
        "answer_id": answer_id,
        "useful": useful,
        "reason": reason,
        "retrieval_mode": retrieval_mode,
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(record) + "\n")
    return record


def load_feedback(path: Path = FEEDBACK_PATH) -> list[dict[str, object]]:
    """One rating per answer: a later record (changed vote or added reason) replaces earlier ones."""
    if not path.exists():
        return []
    latest = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line:
            record = json.loads(line)
            latest[record["answer_id"]] = record
    return list(latest.values())

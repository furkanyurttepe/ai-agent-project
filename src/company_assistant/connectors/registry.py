"""Load every supplied unstructured source through its connector."""

import time
from pathlib import Path

import httpx
from pydantic import ValidationError

from company_assistant.connectors.documents import load_documents
from company_assistant.connectors.email import load_emails
from company_assistant.connectors.github import load_github_issues, load_live_github_issues
from company_assistant.connectors.slack import load_slack_messages
from company_assistant.models import CompanyDocument


def load_all_documents(data_root: Path = Path("data/raw")) -> list[CompanyDocument]:
    """Return normalized documents from all local source families."""

    return [
        *load_slack_messages(data_root / "slack"),
        *load_emails(data_root / "email"),
        *load_documents(data_root / "documents"),
        *load_github_issues(data_root / "github"),
    ]


# Unauthenticated GitHub allows 60 requests per hour, so reuse one sync for a while.
LIVE_CACHE_SECONDS = 300
_live_cache: dict[str, tuple[float, list[CompanyDocument], str]] = {}


def load_live_github(repository: str | None) -> tuple[list[CompanyDocument], str]:
    """Return live issues plus a status note; on any failure return none and say so."""

    if not repository:
        return [], "Live GitHub not configured; local export only"
    cached = _live_cache.get(repository)
    if cached and time.monotonic() - cached[0] < LIVE_CACHE_SECONDS:
        return cached[1], cached[2]
    try:
        documents = load_live_github_issues(repository)
    except (httpx.HTTPError, ValidationError, KeyError, ValueError) as error:
        # Failures are not cached, so the next question retries the live source.
        return [], f"Live GitHub unavailable ({type(error).__name__}); local export only, not live"
    note = f"Loaded {len(documents)} live GitHub issues from {repository}"
    _live_cache[repository] = (time.monotonic(), documents, note)
    return documents, note

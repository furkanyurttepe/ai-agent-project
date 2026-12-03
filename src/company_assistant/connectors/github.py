"""Normalize the supplied GitHub Issues export."""

import json
import os
from datetime import datetime
from pathlib import Path

import httpx
from pydantic import BaseModel, Field

from company_assistant.connectors.common import parse_roles
from company_assistant.models import CompanyDocument


class GitHubIssue(BaseModel):
    source_id: str
    number: int
    title: str
    body: str
    state: str
    author: str
    assignees: list[str] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)
    updated_at: datetime
    allowed_roles: list[str]


def _to_document(issue: GitHubIssue, source_path: str, url: str | None = None) -> CompanyDocument:
    details = (
        f"State: {issue.state}\nLabels: {', '.join(issue.labels)}\n"
        f"Assignees: {', '.join(issue.assignees) or 'Unassigned'}\n\n{issue.body}"
    )
    return CompanyDocument(
        source_id=issue.source_id,
        source_type="github",
        title=f"Issue #{issue.number}: {issue.title}",
        content=details,
        source_path=source_path,
        allowed_roles=parse_roles(issue.allowed_roles),
        author=issue.author,
        occurred_at=issue.updated_at,
        metadata={"number": issue.number, "state": issue.state, "url": url, "live": url is not None},
    )


def load_github_issues(folder: Path) -> list[CompanyDocument]:
    """Load exported issues while preserving work-item metadata."""

    documents: list[CompanyDocument] = []
    for path in sorted(folder.glob("*.json")):
        raw_issues = json.loads(path.read_text(encoding="utf-8"))
        for raw_issue in raw_issues:
            documents.append(_to_document(GitHubIssue.model_validate(raw_issue), str(path)))
    return documents


# Live issues carry no role metadata, so the access matrix grants Engineering only.
LIVE_ISSUE_ROLES = ["engineering"]


def load_live_github_issues(
    repository: str, client: httpx.Client | None = None
) -> list[CompanyDocument]:
    """Read every issue of one repository; raises httpx.HTTPError on failure.

    Uses GITHUB_TOKEN when set (needed for private repositories), otherwise reads anonymously.
    """

    if client is None:
        token = os.getenv("GITHUB_TOKEN")
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        with httpx.Client(timeout=10, headers=headers) as owned_client:
            return load_live_github_issues(repository, owned_client)

    repo_name = repository.split("/")[-1]
    url: str | None = f"https://api.github.com/repos/{repository}/issues"
    params: dict[str, str | int] | None = {"state": "all", "per_page": 100}
    documents: list[CompanyDocument] = []
    while url:
        response = client.get(url, params=params)
        response.raise_for_status()
        for raw in response.json():
            if "pull_request" in raw:  # the issues endpoint also lists pull requests
                continue
            issue = GitHubIssue(
                source_id=f"GH-{repo_name}-{raw['number']}",
                number=raw["number"],
                title=raw["title"],
                body=raw.get("body") or "",
                state=raw["state"],
                author=raw["user"]["login"],
                assignees=[person["login"] for person in raw["assignees"]],
                labels=[label["name"] for label in raw["labels"]],
                updated_at=raw["updated_at"],
                allowed_roles=LIVE_ISSUE_ROLES,
            )
            documents.append(_to_document(issue, raw["html_url"], url=raw["html_url"]))
        url = response.links.get("next", {}).get("url")
        params = None  # the "next" link already contains the query string
    return documents

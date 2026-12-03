"""Live GitHub connector behavior against a fake API, without network calls."""

import unittest
from unittest.mock import patch

import httpx

from company_assistant.connectors import registry
from company_assistant.connectors.github import load_live_github_issues

FAKE_ISSUES = [
    {"number": 7, "title": "Atlas check", "body": "x", "state": "open",
     "user": {"login": "nora"}, "assignees": [], "labels": [],
     "updated_at": "2026-12-01T10:00:00Z", "html_url": "https://github.com/o/demo/issues/7"},
    {"number": 8, "title": "A pull request", "body": "", "state": "open",
     "user": {"login": "leo"}, "assignees": [], "labels": [],
     "updated_at": "2026-12-01T10:00:00Z", "html_url": "https://github.com/o/demo/pull/8",
     "pull_request": {}},
]


def fake_client(status=200):
    """A fake GitHub that always returns the same response, never the internet."""
    return httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(status, json=FAKE_ISSUES)))


class LiveGithubConnectorTests(unittest.TestCase):
    def test_issue_id_and_pull_request_skipped(self):
        docs = load_live_github_issues("o/demo", fake_client())
        self.assertEqual([d.source_id for d in docs], ["GH-demo-7"])

    def test_live_issues_are_engineering_only(self):
        docs = load_live_github_issues("o/demo", fake_client())
        self.assertEqual(docs[0].allowed_roles, {"engineering"})

    def test_api_error_falls_back_with_a_note(self):
        with self.assertRaises(httpx.HTTPStatusError):
            load_live_github_issues("o/demo", fake_client(status=404))

        error = httpx.ConnectError("offline")
        with patch.object(registry, "load_live_github_issues", side_effect=error):
            documents, note = registry.load_live_github("o/offline-demo")
        self.assertEqual(documents, [])
        self.assertIn("not live", note)

    def test_token_is_sent_only_when_set(self):
        seen = []
        real_client = httpx.Client

        def recording_client(**kwargs):
            def handler(request):
                seen.append(request.headers.get("authorization"))
                return httpx.Response(200, json=FAKE_ISSUES)
            return real_client(transport=httpx.MockTransport(handler), **kwargs)

        with patch.object(httpx, "Client", recording_client):
            with patch.dict("os.environ", {"GITHUB_TOKEN": "test-token"}):
                load_live_github_issues("o/demo")
            with patch.dict("os.environ", {}, clear=True):
                load_live_github_issues("o/demo")
        self.assertEqual(seen, ["Bearer test-token", None])


if __name__ == "__main__":
    unittest.main()

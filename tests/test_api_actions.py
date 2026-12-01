"""Approval endpoints are separate from /ask and only the requester can decide (no model)."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from company_assistant import api
from company_assistant.actions import ActionStore


class ApprovalEndpointTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.store = ActionStore(Path(self.folder.name))
        patcher = patch.object(api, "service", lambda: SimpleNamespace(actions=self.store))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.folder.cleanup)
        self.client = TestClient(api.app)
        self.proposal = self.store.propose(api.EMPLOYEES["leo"], "Validate totals", "Please validate.")

    def post(self, action, employee_id, **extra):
        url = f"/actions/{self.proposal.proposal_id}/{action}"
        return self.client.post(url, json={"employee_id": employee_id, **extra})

    def test_other_employee_is_forbidden(self):
        self.assertEqual(self.post("approve", "omar").status_code, 403)

    def test_unknown_proposal_is_not_found(self):
        response = self.client.post("/actions/ACT-missing/approve", json={"employee_id": "leo"})
        self.assertEqual(response.status_code, 404)

    def test_requester_edits_then_approves_once(self):
        edited = self.post("edit", "leo", title="Validate corrected totals", body="Finance")
        self.assertEqual(edited.json()["payload"]["title"], "Validate corrected totals")
        self.assertEqual(self.post("approve", "leo").json()["status"], "executed")
        self.assertEqual(self.post("approve", "leo").status_code, 409)  # cannot run twice

    def test_reject(self):
        self.assertEqual(self.post("reject", "leo").json()["status"], "rejected")


if __name__ == "__main__":
    unittest.main()

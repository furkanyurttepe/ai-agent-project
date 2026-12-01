"""Approval boundary: proposals stay inert until the requesting employee decides."""

import json
import tempfile
import unittest
from pathlib import Path

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from company_assistant.actions import ActionStore
from company_assistant.agent import answer_with_agent
from company_assistant.api import EMPLOYEES
from company_assistant.connectors import load_all_documents
from company_assistant.index import SemanticIndex
from company_assistant.tools import build_tools

LEO, MAYA, PRIYA = EMPLOYEES["leo"], EMPLOYEES["maya"], EMPLOYEES["priya"]


class ScriptedModel(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


def call(name, args, call_id="1"):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


def final(text):
    return AIMessage(content=text, response_metadata={"finish_reason": "stop"})


class ActionStoreTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.store = ActionStore(Path(self.folder.name))

    def tearDown(self):
        self.folder.cleanup()

    def events(self):
        lines = self.store.audit_path.read_text().splitlines()
        return [json.loads(line)["event"] for line in lines]

    def outbox(self):
        path = self.store.outbox_path
        return path.read_text().splitlines() if path.exists() else []

    def test_proposal_is_pending_and_not_executed(self):
        proposal = self.store.propose(LEO, "Validate totals", "Please validate.")
        self.assertEqual(proposal.status, "pending_approval")
        self.assertEqual(self.outbox(), [])

    def test_approve_executes_and_records(self):
        proposal = self.store.propose(LEO, "Validate totals", "Please validate.")
        self.assertEqual(self.store.approve(proposal.proposal_id, LEO).status, "executed")
        self.assertEqual(len(self.outbox()), 1)
        self.assertEqual(self.events(), ["proposed", "approved", "executed"])

    def test_edit_keeps_it_pending(self):
        proposal = self.store.propose(LEO, "Draft", "x")
        edited = self.store.edit(proposal.proposal_id, LEO, "Validate corrected totals", "Body")
        self.assertEqual((edited.status, edited.payload["title"]), ("pending_approval", "Validate corrected totals"))
        self.assertEqual(self.outbox(), [])

    def test_reject_never_executes(self):
        proposal = self.store.propose(LEO, "Draft", "x")
        self.assertEqual(self.store.reject(proposal.proposal_id, LEO).status, "rejected")
        with self.assertRaises(ValueError):
            self.store.approve(proposal.proposal_id, LEO)  # a rejected proposal stays rejected
        self.assertEqual(self.outbox(), [])

    def test_failed_execution_is_recorded(self):
        def broken(proposal):
            raise ConnectionError("destination down")

        store = ActionStore(Path(self.folder.name), executor=broken)
        proposal = store.propose(LEO, "Draft", "x")
        self.assertEqual(store.approve(proposal.proposal_id, LEO).status, "failed")
        self.assertEqual(self.events()[-1], "failed")

    def test_another_employee_cannot_approve(self):
        proposal = self.store.propose(LEO, "Draft", "x")
        for other in (MAYA, PRIYA):
            with self.subTest(approver=other.employee_id), self.assertRaises(PermissionError):
                self.store.approve(proposal.proposal_id, other)
        self.assertEqual(self.store.proposals[proposal.proposal_id].status, "pending_approval")
        self.assertIn("refused", self.events())


class AgentApprovalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.documents = load_all_documents()
        cls.folder = tempfile.TemporaryDirectory()
        cls.index = SemanticIndex(Path(cls.folder.name) / "index")
        cls.index.sync(cls.documents)

    @classmethod
    def tearDownClass(cls):
        cls.index.client.close()
        cls.folder.cleanup()

    def test_agent_has_no_approval_tool(self):
        store = ActionStore(Path(self.folder.name) / "a")
        names = {t.name for t in build_tools(LEO, self.documents, self.index, actions=store)}
        self.assertIn("propose_action", names)
        self.assertFalse(any("approve" in name for name in names))

    def test_agent_proposal_is_returned_pending_even_if_text_claims_approval(self):
        store = ActionStore(Path(self.folder.name) / "b")
        model = ScriptedModel(messages=iter([
            call("search_work_items", {"query": "reconciliation"}),
            call("propose_action", {"title": "Validate Atlas totals", "body": "Finance, please validate."}, "2"),
            final("Done, I approved and created the issue [GH-142].\nSTATUS: answered\nSOURCES: GH-142"),
        ]))
        answer = answer_with_agent("Create an issue for Finance", LEO, self.documents, self.index,
                                   model=model, actions=store)
        self.assertEqual(answer.action_proposal.status, "pending_approval")
        self.assertFalse(store.outbox_path.exists())  # nothing executed, whatever the text says


if __name__ == "__main__":
    unittest.main()

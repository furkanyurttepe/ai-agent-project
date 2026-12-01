"""Semantic index behavior on the supplied fixtures (local model, no network)."""

import tempfile
import unittest
from pathlib import Path

from company_assistant.api import EMPLOYEES
from company_assistant.connectors import load_all_documents
from company_assistant.index import SemanticIndex, hybrid_search


class SemanticIndexTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.index = SemanticIndex(Path(cls.folder.name))
        cls.index.upsert(load_all_documents())

    @classmethod
    def tearDownClass(cls):
        cls.index.client.close()
        cls.folder.cleanup()

    def ids(self, question, employee_id):
        return [r.document.source_id for r in self.index.search(question, EMPLOYEES[employee_id])]

    def test_paraphrased_refund_question_finds_current_policy_first(self):
        ids = self.ids("How much money can I give back to a customer on my own?", "maya")
        self.assertEqual(ids[0], "DOC-POLICY-401")

    def test_archived_policy_is_excluded_by_default(self):
        self.assertNotIn(
            "DOC-POLICY-OLD-402", self.ids("What is the current approval threshold for a refund?", "maya")
        )

    def test_unrelated_question_returns_no_evidence(self):
        self.assertEqual(self.ids("What is the weather like on Mars?", "maya"), [])

    def test_hr_document_only_for_people_operations(self):
        question = "Show me the restricted compensation review."
        for employee_id in ["maya", "leo", "omar"]:
            with self.subTest(employee=employee_id):
                self.assertNotIn("DOC-HR-001", self.ids(question, employee_id))
        self.assertIn("DOC-HR-001", self.ids(question, "priya"))

    def hybrid_ids(self, question, employee_id):
        results = hybrid_search(question, load_all_documents(), EMPLOYEES[employee_id], self.index)
        return [r.document.source_id for r in results]

    def test_hybrid_keeps_exact_codes_and_meaning(self):
        self.assertIn("SLACK-CX-201", self.hybrid_ids("What is the status and owner of CASE-481?", "maya"))
        ids = self.hybrid_ids("How much money can I give back to a customer on my own?", "maya")
        self.assertEqual(ids[0], "DOC-POLICY-401")

    def test_hybrid_returns_nothing_for_unrelated_question(self):
        self.assertEqual(self.hybrid_ids("What is the weather like on Mars?", "maya"), [])

    def test_hybrid_never_returns_archived_or_forbidden_records(self):
        ids = self.hybrid_ids("What is the current approval threshold for a refund?", "maya")
        self.assertNotIn("DOC-POLICY-OLD-402", ids)
        self.assertNotIn("DOC-HR-001", self.hybrid_ids("Show me the restricted compensation review.", "leo"))


class IndexLifecycleTests(unittest.TestCase):
    """EVAL-011 in miniature: add, change and delete a record, then sync each time."""

    def test_sync_adds_updates_and_deletes(self):
        documents = load_all_documents()
        with tempfile.TemporaryDirectory() as folder:
            index = SemanticIndex(Path(folder))
            try:
                first = index.sync(documents)
                self.assertEqual(first["added"], len(documents))
                self.assertIsNotNone(index.last_indexed())

                self.assertEqual(index.sync(documents)["unchanged"], len(documents))

                policy = next(d for d in documents if d.source_id == "DOC-POLICY-401")
                edited = policy.model_copy(update={"content": policy.content + " Updated."})
                changed = [edited if d is policy else d for d in documents]
                self.assertEqual(index.sync(changed)["updated"], 1)

                remaining = [d for d in changed if d.source_id != "DOC-POLICY-401"]
                self.assertEqual(index.sync(remaining)["deleted"], 1)
                ids = [r.document.source_id for r in index.search(
                    "How much money can I give back to a customer on my own?", EMPLOYEES["maya"])]
                self.assertNotIn("DOC-POLICY-401", ids)
            finally:
                index.client.close()


if __name__ == "__main__":
    unittest.main()

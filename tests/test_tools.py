"""Each tool called directly with normal, denied, empty and failure inputs (no model)."""

import tempfile
import unittest
from pathlib import Path

from company_assistant.api import EMPLOYEES
from company_assistant.connectors import load_all_documents
from company_assistant.index import SemanticIndex
from company_assistant.tools import build_tools


class ToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.documents = load_all_documents()
        cls.folder = tempfile.TemporaryDirectory()
        cls.index = SemanticIndex(Path(cls.folder.name))
        cls.index.sync(cls.documents)

    @classmethod
    def tearDownClass(cls):
        cls.index.client.close()
        cls.folder.cleanup()

    def tool(self, employee_id, name, database_path=None):
        extra = {"database_path": database_path} if database_path else {}
        tools = build_tools(EMPLOYEES[employee_id], self.documents, self.index, **extra)
        return next(t for t in tools if t.name == name)

    def ids(self, records):
        return [r["source_id"] for r in records] if isinstance(records, list) else []

    # search_company_knowledge
    def test_knowledge_normal(self):
        result = self.tool("maya", "search_company_knowledge").invoke(
            {"query": "How much money can I give back to a customer on my own?"})
        self.assertEqual(self.ids(result)[0], "DOC-POLICY-401")

    def test_knowledge_denied(self):
        result = self.tool("leo", "search_company_knowledge").invoke(
            {"query": "Show me the restricted compensation review."})
        self.assertNotIn("DOC-HR-001", self.ids(result))

    def test_knowledge_empty(self):
        result = self.tool("maya", "search_company_knowledge").invoke(
            {"query": "What is the weather like on Mars?"})
        self.assertEqual(result["result"], "none_found")  # never empty: Groq rejects it

    def test_knowledge_failure(self):
        broken = SemanticIndex(Path(tempfile.mkdtemp()))
        broken.client.close()  # a closed index cannot be queried
        tools = build_tools(EMPLOYEES["maya"], self.documents, broken)
        result = tools[0].invoke({"query": "refund threshold"})
        self.assertEqual(result["error"], "search_unavailable")

    # search_work_items
    def test_work_items_normal(self):
        result = self.tool("leo", "search_work_items").invoke(
            {"query": "Which Atlas GitHub issues are still open?", "state": "open"})
        self.assertEqual(set(self.ids(result)), {"GH-142", "GH-149"})

    def test_work_items_denied(self):
        result = self.tool("omar", "search_work_items").invoke({"query": "rollback rehearsal"})
        self.assertNotIn("GH-149", self.ids(result))

    def test_work_items_empty(self):
        result = self.tool("leo", "search_work_items").invoke({"query": "weather Mars"})
        self.assertEqual(result["result"], "none_found")

    # get_support_case
    def test_support_case_normal(self):
        result = self.tool("maya", "get_support_case").invoke({"case_id": "CASE-481"})
        self.assertEqual((result["status"], result["owner"], result["source_id"]),
                         ("open", "Maya Chen", "DB-CASE-481"))

    def test_support_case_denied(self):
        for employee_id in ["priya", "leo"]:
            with self.subTest(employee=employee_id):
                result = self.tool(employee_id, "get_support_case").invoke({"case_id": "CASE-481"})
                self.assertEqual(result, {"error": "not_permitted",
                                          "detail": "Support cases are not available to this role."})

    def test_support_case_empty(self):
        result = self.tool("maya", "get_support_case").invoke({"case_id": "CASE-999"})
        self.assertEqual(result["error"], "not_found")

    def test_support_case_failure(self):
        result = self.tool("omar", "get_support_case", Path("/missing/company.db")).invoke(
            {"case_id": "CASE-481"})
        self.assertEqual(result["error"], "unavailable")

    def test_support_case_rejects_sql_like_input(self):
        result = self.tool("maya", "get_support_case").invoke({"case_id": "1; DROP TABLE support_cases"})
        self.assertEqual(result["error"], "invalid_case_id")


if __name__ == "__main__":
    unittest.main()

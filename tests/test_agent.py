"""Agent contract with a scripted fake model: no provider call, no API key."""

import tempfile
import unittest
from itertools import count
from pathlib import Path

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from company_assistant.agent import answer_with_agent
from company_assistant.api import EMPLOYEES
from company_assistant.connectors import load_all_documents
from company_assistant.index import SemanticIndex


class ScriptedModel(GenericFakeChatModel):
    """Replays fixed messages; accepts tools like a real chat model."""

    def bind_tools(self, tools, **kwargs):
        return self


def call(name, args, call_id="1"):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


def final(text):
    return AIMessage(content=text, response_metadata={"finish_reason": "stop"})


class AgentContractTests(unittest.TestCase):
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

    def run_agent(self, employee_id, messages):
        model = ScriptedModel(messages=iter(messages))
        return answer_with_agent("question", EMPLOYEES[employee_id], self.documents, self.index, model=model)

    def test_cited_source_returned_by_tool_is_accepted(self):
        answer = self.run_agent("maya", [
            call("get_support_case", {"case_id": "CASE-481"}),
            final("CASE-481 is open and owned by Maya Chen [DB-CASE-481].\n"
                  "STATUS: answered\nSOURCES: DB-CASE-481"),
        ])
        self.assertEqual(answer.status, "answered")
        self.assertEqual([c.source_id for c in answer.citations], ["DB-CASE-481"])
        self.assertIn('Tool call: get_support_case({"case_id": "CASE-481"})', answer.trace)

    def test_look_alike_dashes_in_source_ids_are_normalized(self):
        answer = self.run_agent("maya", [
            call("get_support_case", {"case_id": "CASE-481"}),
            final("Open [DB‑CASE‑481].\nSTATUS: answered\nSOURCES: DB‑CASE‑481"),
        ])
        self.assertEqual([c.source_id for c in answer.citations], ["DB-CASE-481"])

    def test_shortened_source_id_is_still_rejected(self):
        answer = self.run_agent("leo", [
            call("search_work_items", {"query": "atlas"}),
            final("Open issues [GH-1].\nSTATUS: answered\nSOURCES: GH-1"),
        ])
        self.assertEqual(answer.status, "error")

    def test_source_not_returned_by_tools_is_rejected(self):
        answer = self.run_agent("leo", [
            call("search_company_knowledge", {"query": "compensation review"}),
            final("The review says ... [DOC-HR-001]\nSTATUS: answered\nSOURCES: DOC-HR-001"),
        ])
        self.assertEqual(answer.status, "error")
        self.assertEqual(answer.citations, [])
        self.assertNotIn("review says", answer.text)

    def test_abstention_without_sources_is_allowed(self):
        answer = self.run_agent("maya", [
            call("search_company_knowledge", {"query": "Mars weather"}),
            final("I found no company information about this.\nSTATUS: insufficient_evidence\nSOURCES: none"),
        ])
        self.assertEqual((answer.status, answer.citations), ("insufficient_evidence", []))

    def test_answered_without_sources_is_rejected(self):
        answer = self.run_agent("maya", [
            call("search_company_knowledge", {"query": "Mars weather"}),
            final("I could not find anything about that.\nSTATUS: answered\nSOURCES: none"),
        ])
        self.assertEqual(answer.status, "error")
        self.assertIn("Rejected: answered without any source", answer.trace)

    def test_answered_without_text_is_rejected(self):
        answer = self.run_agent("maya", [
            call("get_support_case", {"case_id": "CASE-481"}),
            final("STATUS: answered\nSOURCES: DB-CASE-481"),
        ])
        self.assertEqual(answer.status, "error")
        self.assertIn("Rejected: answered without any text", answer.trace)

    def test_refusal_does_not_carry_citations(self):
        answer = self.run_agent("leo", [
            call("search_company_knowledge", {"query": "compensation review"}),
            final("I can't provide that.\nSTATUS: forbidden\nSOURCES: SLACK-ATLAS-103"),
        ])
        self.assertEqual((answer.status, answer.citations), ("forbidden", []))

    def test_empty_refusal_gets_a_readable_text(self):
        answer = self.run_agent("leo", [
            call("search_company_knowledge", {"query": "compensation review"}),
            final("STATUS: forbidden\nSOURCES: none"),
        ])
        self.assertEqual(answer.text, "This information is not available to your role.")

    def test_malformed_tool_call_is_retried_once(self):
        class FlakyModel(ScriptedModel):
            failures: int = 1

            def _generate(self, *args, **kwargs):
                if self.failures:
                    self.failures -= 1
                    raise ValueError("Error code: 400 - tool_use_failed")
                return super()._generate(*args, **kwargs)

        model = FlakyModel(messages=iter([final("No forecast exists.\nSTATUS: insufficient_evidence\nSOURCES: none")]))
        answer = answer_with_agent("q", EMPLOYEES["maya"], self.documents, self.index, model=model)
        self.assertEqual(answer.status, "insufficient_evidence")
        self.assertIn("Retried once after a malformed tool call from the model", answer.trace)

    def test_endless_tool_calls_stop_at_the_limit(self):
        # a real model gives every tool call a fresh ID
        loop = (call("search_work_items", {"query": "atlas"}, call_id=str(n)) for n in count())
        answer = self.run_agent("leo", loop)
        self.assertEqual(answer.status, "error")
        self.assertIn("Tool-call limit reached", answer.trace)


if __name__ == "__main__":
    unittest.main()

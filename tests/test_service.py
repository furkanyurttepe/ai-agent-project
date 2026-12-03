"""The service routes each retrieval method; the lexical baseline never calls a model."""

import tempfile
import unittest
import unittest.mock
from pathlib import Path
from unittest.mock import patch

from company_assistant.api import EMPLOYEES
from company_assistant.service import AssistantService


class RetrievalMethodTests(unittest.TestCase):
    def setUp(self):
        folder = Path(tempfile.mkdtemp())
        self.service = AssistantService(folder / "index", actions_path=folder / "actions")

    def tearDown(self):
        self.service.index.client.close()

    def test_lexical_uses_no_model(self):
        with patch("company_assistant.service.answer_with_agent") as agent:
            answer = self.service.ask("refund threshold", EMPLOYEES["maya"], mode="lexical")
        agent.assert_not_called()
        self.assertEqual(answer.retrieval_mode, "lexical")

    def test_semantic_is_passed_to_the_agent(self):
        with patch("company_assistant.service.answer_with_agent") as agent:
            self.service.ask("refund threshold", EMPLOYEES["maya"], mode="semantic")
        self.assertEqual(agent.call_args.kwargs["mode"], "semantic")

    def test_chosen_model_reaches_the_agent(self):
        with patch("company_assistant.service.create_chat_model") as create, \
                patch("company_assistant.service.answer_with_agent") as agent:
            self.service.ask("q", EMPLOYEES["maya"], provider="ollama", model_name="llama3.2:3b")
        create.assert_called_once_with(provider="ollama", model_name="llama3.2:3b")
        self.assertIs(agent.call_args.kwargs["model"], create.return_value)


class ApiRetrievalMethodTests(unittest.TestCase):
    def test_mode_reaches_the_service_and_defaults_to_hybrid(self):
        from fastapi.testclient import TestClient

        from company_assistant import api

        fake = unittest.mock.MagicMock()
        fake.ask.return_value = api.Answer(status="insufficient_evidence", text="none")
        client = TestClient(api.app)
        with patch.object(api, "service", return_value=fake):
            client.post("/ask", json={"question": "q", "employee_id": "maya", "mode": "lexical"})
            self.assertEqual(fake.ask.call_args.kwargs["mode"], "lexical")
            client.post("/ask", json={"question": "q", "employee_id": "maya"})
            self.assertEqual(fake.ask.call_args.kwargs["mode"], "hybrid")
            bad = client.post("/ask", json={"question": "q", "employee_id": "maya", "mode": "magic"})
        self.assertEqual(bad.status_code, 422)


if __name__ == "__main__":
    unittest.main()

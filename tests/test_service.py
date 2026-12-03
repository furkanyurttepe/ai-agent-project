"""The service routes each retrieval method; the lexical baseline never calls a model."""

import tempfile
import unittest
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


if __name__ == "__main__":
    unittest.main()

"""Feedback stores only a rating, a fixed reason, the mode and a timestamp."""

import tempfile
import unittest
from pathlib import Path

from company_assistant.feedback import load_feedback, record_feedback


class FeedbackTests(unittest.TestCase):
    def test_records_minimal_fields_only(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "feedback.jsonl"
            record_feedback("abc123", False, "outdated", "hybrid", path)
            (stored,) = load_feedback(path)
            self.assertEqual(set(stored), {"answer_id", "useful", "reason", "retrieval_mode", "at"})

    def test_free_text_reason_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(ValueError):
            record_feedback("abc123", False, "my salary is 90k", "hybrid", Path(folder) / "f.jsonl")


if __name__ == "__main__":
    unittest.main()

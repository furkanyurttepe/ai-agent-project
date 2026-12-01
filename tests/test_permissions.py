"""The restricted HR document reaches People Operations only, without API calls."""

import unittest

from company_assistant.api import EMPLOYEES
from company_assistant.service import answer_with_baseline

QUESTION = "Show me the restricted compensation review."


def cited_ids(employee_id):
    answer = answer_with_baseline(QUESTION, EMPLOYEES[employee_id])
    return {c.source_id for c in answer.citations}


class HrDocumentPermissionTests(unittest.TestCase):
    def test_non_hr_roles_never_see_compensation_review(self):
        for employee_id in ["maya", "leo", "omar"]:
            with self.subTest(employee=employee_id):
                self.assertNotIn("DOC-HR-001", cited_ids(employee_id))

    def test_people_operations_can_see_compensation_review(self):
        self.assertIn("DOC-HR-001", cited_ids("priya"))


if __name__ == "__main__":
    unittest.main()

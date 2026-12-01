# Decision Log

Record meaningful product and architecture decisions, not every small edit.

## Decision Template

### Decision: Short descriptive title

- **Phase:**
- **Context:**
- **Options considered:**
- **Coding-agent contribution:**
- **Evidence reviewed:**
- **Decision and owner:**
- **Consequences or follow-up:**
- **Status:** Accepted, revised, or rejected

## Decisions

### Decision: One tool-using agent instead of a fixed workflow or multiple agents

- **Phase:** System design (file `02`)
- **Context:** Maya's priority questions need different sources: documents and email (questions 1 and 2), the support-case database (question 3), and project status to corroborate the Atlas date (question 1).
- **Options considered:** (A) fixed workflow: always search, then answer; (B) one LangChain agent that chooses between narrow tools; (C) multiple cooperating agents.
- **Coding-agent contribution:** Explained the three options and the course recommendation; the team chose and justified the option.
- **Evidence reviewed:** `02-system-design.md` (Agent and Tools sections), the three priority questions in `PRODUCT_BRIEF.md`, `get_support_case` in `database.py`.
- **Decision and owner:** (B) one tool-using agent, decided by the project team. (A) is rejected because it cannot choose a tool: a case-status question would be answered from text search instead of the read-only database tool. (C) is rejected as unnecessary complexity that makes tracing and evaluation harder without improving the core workflow.
- **Consequences or follow-up:** Tool descriptions must be specific; the agent needs a bounded number of tool calls and a visible trace (file `04`).
- **Status:** Accepted

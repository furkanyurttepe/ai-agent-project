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

### Decision: Live GitHub source and stable live issue IDs

- **Phase:** Connected sources (file `04`, phase 4)
- **Context:** The product needs one live, read-only GitHub source that every group member can access. The project repository was private and had no issues. EVAL-011 also needs a temporary issue to be created and deleted.
- **Options considered:** For the source: a new public sandbox repository, an unrelated public open-source repository, or the project repository made public. For IDs: (A) `GH-LIVE-<number>`, (B) `GH-<repo name>-<number>`.
- **Coding-agent contribution:** Checked the license (MIT), git history for secrets, and commit author emails before the visibility change; explained the ID collision risk and rate limits. The team chose the options.
- **Evidence reviewed:** `04-connected-rag-and-agent.md` (phase 4); EVAL-011 and EVAL-012 in `cases.json`; an unauthenticated API call that returned issue #1; a deleted duplicate issue (#2) that stayed visible in the unauthenticated API for a short time because of caching.
- **Decision and owner:** The project team made `furkanyurttepe/ai-agent-project` public and uses its issues, labelled as fictional teaching data, as the live source. No token is used: public read access is enough, so no credential needs protecting. Live IDs use (B) `GH-<repo name>-<number>`. (A) is rejected because a second live repository would collide again. This replaces the earlier matrix entry `GH-<issue number>`, which would have collided with the local export (for example, a live issue #149 versus local GH-149).
- **Consequences or follow-up:** Unauthenticated requests are limited to 60 per hour, and responses can be briefly cached. On an API error, rate limit or timeout, the connector falls back to the local export and tells the user the data is not live. Live issues have no `allowed_roles`, so other roles are denied by default (see the access matrix). The commit author email is publicly visible in the history.
- **Status:** Accepted

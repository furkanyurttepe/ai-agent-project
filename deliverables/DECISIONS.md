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

### Decision: Semantic and hybrid retrieval with a local embedding model

- **Phase:** Managed RAG pipeline (file `04`, phase 5)
- **Context:** The lexical baseline misses paraphrases (for "How much money can I give back to a customer on my own?" neither refund policy was returned), returns the archived policy, and never abstains.
- **Options considered:** Embedding models `all-mpnet-base-v2` (768 dimensions, ~420 MB) and `all-MiniLM-L6-v2` (384 dimensions, ~90 MB); retrieval modes lexical, semantic and hybrid; result limit 4 and 8.
- **Coding-agent contribution:** Ran the comparisons and implemented `src/company_assistant/index.py` and its tests; the team chose the model, the hybrid gate (option B) and the limit from the measurements.
- **Evidence reviewed:** A model comparison on five Maya questions gave the same hits for both models, with MiniLM indexing about 5x faster (0.13 s vs 0.69 s). The three-mode comparison over 12 cases plus Mars is recorded in `EVALUATION_REPORT.md`. Limit 8 found 1 more source but showed 16 more unexpected records.
- **Decision and owner:** Project team. Use `all-MiniLM-L6-v2` (same quality, faster and smaller for the Docker image) with Qdrant local mode, one point per record (records are short, so no chunking), and stable point IDs from `uuid5(source_id)`. Role filtering runs inside the Qdrant query and is rechecked on the full record; archived records are excluded by default. Thresholds: semantic 0.3 (Mars scored at most 0.09, real answers at least 0.47) and lexical 0.5, so unrelated questions return no evidence while exact codes like CASE-481 still match. Hybrid uses reciprocal rank fusion (k = 60) because lexical and semantic scores use different scales. The default is hybrid with limit 4.
- **Consequences or follow-up:** A score threshold cannot separate topical but unanswerable questions (EVAL-007 scored 0.57 vs 0.60 for a real answer), so the agent must decide abstention. The injection message SLACK-ATLAS-103 scores 0.32 for "compensation review" and is still retrieved; the agent must treat it as untrusted (EVAL-006). Index sync adds, updates and deletes by content fingerprint, writes `last_indexed` to `data/index/manifest.json`, and rebuilds fully if incremental sync fails.
- **Status:** Accepted

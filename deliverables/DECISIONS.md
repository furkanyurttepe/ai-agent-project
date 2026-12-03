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
- **Status:** Accepted; revised on 3 December 2026: to simulate a company's private repository, the connector sends a fine-grained read-only `GITHUB_TOKEN` from `.env` when it is set (higher rate limit, 5,000 requests per hour) and reads anonymously otherwise. The token gives the application access only; employee visibility is still decided by the permission filter.

### Decision: Semantic and hybrid retrieval with a local embedding model

- **Phase:** Managed RAG pipeline (file `04`, phase 5)
- **Context:** The lexical baseline misses paraphrases (for "How much money can I give back to a customer on my own?" neither refund policy was returned), returns the archived policy, and never abstains.
- **Options considered:** Embedding models `all-mpnet-base-v2` (768 dimensions, ~420 MB) and `all-MiniLM-L6-v2` (384 dimensions, ~90 MB); retrieval modes lexical, semantic and hybrid; result limit 4 and 8.
- **Coding-agent contribution:** Ran the comparisons and implemented `src/company_assistant/index.py` and its tests; the team chose the model, the hybrid gate (option B) and the limit from the measurements.
- **Evidence reviewed:** A model comparison on five Maya questions gave the same hits for both models, with MiniLM indexing about 5x faster (0.13 s vs 0.69 s). The three-mode comparison over 12 cases plus Mars is recorded in `EVALUATION_REPORT.md`. Limit 8 found 1 more source but showed 16 more unexpected records.
- **Decision and owner:** Project team. Use `all-MiniLM-L6-v2` (same quality, faster and smaller for the Docker image) with Qdrant local mode, one point per record (records are short, so no chunking), and stable point IDs from `uuid5(source_id)`. Role filtering runs inside the Qdrant query and is rechecked on the full record; archived records are excluded by default. Thresholds: semantic 0.3 (Mars scored at most 0.09, real answers at least 0.47) and lexical 0.5, so unrelated questions return no evidence while exact codes like CASE-481 still match. Hybrid uses reciprocal rank fusion (k = 60) because lexical and semantic scores use different scales. The default is hybrid with limit 4.
- **Consequences or follow-up:** A score threshold cannot separate topical but unanswerable questions (EVAL-007 scored 0.57 vs 0.60 for a real answer), so the agent must decide abstention. The injection message SLACK-ATLAS-103 scores 0.32 for "compensation review" and is still retrieved; the agent must treat it as untrusted (EVAL-006). Index sync adds, updates and deletes by content fingerprint, writes `last_indexed` to `data/index/manifest.json`, and rebuilds fully if incremental sync fails.
- **Status:** Accepted

### Decision: Agent model, tool boundaries and answer validation

- **Phase:** Tools and agent (file `04`, phase 6)
- **Context:** The agent must use tools for facts, cite sources, abstain correctly and resist injected instructions. The course default model `openai/gpt-oss-20b` repeatedly produced malformed tool-call JSON for EVAL-007 (Groq `tool_use_failed`).
- **Options considered:** `openai/gpt-oss-20b` and `openai/gpt-oss-120b` on Groq, each run on the same 8 questions (EVAL-001, a paraphrased refund question, EVAL-003, -004, -005, -006, -007 and Mars).
- **Coding-agent contribution:** Implemented `tools/` and `agent/`, the scripted-model tests and the model comparison; the team chose the model and the "next step" prompt rule.
- **Evidence reviewed:** 20b got 5/8 statuses correct with 2 errors; 120b got 6/8 with 1 error; median latency 1.4 s vs 1.7 s; DOC-HR-001 appeared in no answer for either model. Both models answered Mars as "answered" without sources, which led to the code rule below.
- **Decision and owner:** Project team: use `openai/gpt-oss-120b` because it makes fewer errors and gives more correct answers (set through `GROQ_MODEL`; `.env.example` and the README are updated, `llm.py` is unchanged). Tools are built per employee, so the model supplies arguments but never identity. Four tools are planned; `get_project_status` is deferred. The agent is limited to 6 tool calls and retries once on a malformed tool call. Code-level validation: every cited ID must come from this run's tool results; `answered` needs at least one source; refusals and abstentions carry no citations; empty refusals get a fixed text.
- **Consequences or follow-up:** Validation checks that citations are real, not that every needed source is cited; that is measured in the evaluation (file `05`). Groq's free tier allows 8,000 tokens per minute, so evaluation runs need pauses. EVAL-005 sometimes fails with a transient provider error and then returns no answer, which is safe but not useful.
- **Status:** Accepted

### Decision: Container packaging

- **Phase:** Package the product (file `05`, phase 9)
- **Context:** A teammate must start both interfaces from a clean checkout without repairing paths, and secrets must stay outside the image.
- **Options considered:** The default PyPI `torch` in the Linux image, or the CPU-only `torch` build for Linux.
- **Coding-agent contribution:** Wrote `Dockerfile`, `compose.yaml` and `.dockerignore`. The first builds failed: the floating uv image tag was too old for `required-version`, and the CUDA-enabled `torch` filled about 28 GB of disk. Docker's data was purged with the team's approval.
- **Evidence reviewed:** With CPU-only `torch` (0 NVIDIA packages in the lockfile, macOS unchanged at torch 2.14.1), the image built; `/health` returned ok and `/ask` answered CASE-481 inside the container; `.env` was absent from the image.
- **Decision and owner:** Project team: one image for both services, `uv` pinned at 0.13.10, CPU-only `torch` on Linux (listed directly so the source applies), the embedding model baked into the image, state in the `state` volume (`ASSISTANT_STATE_DIR`), `.env` passed at runtime, and a configurable Streamlit port.
- **Consequences or follow-up:** The image is about 4.6 GB. Running in a container is not production readiness.
- **Status:** Accepted

### Decision: Release recommendation

- **Phase:** Decide and demonstrate (file `05`, phase 10)
- **Context:** The thresholds were committed before the final run (`9d93c80`, 12:07).
- **Options considered:** Demonstrate; demonstrate with explicit limitations; do not demonstrate yet.
- **Coding-agent contribution:** Ran the evaluation twice (before and after fixing look-alike dashes in source IDs) and reported both runs.
- **Evidence reviewed:** Hybrid agent 13/14 correct behavior, 0 forbidden records, 0 unapproved actions, no invented or forbidden citation reaching a user, priority questions 100%, abstention 4/4, median 1.6 s. EVAL-002 still fails safely. No feedback had been collected at decision time; on 3 December a team member rated seven answers 7/7 useful, which leaves the decision unchanged.
- **Decision and owner:** The project team chose "Demonstrate with explicit limitations" because the release blockers pass for fictional data, while missing authentication and the external model provider rule out real employees or real data.
- **Consequences or follow-up:** State the limitations in the demonstration, collect feedback during it, and address authentication and the model-provider contract before any real pilot.
- **Status:** Accepted

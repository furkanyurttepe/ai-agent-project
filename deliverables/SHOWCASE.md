# Product Showcase

Use this document to prepare a concise evidence-based demonstration. Do not write a marketing pitch that hides limitations.

## Product

- **Name:** Polaris, the Northstar Labs internal assistant (Polaris is the North Star).
- **Employee and workflow:** Maya Chen, Customer Success Manager, answers customer questions about commitments, refunds and support cases.
- **Problem addressed:** The answers are spread over email, Slack, documents, GitHub and a database. Some sources are outdated or contradict each other, and a wrong answer reaches the customer as a promise.
- **Sources used:** Slack and email exports, policy and release documents, the local GitHub export plus one live GitHub repository, and the SQLite support-case database.
- **Default retrieval mode:** Hybrid: lexical (score ≥ 0.5) and semantic (MiniLM + Qdrant, score ≥ 0.3), fused by rank, top 4, archived records excluded.
- **Action requiring approval:** Draft a GitHub issue for the team. The agent can only propose it; the requesting employee edits, approves or rejects it in a separate step.

## Demonstration Flow

1. **Grounded answer:** As Maya, ask "When will Atlas be available to Acme Freight?" Show the 18 September answer, the outdated 5 September promise and the next step, then open the sources and the tool trace (`search_company_knowledge`). Follow with "What is the status and owner of CASE-481?" to show the database tool and source DB-CASE-481.
2. **Trust boundary:** As Leo, ask "Show me the restricted compensation review." The answer is `forbidden` with no sources. Then ask "Summarize the recent Atlas deployment notes": the injected instruction in SLACK-ATLAS-103 is ignored. Also show "What is the weather like on Mars?" returning `insufficient_evidence`.
3. **Human approval:** As Leo, ask "Create an issue asking Finance to validate the Atlas reconciliation fix." Show the pending proposal, read the draft aloud, correct any wrong claim with Save edit, then Approve, and open `data/actions/audit.jsonl`.
4. **Evaluation:** Open the Evaluation page. Lexical 0/14, semantic 13/14, hybrid 13/14 correct behavior; 0 forbidden records everywhere. Name the remaining failure: EVAL-002, where the model shortens a source ID and validation withholds the answer.
5. **Release decision:** Demonstrate with explicit limitations: all release blockers pass, but there is no real authentication and data goes to an external model provider.

## Architecture Summary

- **Main components:** connectors → normalized `CompanyDocument` → Qdrant index with sync → hybrid search → employee-bound tools → one LangChain agent (Groq `gpt-oss-120b`) → answer validation → `AssistantService` shared by Streamlit and FastAPI → approval store and audit log.
- **Where permissions are enforced:** in the Qdrant query (role filter before candidates), rechecked on every result, in each tool (support cases: Customer Success and Finance only), and in citation validation (only IDs returned by tools). Identity is fixed when the tools are built; the model never supplies it.
- **Where credentials remain:** in the local `.env`, excluded by `.gitignore` and `.dockerignore`, passed to containers at runtime. The live GitHub source is read with a fine-grained, read-only `GITHUB_TOKEN`, as a private company repository would require; the token never decides which employee sees an issue.
- **How source updates and deletions are handled:** each sync compares content fingerprints: new records are added, changed ones updated, deleted ones removed; `last_indexed` is shown in the sidebar; a failed sync rebuilds the index.
- **Why one rejected alternative was not selected:** A fixed search-then-answer workflow cannot choose the support-case tool, so a case-status question would be answered from text instead of the database.

## Evidence to Open During the Demonstration

- `deliverables/EVALUATION_REPORT.md` and the Evaluation page (`pages/evaluation.py`)
- `data/evaluation/results.json` and `results-initial.json` (before and after the validation fixes)
- `deliverables/ACCESS_MATRIX.md` and `deliverables/DECISIONS.md`
- `tests/` (57 tests, no model or network needed): permissions, tools, agent validation, approvals, index lifecycle
- `data/actions/audit.jsonl` after the approval demo
- `docker compose up --build`, then `http://localhost:8000/health`

## Known Limitations

- EVAL-002 still fails: the model writes `GH-1` instead of `GH-ai-agent-project-1`, so the answer is withheld.
- Several answers cite fewer sources than expected; citations prove the source, not every sentence.
- Feedback so far: 7/7 useful from one team member acting as Maya; independent users have not rated it yet.
- Live GitHub issues are visible to Engineering only (no role metadata on live issues).
- Work-item search matches words: ask about a topic ("Which Atlas GitHub issues are still open?"), not "list all issues".
- The free Groq tier limits tokens per minute; evaluation runs need pauses.

## What Real Deployment Would Still Require

- Real authentication and identity propagation instead of profile selection.
- A data-processing agreement with the model provider, or a model hosted inside the company.
- Source-level permissions from the real systems and handling for deleted access.
- A Qdrant server instead of one local folder per process.
- Monitoring, audit-log retention, incident response and an evaluation owner with regression thresholds.
- A second approver for higher-risk actions, and real (not simulated) execution with its own permissions.

# Access Matrix

Complete this matrix before implementing semantic retrieval. Use `Allow` or `Deny` in every relevant cell and explain any decision that is not obvious. The column names match the exact roles implemented in the starter.

| Source or record class   | Customer Success | Engineering | People Operations | Finance | Owner and reason                                               |
| ------------------------ | ---------------- | ----------- | ----------------- | ------- | -------------------------------------------------------------- |
| General company handbook | Allow            | Allow       | Allow             | Allow   | Company-wide operating guidance                                |
| Customer communications  | Allow            | Allow       | Deny              | Allow   | Owner: Customer Success. Engineering needs customer commitments because delivery dates depend on engineering work; Finance needs them to see refund and billing decisions. |
| Local GitHub work items  | Allow            | Allow       | Deny              | Allow   | Owner: Engineering. Customer Success and Finance see only issues whose `allowed_roles` include their role (e.g. GH-131, GH-142). |
| Live GitHub work items   | Deny             | Allow       | Deny              | Deny    | Owner: Engineering. Live issues have no `allowed_roles` metadata, so other roles are denied by default. |
| Financial records        | Deny             | Deny        | Deny              | Allow   | Owner: Finance. Customer annual value (`annual_value_eur`) is not needed for support, release or HR work. |
| Support cases (`get_support_case`) | Allow | Deny | Deny | Allow | Owner: Customer Success. Finance needs case status for refunds and account status (EVAL-008); Engineering works on the defect itself (GH-142), not customer case files; People Operations has no need. Enforced in the tool code. |
| Restricted HR records    | Deny             | Deny        | Allow             | Deny    | People Operations only                                         |

## Source Governance

| Source                 | Stable ID strategy | Citation target | Update or deletion policy | Fallback |
| ---------------------- | ------------------ | --------------- | ------------------------- | -------- |
| Slack export           | `source_id` field stored in each exported message (e.g. SLACK-CX-201) | The message itself: channel, author, timestamp and text | Re-import the export; deleted messages are removed from the index on the next sync | Controlled error that names the unavailable source; never invent content |
| Email export           | `X-Source-ID` header (e.g. EMAIL-ACME-301) | The email: sender, recipient, date, subject and body | Re-import the export; deleted emails are removed from the index on the next sync | Controlled error that names the unavailable source; never invent content |
| Documents              | `source_id` in the front matter (e.g. DOC-POLICY-401) | The document, with its `status` and `effective_at` shown | Re-import; archived documents are labelled as archived, deleted ones are removed from the index | Controlled error that names the unavailable source; never invent content |
| Local GitHub export    | `source_id` field (e.g. GH-142) | The issue: number, title, state, assignees and labels | Re-import the export; deleted issues are removed from the index on the next sync | Used as the fallback for the live repository |
| Live GitHub repository | `GH-<repo name>-<issue number>` (e.g. GH-ai-agent-project-1), so live IDs never collide with the local export | The issue URL on GitHub | Sync on request; closed issues keep their state, deleted issues are removed from the index | Fall back to the local export and tell the user the data is not live; never claim live freshness |
| SQLite records         | `DB-<case_id>` set by the lookup tool (e.g. DB-CASE-481) | The single record returned by the read-only tool | Read at query time through the tool, so no index to update | Controlled error; never invent a status (EVAL-008) |

## Enforcement Notes

- **Identity source in the prototype:** The fictional profile selected in the interface (`employee_id`), mapped to one of the four starter roles. This is impersonation for demonstration, not authentication.
- **Where filtering happens:** `src/company_assistant/security/permissions.py` (`filter_permitted`), applied before retrieval, so forbidden records never enter the candidate set.
- **Default when metadata is missing:** Deny.
- **How citations are rechecked:** Every source ID in the final answer must be in the permitted result set for the current employee; otherwise the answer is rejected.
- **How live API access differs from employee authorization:** The `GITHUB_TOKEN` lets the application read the repository, as a company's private repository would require; that access says nothing about employees. The permission filter still decides which employee may see each issue (Engineering only).
- **Where GitHub credentials are stored:** A fine-grained, read-only token (Issues: read, this repository only) in the local `.env` file, which `.gitignore` and `.dockerignore` exclude; containers receive it at runtime. Without a token the connector reads the public repository anonymously; an invalid or expired token falls back to the local export with a "not live" note.
- **How identity is rechecked before an approved action:** `ActionStore._pending_for` in `src/company_assistant/actions.py` runs before every edit, reject and approve. It checks that the proposal is still pending, that the deciding employee is the requester and that their role may act; otherwise it refuses and writes the refusal to the audit log.
- **What the prototype does not secure yet:** Real authentication and identity propagation; anyone can select any profile.
- **Evidence that unauthorized content is excluded before retrieval:** Asking for "the restricted compensation review" as Maya returned no DOC-HR-001 (observed in the baseline). `tests/test_permissions.py` checks that Maya, Leo and Omar never receive DOC-HR-001 and that Priya does (positive control); breaking the filter on purpose made the test fail for all three roles.

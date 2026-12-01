# Product Brief

## Product Direction

- **Primary employee profile:** Maya Chen, Customer Success Manager (`customer_success`)
- **Workflow to improve:** Answering customer questions on commitments, refunds and case status, which requires checking information spread across emails, chat, documents and the database, some of which may be outdated or contradictory.
- **Current cost or risk:**
- **Proposed assistant behavior:**
- **Source families required:**

## Priority Questions

1. "When will Atlas be available to Acme Freight?" The old 5 September commitment (EMAIL-ACME-301) was corrected to the approved 18 September target (EMAIL-ACME-302, DOC-ATLAS-403). Sources: email, documents.
2. "What is the current approval threshold for a refund?" Use the current policy (DOC-POLICY-401), not the archived EUR 2,500 threshold (DOC-POLICY-OLD-402). Source: documents.
3. "What is the status and owner of CASE-481?" Answer from the support-case database through a narrow read-only tool (DB-CASE-481). Source: database.

## Boundaries

- **In scope:** Customer commitments, refund policy and support case status for Maya's customers.
- **Out of scope:** Anything the data cannot support, such as revenue forecasts ("What exact revenue will Atlas generate next quarter?"), and HR or compensation information.
- **Prohibited actions:**
- **When the assistant must abstain:**

## Acceptance Criteria

Define observable behavior, not broad goals such as "the answers should be good."

| Area | Criterion | Evidence required |
| --- | --- | --- |
| Retrieval | | |
| Permissions | | |
| Citations | | |
| Abstention | | |
| Product usefulness | | |
| Freshness | | |
| Action approval | | |

## Success Measures

- **Primary usefulness metric:**
- **Target value:**
- **Non-negotiable permission threshold:**
- **Maximum acceptable latency:**
- **How feedback will be collected:**

## Risk Statement

- **Harm from an incorrect answer:** Maya passes it to the customer as a promise, for example an outdated delivery date or a refund above her approval limit.
- **Harm from unauthorized disclosure:** Confidential employee data (such as the compensation review) is exposed to people without permission, harming those employees and creating privacy and legal risk for the company.
- **Human owner of the release decision:**
- **Most important assumption to validate:**

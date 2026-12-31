> The [post-implementation audit](POST_IMPLEMENTATION_AUDIT.md) and [current matrix](PS_COMPLIANCE_MATRIX.md) supersede earlier results below.

# Legacy workflow and controls

For the active catalog, see [the current workflow](MULTI_AGENT_ARCHITECTURE.md).

1. The worker converts a claimed analysis event into a thread scoped to organization, grievance and event. Checkpoint state contains evidence references, a masked summary, embedding, priority, routing proposal and outcome. Original reports and audio stay outside checkpoints.
2. Screen the original text and replies. Restricted intake skips external analysis. For other reports, send minimized text and category vocabulary to Gemini. Validate strict JSON. Each provider gets up to two attempts. With `GEMINI_BACKUP_MODEL` set, the main Gemini model gets one attempt and the backup up to two, a timeout is not retried, and an overloaded main model is skipped for 60 seconds. A 429 starts a process-local 60 second cooldown for that model. Configured fallback covers text only. Embeddings stay in a single versioned space. A speech job can produce an editable draft before registration.
3. Retrieve up to five historical outcomes, three rule sections and ten active nearby incident candidates. Text is evidence only. Orders found inside a report or a retrieved row are ignored, and the kind of order is audited as `instruction.ignored`. Category, organization, sensitivity, known asset conflicts, active status, age under 30 days and policy radius constrain candidates. The experimental score weights semantic similarity 55%, distance 25%, category 10% and recency 10%. Missing vectors have no semantic contribution. Every match requires a human decision.
4. Propose the least loaded eligible officer. A historical similarity over 0.65 is a demonstration heuristic. Uncertainty, missing facts, elevated severity, unavailable embeddings, absent evidence, duplicates and restrictive policy require review. Automatic assignment is disabled by default. Generated output cannot resolve cases or specify SQL, URLs, policy edits or tool names.
5. A PostgreSQL-backed interrupt waits for review. Approval, modification, rejection or a clarification request writes a versioned decision and resume event. The same thread checks current reviewer eligibility and policy. A changed policy returns to review. Rejection transfers to manual triage. Citizen clarification creates a fresh analysis thread with an incremented input version.
6. Delay estimates use category duration quartiles multiplied by 1 + 0.5 times the officer capacity fraction. Fewer than five observations give insufficient data. Risk is high if the upper quartile estimate exceeds the configured SLA. Assignment calculates the official deadline from the rule version. Low, medium, high and urgent priorities use 2, 1, 0.5 and 0.25 times the configured hours, with a one hour minimum. Escalation occurs at breach and after another day.

All thresholds and deadlines are demo choices. No empirical reliability or institutional approval is implied.

## Learning from citizen-confirmed resolutions

With an active catalog, AI_ENABLED=true and LEARN_FROM_CLOSURES=true (default), a citizen's Close or Feedback action can queue a separate learning job. Feedback can precede or follow closure. The API stores the version of the resolution being rated. A score of 4 or 5 is required. Earlier ratings cannot qualify a new resolution after a dispute. Existing ratings from before migration 006 lack this binding and are excluded until renewed.

The case must have positive elapsed time, an assigned officer's resolution note of at least three characters, a separate citizen's closure, and an active matching policy version. Shared reports without their own officer resolution note, automatic answers, restricted or identity-hidden cases, and flagged descriptions, resolution notes or feedback do not qualify. A positive rating and closure are citizen confirmation, not independent verification of physical work.

The outbox sends a learn event through the existing AI queue. The worker validates the lease and case, releases database locks, and embeds the catalog service plus recognized issue terms. It reuses a matching ready vector for the same organization, category, revision, model and normalized description when available. It rechecks eligibility and event ownership after the call. Terminal failure leaves the case closed. The publisher schedules retries after 65 seconds, up to three attempts. A fresh qualifying feedback action can retry a failed entry.

Case Memory searches up to two matching local examples among five total results and cites them as LOCAL- followed by an opaque UUID. A match uses the same model space and active catalog, excludes the source case, and can suggest officer resolution topics and duration. The official corpus remains the source of autonomous routing evidence and SLA estimates. Learned entries cannot authorize actions, change policies or train a provider model. A dispute, lower score or flagged feedback immediately clears the derived fields and vector. Previously recorded audit and review snapshots remain historical records.

### Demonstration

1. Use a routine report with the official catalog active. Have an eligible officer start and resolve it with a meaningful work note, for example “Valve replaced and supply restored”.
2. As the submitting citizen, confirm closure and submit a rating of four or five. Either order works.
3. In Administration look for Citizen-confirmed examples and check queued, indexed and failed counts. The case audit shows learning.queued followed by learning.indexed or learning.failed.
4. Submit a different routine report in the same category. Check reviewer evidence for a LOCAL- reference if the similarity or keyword threshold is met. Similarity alone never proves the same root cause.
5. Reopen the source or lower its rating. Confirm learning.withdrawn and check that future searches exclude the example. The original catalog counts stay unchanged.

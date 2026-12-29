# Observability and trace release

The default `LANGFUSE_ENABLED=false` preserves local operation. To validate in a dedicated synthetic project, set `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and `LANGFUSE_BASE_URL` in the backend environment and enable tracing. Restart FastAPI and Celery. Use a development account and run the [demo](DEMO_GUIDE.md). Never place these credentials in the frontend.

`app/ai/telemetry.py` passes a UUID-derived trace identifier and an allowlist of operational fields. The draft UUID persists on the grievance. Intake, provider, graph, reviewer, monitoring and department spans use that correlation where available. Speech has a separate event correlation. Exceptions record class names. No full graph state is exported by this adapter. Local audit history and the delivery screen remain usable when telemetry is disabled.

Before sharing, inspect the entire synthetic trace in the hosted interface including SDK-generated attributes. Verify there is no citizen text, name, precise location, contact, credentials, binary data or raw exception content. Share only a reviewed example with authorization. Confirm read-only access in a signed-out browser and record the URL in the submission. No public link was created or tested in this run. The local export test below verifies correlation and filtering.

## What a step may contain

`safe()` in `app/ai/telemetry.py` checks every value before it leaves, whatever the caller passes.

| Field | What is exported |
|---|---|
| `result`, `reason`, `outcome`, `action`, `handoff`, `risk`, `language`, `provider` | A code from a fixed list. Any other text becomes `other`. |
| `model` | Only a model name set in this deployment. Any other name becomes `other`. |
| `policy_rule` | Only a service code in the form `C004`. Any other value becomes `other`. |
| `confidence`, `similarity` | A number, rounded to four places. |
| `tokens`, `attempt`, `ms`, `count`, `missing`, `policy` | A whole number. |
| `review` | True or false. |
| `refs` | Case references only. |
| `error` | The exception class name, never its message. |

Any other field is dropped. A protected case uses the single reason `protected` and does not name its service. When you add a review reason to an agent, add its code to `REASONS`. `test_telemetry.py` fails if one is missing.

## Independent check

The audit added test_real_sdk_local_export. A real Langfuse client with an in-memory OpenTelemetry exporter collected the intake, memory, duplicate, policy, prediction, gate and notification spans using the same draft trace ID. A synthetic email was absent from exported attributes. This checks local SDK behavior only. The earlier fake-client test is retained to check the metadata allowlist.

On 30 December 2026 `test_telemetry.py` added local checks of the closed lists, of steps nested under their parent, of the exported model, reason and outcome, and of protected cases. It uses the real client with an in-memory exporter. The hosted receiver, account retention and judge sharing remain unverified. The SDK also attaches its own attributes, including the project public key, so inspect those before sharing.

### Judge handoff

After human inspection and signed-out verification, set JUDGE_TRACE_URL to the operator-approved HTTPS link on the same authority as LANGFUSE_BASE_URL. The admin screen presents the link only when tracing is enabled and URL validation passes. It is never synthesized from a grievance ID. The application does not publish or grant access to a trace. See [deployment](DEPLOYMENT.md) for the complete live verification sequence.

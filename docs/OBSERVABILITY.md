# Observability and trace release

The default `LANGFUSE_ENABLED=false` preserves local operation. To validate in a dedicated synthetic project, set `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and `LANGFUSE_BASE_URL` in the backend environment and enable tracing. Restart FastAPI and Celery. Use a development account and run the [demo](DEMO_GUIDE.md). Never place these credentials in the frontend.

`app/ai/telemetry.py` passes a UUID-derived trace identifier and an allowlist of operational fields. The draft UUID persists on the grievance. Intake, provider, graph, reviewer, monitoring and department spans use that correlation where available. Speech has a separate event correlation. Exceptions record class names. No full graph state is exported by this adapter. Local audit history and the delivery screen remain usable when telemetry is disabled.

Before sharing, inspect the entire synthetic trace in the hosted interface including SDK-generated attributes. Verify there is no citizen text, name, precise location, contact, credentials, binary data or raw exception content. Share only a reviewed example with authorization. Confirm read-only access in a signed-out browser and record the URL in the submission. No public link was created or tested in this run. The local export test below verifies correlation and filtering.

## Independent check

The audit added test_real_sdk_local_export. A real Langfuse client with an in-memory OpenTelemetry exporter collected the intake, memory, duplicate, policy, prediction, gate and notification spans using the same draft trace ID. A synthetic email was absent from exported attributes. This checks local SDK behavior only. The earlier fake-client test is retained to check the metadata allowlist. The hosted receiver, account retention, parent-child nesting and judge sharing remain unverified.

### Judge handoff

After human inspection and signed-out verification, set JUDGE_TRACE_URL to the operator-approved HTTPS link on the same authority as LANGFUSE_BASE_URL. The admin screen presents the link only when tracing is enabled and URL validation passes. It is never synthesized from a grievance ID. The application does not publish or grant access to a trace. See [deployment](DEPLOYMENT.md) for the complete live verification sequence.

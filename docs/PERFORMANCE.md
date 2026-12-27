# Measured local performance · 26 December 2026

The audit exercised the official C004 draft, confirmation and citizen-detail endpoints with eight threads and eight distinct, locally signed JWT subjects. The fixture ran FastAPI in process, PostgreSQL/PostGIS/pgvector and Redis in local containers, and two threads calling the Celery task directly. Each report passed through the checkpointed graph to UNDER_REVIEW with automatic assignment off. One fixture embedding was used per report. No real Gemini, fallback, speech, SMTP or Supabase call was measured.

| Metric | Burst | Paced exercise |
|---|---:|---:|
| Accepted API requests / attempted | 192 / 192 | 480 / 480 |
| Errors | 0 | 0 |
| Reports and fixture embedding calls | 64 | 160 |
| Draft median / p95 ms | 89.35 / 686.54 | 117.31 / 184.46 |
| Confirm median / p95 ms | 105.21 / 144.76 | 87.95 / 146.62 |
| Citizen detail median / p95 ms | 63.29 / 83.11 | 55.43 / 111.33 |
| Graph task median / p95 ms | 82.68 / 104.05 | 83.42 / 104.71 |
| Enqueue to attempt median / p95 ms | 2357.50 / 2692.54 | 270.75 / 410.00 |
| Maximum analysis backlog sampled | 64 | 8 |
| DB connections at sample | 4 | 4 |
| Redis used bytes at sample | 1,826,640 | 1,969,080 |
| Test process peak RSS KiB | 264,072 | 282,008 |
| Test process CPU seconds | 5.77 | 13.57 |

The burst API phase took 2.67 s. Workers drained only after submission. The paced run sent 20 batches of eight at 3.1-second intervals and drained between batches over 59.62 s. Wait includes this deliberate batching. Queue data covers analysis jobs only. Redis values are instance totals. RSS covers pytest, API and task threads together. Connection samples exclude transient peaks. These measurements were taken during the audit after the history and forecast changes. Subsequent work touched simulated notification rendering, administrative metrics and setup checks outside these measured endpoints. They do not measure external latency, network throughput, production prefork memory, slow consumers or a sustained production capacity. The earlier k6 results used the legacy single-step API with different traffic.

## Reproduction

Use [the test environment](TESTING.md) with the disposable local database. Both runs reset its organization data. Run each in a separate minute if needed to stay under the IP request budget.

```bash
PYTHONPATH=.:tests pytest -qs ../tests/load/audit.py
SUSTAINED=1 PYTHONPATH=.:tests pytest -qs ../tests/load/audit.py
python -m app.ai.evaluate_catalog
```

## Offline accuracy diagnostic

Before adding screened example matching, local labels produced 52 correct suggestions and 748 abstentions. Screening flagged 118 of 127 protected rows. After the changes, local labels plus history produced 667 correct suggestions, zero wrong suggestions and 133 abstentions. Screening identified all 127 protected rows and flagged 17 routine rows. The tool excludes identical masked complaints from the comparison pool. Nearby templates recur with different localities and the audit used these files for development. This is a regression diagnostic on supplied synthetic data. Obtain a genuinely independent labeled set before calibration. The separate legacy `app.ai.evaluate` script calls external providers and uses legacy categories.

## Resource controls

Eligible drafts can reuse a model-specific vector at confirmation. A bounded process cache holds only screened synthetic references by tenant and revision. The model budget uses Redis counters, expiring concurrency leases, shared cooldown after 429, and jitter before the second attempt. API and worker need the same Redis database. Configurable starting values are 60 requests/minute and two concurrent requests per provider/model. Align them with approved account quotas. Monitor quota failures and manual review backlog. The budget does not coordinate token spend or daily limits.

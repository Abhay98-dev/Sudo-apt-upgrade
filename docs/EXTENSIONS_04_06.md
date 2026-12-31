# Field verification and recurring hotspots

## Integration

Field verification is migration `013` and the decision audit is `014`. They follow linked tasks `010`, WhatsApp `011` and privacy `012`, so the chain is `009 → 010 → 011 → 012 → 013 → 014`. Verify a single head with `cd backend && uv run alembic heads`. A test database that ran this branch while it still used `011` and `012` is refused by Alembic. Recreate a disposable fixture or reconcile the schema on a copy before upgrading a persistent database.

Before deployment check `uv run alembic current` using the intended database. For a database at the expected parent, take a restorable backup, run `uv run alembic upgrade head`, reapply the runtime grants in `infrastructure/grants.sql` as the schema owner if using separate roles, and deploy the matching API and UI together. A database reporting the older experimental revision `workflows` is outside this branch's history. Compare the schemas and plan a separate reconciliation before upgrading it. Do not stamp a revision to bypass that mismatch. Downgrading removes descriptors, decisions and inspection history. Use a restored snapshot for a rollback that needs those records.

## 04 · Field verification

1. A citizen submits a road defect with a confirmed pin and an original site photo. Use a synthetic report and an image you have permission to use. The first verified citizen image is the reference. Under the live `before_after` rule the citizen can supply a missing photo through the policy panel.
2. The assigned officer starts work, adds the repair note and selects a JPEG or PNG. Choose **Send photo for review**. The case stays in progress. A policy allowing notes alone still accepts a note if no photo check has started.
3. Compare the complaint, note and labeled photos. The check describes image differences, possible reuse, time order, distance from the pin, and uncertainties. Try the same photo twice or crop the middle 70% of the reference. For the plausible path, use a clear second image with a later capture time and a nearby geotag. A small visual difference alone cannot establish what was physically fixed.
4. A cleared reviewer opens **Reviews → Repair photos awaiting review**. Enter a reason and choose **Request another photo** or **Approve evidence**. Missing time, GPS or sharpness warrants corroboration. Camera metadata can be edited. No fraud verdict is generated.
5. The officer can replace rejected evidence, or finish the approved repair using **Resolve**. Approval binds the submitted image, note, owner and case version. It never closes the case. The citizen can then close or dispute using the existing workflow.

Uploads store private descriptors in the application schema. The object store receives sanitized image bytes. Prior uploads have no descriptors until a new photo is supplied. Staff reports omit raw coordinates, camera times and hashes. Citizens cannot see reviewer reasons or pending and rejected officer photos. Exact matching checks eligible images in the same organization, excluding protected cases. Visual archive comparisons use up to 500 recent images. Regional hashes can miss arbitrary crops or match similar backgrounds. No external vision provider is called.

## 06 · Recurring hotspots

- Admins use **Duplicates & Hotspots**. Officers expand **Preventive inspections** on their work queue. The officer view only includes assigned cases. Restricted reports and hidden identities are excluded in both views.
- Use three reports linked to a single incident. They form one duplicate group. Then compare separate nearby pipeline leaks months apart with an earlier documented repair. A nearby road repair adds context to the hypothesis. A different category alone cannot establish a repeat.
- Defaults cover 365 days and a maximum 200 m separation between incident centres. The same category must return at least seven days after a recorded resolution. A missing resolution time cannot prove the order. The API flags truncation after 5,000 records.
- Inspect the tracking references, dates, approximate locations, repair dates and uncertainty. An officer can record a reason and recommend or decline an inspection once per proposal. The server rechecks the cited reports. A recommendation creates no automatic work order. Cross-department findings may only be visible to admins and reviewers when the assigned officer has too few related reports.

## Checks

Run `./infrastructure/check.sh` from the repository root with Docker available. It uses a dedicated test database and Redis database 14. The test fixtures replace data in the test database. Never point them at a shared project.

| PDF item | Evidence in the repository |
| --- | --- |
| 01 | `backend/tests/test_policy.py` and `test_policy_versions.py` exercise ordered updates, idempotency, invalid data, local policy, original deadlines and missing fields. |
| 02 | `test_guard.py`, `test_agents.py` and `test_telemetry.py` cover multilingual administrator requests inside genuine reports, untrusted retrieval, audit events and trace redaction. |
| 04 | `test_person_c.py`, `test_field_checks.py`, `test_damaged_photo.py` and `tests/e2e/test_browser.py` exercise deterministic synthetic images, privacy, reviewer decisions and resolution. |
| 06 | `test_person_c.py`, `test_field_checks.py` and `test_limits.py` cover duplicates, category and repair timing, clustering, visibility and officer decisions. |
| 07 | `test_ladder.py` covers the dispute, supervisor and senior deadlines, idempotency, retained evidence and intervention using the simulated clock. |

The tests use isolated synthetic data and a private-storage stand-in. Validate real camera metadata and private bucket access separately. Extensions 03 and 05 remain with the other contributor.

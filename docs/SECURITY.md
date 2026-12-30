> The [post-implementation audit](POST_IMPLEMENTATION_AUDIT.md) and [current matrix](PS_COMPLIANCE_MATRIX.md) supersede earlier results below.

# Development security and retention

Use only synthetic information. The API validates Supabase JWT signatures via the configured JWKS and checks subject, issued-at, expiry, audience and issuer. Roles come from active membership. Open signup enrolls citizens for the configured tenant. Disable open enrollment or isolate identity projects before any private pilot. Browser requests use explicit bearer credentials and restricted origins.

The API caps requests and uses Redis per-IP minute counters with a per-process fallback. Set trusted proxy handling explicitly before hosting. Supabase owns sign-in throttling. SQL parameters, bounded pages, typed model output, append-oriented history, restricted visibility, deterministic policies, worker leases and version-checked writes are complementary controls. Never log request bodies, JWTs, signed URLs, precise locations or AI prompts. Keep access logs off for sensitive URLs.

Only the backend has storage privileges. The upload ticket is an owner-scoped server reservation. The API verifies bytes before writing to private storage. Images are decoded and re-encoded to remove metadata. Audio is checked for Opus and container signatures. This is limited validation. Add full media validation, scanning and orphan cleanup before accepting real files.

## Data flows

Supabase processes sign-in identities, application records and private attachments. When enabled, Gemini and the approved text fallback can receive masked synthetic text. Only the configured embedding model receives normalized summaries and approved historical text. The speech service receives opted-in raw recordings before transcript review. Opt-in SMTP sees an address and generic notice. Map tiles can reveal the viewed area and network address to the tile service. Word filters cannot guarantee removal of identifiers or sensitive content.

## Demonstration retention policy

Use an isolated development project. Remove synthetic submissions, audio, identity accounts, checkpoints and exports within 30 days of the demonstration. An authorized operator must inventory database references and storage keys, verify any retention obligations, purge in dependency order, expire backups and verify access removal. Deletion is manual and requires operator approval. Retain only aggregate test evidence afterward. This is a proposed demo practice. Institutional retention, real-data consent, provider terms, backup schedules and independent security review remain open.

## Audit changes · 26 December 2026

- The app grants script limits membership inserts to organization and subject columns. Enrollment uses the database citizen default. Apply grants after migrations and checkpoint creation using a separate operator connection. The regression uses a transaction-local non-login role to verify assignment with the example privileges, denial of answer insertion and denial of role-column insertion. Production should further separate operator, API and worker permissions.
- The operator CLI takes an exclusive role lock. Draft confirmation, review decisions and case mutations recheck active membership, role and clearance under shared locks. Direct privileged SQL outside that CLI can evade the coordination. Resume checks the stored review, thread, case version, active role, clearance and current officer eligibility. The executor checks event ID, organization, grievance, kind, exact payload, lease and expiry before mutating.
- Protected flags on a draft remain sticky across edits. Unknown category confirmations with an active master take a conservative restricted path. Private reports bypass downstream external classification and embedding. The reviewed C030 scenario hid location and name. The SDK export test verified absence of a synthetic email. These checks do not prove complete redaction.
- A citizen can confirm a newly recognized routine service on an initial, undecided review where only the category was missing. The server verifies ownership, the unchanged original draft, absence of privacy flags, a strong local match and the active catalog under a review lock. Confirmation makes the original details, attachments and location available under ordinary role rules. The original draft and superseded review remain available for audit. No background job silently changes the visibility of old reports.
- Mock HTTP accepts only matching outbox content and a private bearer credential. It checks restricted status before receipt. Delivery goes to loopback, or to an HTTPS host listed in DISPATCH_ALLOWED_HOSTS. Any other DISPATCH_URL stops the backend at startup. Delivery ignores HTTP proxy settings and refuses redirects. The mock route now shares API request bounds. Never expose this path over a public reverse proxy.
- Refused case actions are audited only when the case exists in the caller's own organization. This includes a signed-in user who has no access to that case: they still receive 404, and one `denied` entry naming them is added to that case's audit log. The entry is not shown in the citizen timeline. Unknown case numbers and cases in other organizations add no entry.
- Shared Redis limits model requests per minute and concurrent in-flight calls. If it is unavailable, hosted provider attempts fail closed. Submission and manual handling remain available. No contact address from the supplied CSVs was used.
- Reopened cases detach from resolved incidents and increment the input revision. A previous answer cannot automatically resolve the dispute. Automatic physical resolution is unsupported. Protect the independent writer that provisions trusted answers and keep the category allowlist empty until approved.

### Instructions inside reports · 30 December 2026

- Text that tries to direct the system (override the rules, reveal prompts, change a status, grant access or disclose data) is detected locally by `backend/app/ai/guard.py`, with no provider call. The report continues as an ordinary complaint. The order is left out of the text used for analysis, and an `instruction.ignored` audit entry records only the kind of order, never the citizen's words.
- Detection is a second layer. Permissions do not depend on it: roles, active policy and signed-in users decide every action, and report text has no authority over any of them.
- Official and learned rows that contain such orders are withheld from retrieval evidence and noted on the case.
- Masking before AI use now covers introduced or titled names and addresses in English, Hindi, Marathi and Hinglish. Ticket numbers and dates stay readable. The stored original is unchanged. After an introduction such as "my name is", the name is hidden in any script. A name written with no introduction or title can still be missed, so masking is not proof of complete redaction.
- With AI off, a report posted straight to `/grievances` is not checked by the worker, so no entry is written. The confirmed-draft path always checks.

### Drafts on the device · 30 December 2026

- The New report form keeps one unfinished report per signed-in person in browser storage for up to 7 days. It is saved only after `/drafts/screen` says that the report is not private and its service is known. If the check cannot be reached, nothing is saved. If a saved report becomes private, the copy is removed.
- Photos, voice recordings and the AI choice are never kept. "Clear draft" and signing out remove the copy. A session that expires by itself keeps it for the same person's next sign-in.
- A request with no answer is sent again with the same key when the connection returns, so the server registers one case. This works while the New report page is open. A private report is retried from memory only.
- Private wording that the rules do not recognise can still be saved on the citizen's own device once an ordinary service is chosen. The "Restricted handling" box always prevents saving.

### Handoff controls

The combined launcher generates an ephemeral mock token if the operator supplied none. It exports this after launching the frontend. Restarting the launcher rotates an ephemeral credential. Use a separate fixed backend-only secret when running processes separately. Notifications store only fixed template copy in the simulated email and WhatsApp fields and omit the external previews for protected cases. No real recipient is needed.

Only administrators may fetch operational provider counts or the configured judge URL. The URL filter requires the configured Langfuse HTTPS authority and excludes credentials, query parameters, fragments, whitespace and backslashes. It cannot inspect the contents or sharing policy of the destination. Use a dedicated public synthetic trace and verify it signed out. A public URL must never point to a real individual's case.

## Citizen-confirmed case memory

Only catalog labels and fixed issue vocabulary are sent to the embedding service. Raw reports, officer text, files, feedback, identifiers and locations are excluded. The outcome contains only confirmation and fixed work topics. The reference displayed to staff is independent of the tracking ID. This approach sacrifices narrative detail and can miss uncommon descriptions. It relies on trusted catalog labels and heuristic sensitivity checks. The database retains a private link to the source grievance for withdrawal. Local examples are advisory and capped at two per search. Use LEARN_FROM_CLOSURES=false to stop new learning, restart the API and all workers, and review existing entries separately. This switch does not erase prior records.

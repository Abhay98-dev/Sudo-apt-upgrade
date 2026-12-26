# Development security and retention

Use only synthetic information. The API validates Supabase JWT signatures via the configured JWKS and checks subject, issued-at, expiry, audience and issuer. Roles come from active membership. Open signup enrolls citizens for the configured tenant. Disable open enrollment or isolate identity projects before any private pilot. Browser requests use explicit bearer credentials and restricted origins.

The API caps requests and uses Redis per-IP minute counters with a per-process fallback. Set trusted proxy handling explicitly before hosting. Supabase owns sign-in throttling. SQL parameters, bounded pages, typed model output, append-oriented history, restricted visibility, deterministic policies, worker leases and version-checked writes are complementary controls. Never log request bodies, JWTs, signed URLs, precise locations or AI prompts. Keep access logs off for sensitive URLs.

Only the backend has storage privileges. The upload ticket is an owner-scoped server reservation. The API verifies bytes before writing to private storage. Images are decoded and re-encoded to remove metadata. Audio is checked for Opus and container signatures. This is limited validation. Add full media validation, scanning and orphan cleanup before accepting real files.

## Data flows

Supabase processes sign-in identities, application records and private attachments. When enabled, Gemini and the approved text fallback can receive masked synthetic text. Only the configured embedding model receives normalized summaries and approved historical text. The speech service receives opted-in raw recordings before transcript review. Opt-in SMTP sees an address and generic notice. Map tiles can reveal the viewed area and network address to the tile service. Word filters cannot guarantee removal of identifiers or sensitive content.

## Demonstration retention policy

Use an isolated development project. Remove synthetic submissions, audio, identity accounts, checkpoints and exports within 30 days of the demonstration. An authorized operator must inventory database references and storage keys, verify any retention obligations, purge in dependency order, expire backups and verify access removal. Deletion is manual and requires operator approval. Retain only aggregate test evidence afterward. This is a proposed demo practice. Institutional retention, real-data consent, provider terms, backup schedules and independent security review remain open.

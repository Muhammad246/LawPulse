# LawPulse v1.0 | Free non-commercial demonstration

These are instructions for a separately authorized release. Creating services, applying a Blueprint or importing a Vercel project can publish the application. No paid tier, custom domain, production records or confidential material is needed.

## Source and release order

1. After approval, use a **personal private GitHub repository** owned by the Vercel Hobby user. [Hobby excludes private organization repositories](https://vercel.com/docs/git). Grant each integration access only to this repository. Review the candidate file list and secrets before the first commit. Include `tests/evaluation.json`, requirements, the frontend lockfile, configuration and example environment files. Keep local dotenv files, sample and upload folders, Docker data, backups, caches, logs and `.local/` private. Never reset the evaluation ledger or STOP marker.
2. Choose the intended stable production frontend origin, for example `https://lawpulse-demo.vercel.app`. If Vercel assigns a different name, update Render's exact origin before testing. Never use a wildcard or add previews.
3. Prepare Atlas and Render. Verify the service hostname in the owner's dashboard before editing the Vercel rewrite. Deploy the frontend only after readiness succeeds. Do not send any AI requests as part of setup.

## MongoDB Atlas M0

1. In Atlas create a separate project and choose Free (M0) in a supported region near Render. Decline paid options. Use an empty cluster without sample data. Under Database Access create a password user with only `readWrite` on `lawpulse`. Leave local Docker, its users and volumes alone.
2. In Network Access allow only the [outbound CIDRs of the Render service](https://render.com/docs/outbound-ip-addresses). If those appear only after creation, the first startup can fail until access is configured. Retry startup after the list becomes active. Never allow the whole internet. These shared egress ranges do not identify trusted HTTP proxies.
3. Choose Connect → Drivers → Python and use the supplied SRV hostname. Percent-encode the username and password separately. Store the following shape privately as `MONGODB_URI` on Render.

```text
mongodb+srv://<user>:<password>@<cluster-host>/?authSource=admin&tls=true&retryWrites=true&w=majority
```

4. `MONGO_DATABASE=lawpulse` selects the fresh database. Startup requires authenticated, certificate-verified TLS, ping, replica-set identity, logical sessions and read access. Index creation initializes contracts, analysis, accounts, session expiry, limits and review slots. Verify unique filename and email indexes, owner lookup indexes and TTL indexes in Atlas. Readiness checks connectivity and read access again. To verify actual transactions after approval, register a disposable user, save an approved synthetic sample without analysis, delete it and confirm it is absent after refresh and in Atlas. Readiness alone does not prove commit or rollback.
5. [Free cluster restrictions](https://www.mongodb.com/docs/atlas/reference/free-shared-limitations/) include limited storage, shared resources and restricted backup tools. Plan for inactivity pauses. Do not assume managed backups.

## Render Free

Use the repository root and [render.yaml](render.yaml). Select Python 3.13 via `.python-version`, web service, Free, one process, no persistent disk, automatic deploys off. The first Blueprint apply still starts a deployment. Build and start commands in order follow.

```sh
python -m pip install -r requirements.txt && python -m pip check && python -c "from app.demo import samples; samples(); from app.service.groq_analyse import fixed_tokens; fixed_tokens()"
python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --no-access-log
```

The build downloads the public tokenizer vocabulary to the service cache and checks the approved fixtures. Use the same working directory at runtime. The Blueprint supplies these values.

```dotenv
APP_ENV=production
DOCUMENT_MODE=synthetic
LLM_PROVIDER=groq
GROQ_MODEL=openai/gpt-oss-120b
GROQ_REASONING_EFFORT=low
TIKTOKEN_CACHE_DIR=.tiktoken-cache
OUTPUT_TOKENS=4608
GROQ_TPM=8000
GROQ_TPD=200000
GROQ_RPM=10
GROQ_RPD=100
ANALYSIS_CONCURRENCY=1
PROVIDER_SECONDS=65
MONGO_DATABASE=lawpulse
```

Enter the four remaining inputs in Render's environment settings.

| Name | Value |
| --- | --- |
| MONGODB_URI | Private Atlas URI above |
| GROQ_API_KEY | Private key for the free organization |
| CORS_ORIGINS | Exact production Vercel HTTPS origin without a path or trailing slash |
| FORWARDED_ALLOW_IPS | Comma-separated verified immediate Render ingress proxy IPs or CIDRs |

Confirm ingress addresses and header sanitization with Render before launch. Do not guess, trust all proxies or substitute Atlas egress ranges. Verify HTTPS recognition and client IP handling through both hops. Shared proxy IPs can combine rate limits. If trust cannot be verified, stop. Keep access logs disabled. Inspect only request IDs, route templates, status, durations and sanitized provider metrics. Never log bodies, session headers or keys.

Set health check path `/ready`. Only anonymous Render GET `/ready` without a query, cookie or authorization may use HTTP. Check HTTPS `/health` for liveness and `/ready` for database health. Neither calls a model. Leave Gemini keys unset. Gemini remains optional in code with no automatic fallback.

## Vercel Hobby

1. Edit [frontend/vercel.json](frontend/vercel.json) before publishing. Replace `lawpulse-api.invalid` with the verified Render hostname only. The reserved placeholder deliberately cannot receive data. Keep the source `/api/:path*` and destination `https://<assigned-host>.onrender.com/:path*`. Use a fixed trusted HTTPS destination. This [external rewrite](https://vercel.com/docs/rewrites) strips only `/api` and retains query parameters. Keep SPA routes and security headers. Never enable caching for authenticated responses.
2. Select Hobby for personal non-commercial use, root `frontend`, Vite, Node 22.x, `npm ci`, `npm run build`, output `dist`. Set only `VITE_API_BASE_URL=/api` for the public build. Keep system variables enabled for the build guard. Never expose database or AI credentials. Avoid connecting preview builds to production. A preview can still contact the fixed public API, so restrict access to the project and verify origin rejection.
3. Check `/api/health`, `/api/ready` and `/api/` through Vercel. Confirm JSON, synthetic mode, Groq and the 100-second deadline. Ensure no redirects to Render, especially on `/api/contracts/` and `/api/analysis/`. Refresh a nested analysis route to verify the SPA.
4. From the production frontend register a fictional account. Inspect response flags without copying values. Confirm `__Host-lexpulse` on the Vercel host with Secure, HttpOnly, SameSite=Strict, Path=/ and no Domain. Verify `Cache-Control: no-store`, refresh, `/api/auth/me`, logout, cookie removal, 401 after logout and login again. Confirm an absent `X-LexPulse: 1` or wrong Origin on a POST gives 403. Verify cross-account denial. Stop if the proxy drops Cookie, Set-Cookie, Origin or required headers. Keep cookie protections intact.

## Timing and free quotas

[Vercel's external proxy limit](https://vercel.com/docs/limits) is 120 seconds. [Render Free](https://render.com/docs/free) can sleep after 15 idle minutes and take about a minute to wake. It has a shared monthly hours allowance and ephemeral storage. Check readiness immediately before a demo. Do not run keep-alive jobs.

Groq gets 65 seconds, with an outer provider guard at 70. The endpoint deadline is 100 seconds total including validation and persistence. Cleanup can take another 10 seconds, leaving about 10 seconds for transit on a warm service. The browser allows 130 seconds. A cold request or slow inference can exceed the proxy limit. Check history before retrying. No synchronous guarantee is possible on these tiers.

If reliable cold analysis becomes mandatory, the smallest follow-up is an authenticated 202 submission with an owner-scoped, idempotent MongoDB job. Claim it using an expiring lease in the existing service, persist validated results transactionally and poll by owner. Resume pending work after restart and flag uncertain provider outcomes for manual review without resending. This would require separate approval and cannot guarantee uninterrupted execution during free-service sleep.

Check [Groq quotas](https://console.groq.com/docs/rate-limits) against the actual organization before use. Requests share counters. The input estimate includes the native schema, prompt, extraction limitations and a formatting margin. The completion reserve includes reasoning, caps at 4,608 tokens and needs at least 2,048. Oversized inputs fail before submission. Incomplete results fail validation. No slicing or automatic provider switch. Keep [Groq privacy settings](https://console.groq.com/docs/your-data) under review. Confidential processing is excluded.

## Rollback

Stop new reviews, drain active work and record the last known compatible frontend and backend revisions and non-secret configuration. Restore the previous Render revision and its environment, verify readiness, then promote the matching prior Vercel deployment. Verify its rewrite still points to the owned service. Repeat login, authorization and synthetic checks. If no safe revision exists, suspend access. Never roll back the database automatically.

## Privacy and storage

Keep DOCUMENT_MODE=synthetic. The upload form uses the eight approved texts. The server rejects other text and PDFs in demo mode, replaces submitted filenames and checks the stored text again before analysis. Do not send actual client files even to test rejection. The check cannot prevent a person from transmitting arbitrary bytes to the HTTP server. A confirmation cannot verify confidentiality.

Keep Gemini disabled for this free profile. Review provider terms and transfer obligations before any change.

New records persist extracted text, metadata, users and analyses in MongoDB. No permanent Render disk is required. Original uploads are not recoverable from extracted text. Temporary upload handles are request-scoped. PDFs run in a separate process with a 384 MiB memory limit and a timeout. Scanned-only, encrypted and malformed PDFs require searchable, unencrypted replacements. Partly unreadable pages limit review. No OCR or malware scanning. Legacy uploads/ and samples/ stay private and local.

## Recovery and historical ownership

- Agree on restore time, acceptable loss, retention and access controls. Schedule encrypted, access-restricted snapshots and test restores before relying on them. If snapshots are unavailable, pause writes, drain reviews, and use MongoDB Database Tools [mongodump](https://www.mongodb.com/docs/database-tools/mongodump/) for a consistent database archive with a protected configuration file. Never store backups in Git or the web root.
- Restore to an isolated, empty database with namespace remapping using [mongorestore](https://www.mongodb.com/docs/database-tools/mongorestore/). Avoid overwriting the source. Keep sessions, temporary rate counters and concurrency leases out of the restored live service. Verify account identities, owner relationships, indexes, counts, deletion markers and authorization tests. Reconcile intervening deletions before reopening. Record recovery timings and require owner approval for cutover.
- No automatic ownership migration. Do not infer ownership from filenames, emails, timestamps or registration order. Keep unowned rows excluded. For any later migration, obtain explicit written approval for a manifest of exact contract IDs, associated analysis IDs, target immutable account IDs and supporting ownership evidence. Store it securely outside Git. Back up first. Dry-run counts and check for mismatches, existing ownership, missing parents, active reviews or ambiguous claims. Stop on any discrepancy.
- Rehearse on synthetic data. Only after approval, in an isolated maintenance window on a replica set, use a transaction per approved group. Match the exact IDs and absent/null owner fields, confirm every analysis references its approved parent and the target account exists, and set only owner_id to the account ID string. Require exact match counts or abort. Preserve original IDs, evidence, dates and content. Verify target-only access and unrelated-user denials. Record before/after ownership state without text. If needed, under separate approval revert ownership only where the manifest still matches. Do not move legacy files or records to another service without explicit permission.

## Release checks

- Review candidate files before any Git initialization. Never include environment secrets, uploads, samples, local virtual environments, database files, backups, logs, evaluation ledgers, keys, build output or dependency caches. Include .env.example placeholders, tests/evaluation.json and the dependency lockfile. Keep the protected cumulative request ledger across evaluation machines. Never reset the budget on checkout.
- Confirm TLS, trusted proxy behavior, /health and /ready, blocked documentation endpoints and anonymous 401 responses. Verify exact CORS, anti-forgery header checks, secure host-only cookies, login, logout, expiry, deep-link refresh and cross-account denials.
- Test synthetic-only upload, blocked arbitrary text, review consent, transaction rollback, concurrent review exclusion, restart persistence, deletion and an isolated restore. Use mocked provider responses unless separately cleared under the remaining evaluation budget. Do not refresh the live evaluation during a release smoke test.
- Preserve the cumulative ledger, failed attempts and STOP marker. The 16-request ceiling applies across environments. No live model requests are part of deployment checks.


## LawPulse demonstration policy and compatibility

The owner selected a seven-character minimum for the demonstration. This is not recommended for a password-only production service handling confidential legal documents. Revisit the policy before such use. Existing Argon2id hashes require no migration.

Keep these legacy identifiers across upgrades to preserve compatibility.

- Keep existing local database names and `lex_accounts`, `lex_sessions`, `lex_limits` and `lex_slots` collections for account, session, rate limit and concurrency continuity.
- Keep `__Host-lexpulse` and `lexpulse_dev` cookies and the `X-LexPulse` anti-forgery header on both sides of the API.
- Keep `lex-theme`, `lex-session-change` and the `lex-expired` event for preferences and session synchronization. Keep the `lexpulse` logger for monitoring compatibility.

## Local fictional document testing

For local development only, use `APP_ENV=development` and set `DOCUMENT_MODE=reviewed` in the untracked root `.env`. Restart FastAPI and refresh Upload. Process environment overrides the root file, which overrides `app/.env`. The API root reports `document_mode`. Reviewed mode allows searchable PDFs and UTF-8 text. Use fictional documents only. Upload and preview do not call either provider. Starting analysis after consent can make a live request.

To test the eight approved samples, set `DOCUMENT_MODE=synthetic` and restart. Production startup rejects reviewed mode. Never deploy local environment files. Keep the evaluation ledger and stop markers intact. A provider 503 means no usable response was received. Check review history after a database error before submitting another analysis.


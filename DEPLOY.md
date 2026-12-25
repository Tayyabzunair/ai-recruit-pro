# AI Recruit Pro release guide

## Select a mode

| Mode | Storage | Access | Integrations |
| --- | --- | --- | --- |
| Development | Local SQLite by default | Local testing | Optional Gemini and SMTP |
| Private demo | Temporary SQLite | Fictional role previews, demo registration | Gemini and email disabled |
| Production | External PostgreSQL | Verified addresses, approved recruiters, required recruiter MFA | Resend over HTTPS, optional Gemini and MiniLM |

Deployment creates a new **private** Docker Space. A private Space requires Hugging Face access in addition to the app login. Public access, paid hardware and persistent resources require separate operator decisions. There is no automatic promotion of demo accounts or records.

## Create a private Space

Use a clean Git checkout with Python 3.12. In a virtual environment, install the app and deployment dependencies and authenticate using an account permitted to create a Space.

```sh
pip install -r requirements.txt huggingface_hub
hf auth login
hf auth whoami
python deploy_space.py ai-recruit-pro-demo
```

For production, first provision a dedicated empty PostgreSQL database or a verified staging copy. Enable encryption, provider backups and point-in-time recovery. [Space networking](https://huggingface.co/docs/hub/spaces-overview#networking) restricts outbound traffic. A PostgreSQL listener serving the PostgreSQL protocol with a publicly trusted certificate on port 443 or 8080 is required by the release script. Simply substituting 443 for 5432 does not provide this service. Configure DATABASE_URL with sslmode=verify-full and percent-encode credentials. Use a dedicated database role that can migrate this app's schema.

Verify the sending domain with Resend. Use a restricted sending key and a sender address on that domain. Specify the recruiter allowlist as comma-separated email addresses. Removing a recruiter blocks their next authenticated request. Use an appropriate Gemini model and account only after reviewing candidate data processing terms. Without a key the app runs local search and manual entry. MiniLM is optional and requires setting the Dockerfile build argument SEMANTIC_SEARCH to 1 before building. A runtime variable alone cannot install it.

Run the credential helper from the project root. It prompts without echoing input and writes a local 0600 file outside this checkout. Use the path it prints. Alternatively export the variables from a secret manager and omit --settings. The backup filename must be new, outside the repository and on secure storage.

```sh
python configure_release.py
python deploy_space.py ai-recruit-pro --production \
  --settings /private/path/release-secrets.json \
  --key-backup /private/path/release-keys.json
```

The deployer sends only release files and explicitly selected settings. It generates a Flask signing key, Fernet data key and monitoring token. Move the backup to the organization's secret manager, restrict access, and remove unneeded local copies. Protect the data key separately from the database backup. Losing it makes existing MFA seeds and queued work unreadable. Do not rotate it without re-encrypting those rows. Rotating SECRET_KEY invalidates sessions and outstanding account links.

For self-hosting, provide FLASK_ENV=production, PUBLIC_ORIGIN (HTTPS, no trailing slash), DATABASE_URL, SECRET_KEY, DATA_KEY, MONITOR_TOKEN, MAIL_DEFAULT_SENDER, RESEND_API_KEY and RECRUITER_EMAILS. Space host variables supply the origin on Hugging Face. Keep one trusted TLS termination hop and verify host and forwarded scheme handling.

The image supports separate process roles through `PROCESS_ROLE`.

| Role | Container behavior | Deployment use |
| --- | --- | --- |
| `release` | Applies database migrations and draft cleanup, then exits | Run once for each release before starting app processes |
| `web` | Runs Gunicorn only | Scale HTTP capacity independently |
| `worker` | Runs the PostgreSQL queue worker only | Scale email and indexing processing independently |
| `all` | Applies migrations, then runs web and worker together | Hugging Face Spaces and compact single-container installs |

`all` is the default and keeps the current Space behavior. For a multi-process deployment, run one `release` task, then start one or more `web` and `worker` processes with the same production configuration and database. The dedicated worker role is limited to production configuration.

## Acceptance and operations

1. Wait for the build to reach Running. Open the direct HTTPS application URL with an authorized browser. Test /healthz and /readyz. Readiness requires the schema and a worker heartbeat in the last five minutes. A sleeping Space cannot process mail or maintenance jobs. Select always-on infrastructure for time-sensitive workflows.
2. Configure a monitor with private Space access. Check /readyz and GET /ops/metrics with the application's Authorization Bearer MONITOR_TOKEN header on a trusted path. If the Space proxy consumes Authorization, use the internal endpoint from an authorized container session. Alert on unavailable readiness, failed tasks, stale heartbeat or rising oldest_seconds. No external pager is provisioned by the project.
3. Use test accounts and synthetic résumés. Verify actual delivery, email verification, reset and session invalidation, recruiter enrollment with an authenticator, backup code sign-in, allowed hosts and CSRF. Verify candidate submission with and without consent, owner isolation, search, stage changes, status notifications and withdrawal. Confirm the application and PDF survive a restart. Verify the configured Gemini model separately before claiming generated replies.
4. The worker purges expired 30-minute drafts every 15 minutes while running, rate windows after expiration, failed jobs after seven days and audit entries after 180 days. Confirm retention with the data owner. Preview rejected records with `python -m flask --app run retire-rejections --days 180` using the approved age. Adding --apply permanently removes up to 100 eligible applications per run, including the PDF. This does not purge backups, external providers, legacy files or previously delivered notifications.
5. Review failures using `python -m flask --app run failed-work`. After fixing the provider, use `python -m flask --app run retry-work TASK_ID` on a selected failed task. Do not resend old emails. Monitor provider bounces separately.
6. Exercise database restore to a separate instance using pg_dump and pg_restore or the provider's snapshot tooling. Check the Alembic revision, worker, record counts, sample access controls and MFA using the correct secure key backup. Define recovery objectives and schedule repeats with the infrastructure owner.

## Upgrade and rollback

Stop writes before migrating. Back up SQL and legacy files. A new DATABASE_URL does not transfer local records. Legacy app/static/uploads files must be removed from web hosting and verified against the application owner before importing to private storage. Existing Chroma files are no longer used. Reindex approved records from the assistant when enabling semantic search. Legacy applications retain their recorded scores and do not grant permission for Gemini use.

Run migrations first on a staging clone and check `python -m flask --app run db check`. If a release fails, stop traffic, reconcile writes, and restore the matching application, database and key backup. Schema downgrades drop operational data and may discard PDFs. Do not downgrade a live database.

## Documents and search

For optional archival set RESUME_BUCKET and supply AWS SDK credentials and region on the web and worker roles. Use a dedicated private bucket, restrict reads, writes and deletes to resumes/ and configure removal of noncurrent versions. Back up DATA_KEY separately. Keep the bucket configuration stable across releases. Existing database PDFs remain readable. Monitor failed archive and erase tasks and retry after fixing access.

To enable PostgreSQL vector retrieval with the 384 dimensional MiniLM model, enable the vector extension, reindex from the assistant and run the following on the production database through its administrator.

```sql
CREATE EXTENSION IF NOT EXISTS vector;
CREATE INDEX CONCURRENTLY IF NOT EXISTS resume_hnsw ON applications
USING hnsw ((embedding::text::vector(384)) vector_cosine_ops)
WHERE embedding IS NOT NULL AND embedding::text <> 'null';
```

## Operations rehearsal

Run `bash tests/rehearse.sh` from the project root with Docker. The script creates a temporary PostgreSQL database, starts the production image with disposable keys, probes 100 HTTP requests with six clients, exercises the PDF filter and restores a dump to a second database. This measures public pages and health checks only.

The authenticated metrics endpoint includes outstanding work by type, the last 1,000 dynamic request samples per web process summarized as request count, server errors and p95 latency in milliseconds. Base availability alerts on readiness and aggregate metrics across replicas externally.

## Workspace subscriptions

Set STRIPE_SECRET_KEY and STRIPE_PRICE_ID for a recurring price and enable the hosted customer portal. Start with Stripe test credentials. Only production mode activates billing. FREE_JOB_LIMIT defaults to three enabled listings including expired listings until manually disabled. The Team screen links founders to checkout or customer management. Entitlements are read directly when visiting Team or opening jobs beyond the limit. Cancellation preserves existing jobs. No pricing or payment account is provisioned by the app.

## Reporting integrations

The operator can configure WORKSPACE_INTEGRATIONS as a JSON object keyed by founder ID. Each entry can contain a distinct random token for reports, an HTTPS url for event delivery and a separate random secret for signing. Use at least 32 characters per credential. Configure trusted destinations only. GET /api/v1/workspaces/{id}/pipeline requires the corresponding Bearer token and returns counts by job and stage. To revoke access remove the entry and restart web and worker roles.

For application.submitted and stage.changed deliveries verify X-Recruit-Signature as the hex HMAC-SHA256 of X-Recruit-Time, a period and the raw body using the workspace secret. Reject stale timestamps and deduplicate by event id. Events carry identifiers, revision and stage. Failed deliveries use the existing retry queue.

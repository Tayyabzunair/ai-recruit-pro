# Deployment guide

## Private Hugging Face demo

Use a clean checkout of this branch and a Python 3.12 virtual environment. The script creates a new private Docker Space under the logged-in user. It generates a signing secret and uploads only the deployment files. It refuses to overwrite an existing Space. Never put an access token in the repository.

```bash
pip install huggingface_hub
hf auth login
python deploy_space.py ai-recruit-pro-demo
```

Use a write-capable account. Check the printed Space URL and build logs. Open the app directly in its own tab so the browser can set session cookies. Confirm the demo banner and test with synthetic PDFs only. The home page offers recruiter and candidate demos with sample records. Sign out to switch roles. The demo stores records in temporary SQLite and disables outgoing mail and Gemini. The default image uses keyword search. To include MiniLM set the Dockerfile SEMANTIC_SEARCH build argument default to 1 before building and allow for model downloads.

## Production configuration

Use a separate empty or backed-up PostgreSQL instance. Set DATABASE_URL with TLS according to the provider's instructions. Confirm connectivity from the host first. [Spaces networking](https://huggingface.co/docs/hub/spaces-overview#networking) restricts outbound ports to 80, 443 and 8080. Standard PostgreSQL port 5432 and SMTP port 587 are blocked. A real PostgreSQL-compatible listener is required on an allowed port. Changing the port number in a URL alone does not create one.

For a new private production Space run the following with DATABASE_URL already exported. The script also forwards GENAI_API_KEY if set. Store other settings in Space secrets or variables. Use a model supported by your account. Keep SMTP disabled unless a reachable relay has been tested.

```bash
python deploy_space.py ai-recruit-pro --production
```

For another Docker environment provide FLASK_ENV=production, DATABASE_URL and a random SECRET_KEY (at least 32 characters). Terminate TLS at a trusted proxy. Bind only the proxy to the public network. Port 7860 serves Gunicorn. Startup runs Alembic and purges expired drafts. Use a single instance for automatic migrations. Schedule `python -m flask --app run purge-drafts` hourly. Drafts expire after 30 minutes and are also purged on successful uploads.

## Upgrade and rollback

1. Stop writes. Back up SQL, legacy PDFs and the old Chroma directory. Verify a restore separately. Changing DATABASE_URL does not transfer SQLite data into PostgreSQL.
2. For a legacy installation, move PDFs out of app/static/uploads to instance/legacy_uploads on private persistent storage. Verify filenames against application ownership before restoring access. Legacy uploads are excluded from deployment. Import them into the new PDF column before moving to ephemeral hosting.
3. Apply the migration on a staging copy. Run `python -m flask --app run db check`. Reindex from each recruiter account if using semantic search. Retire legacy vector files according to the retention policy.
4. Check /healthz and /readyz for HTTP 200. Test login, a job post, candidate submission, another recruiter's denied access, a status change, and a restart. Verify that the production records and PDF survive.
5. If migration fails, stop deployment. Restore the previous application and the matching snapshot. The downgrade drops new PDF and embedding columns. Preserve intervening writes before restoring.

Review [the remaining operational and privacy work](ARCHITECTURE.md#outstanding-work-before-real-hiring) before accepting real candidate information.

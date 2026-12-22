# Architecture and release notes

The baseline at fdabbba is a Flask monolith. The browser receives Jinja HTML, styled with compiled Tailwind, local fonts and icons. The assistant uses locally served JavaScript and text-only message rendering. The chat page also sends JSON. There is no independent frontend server or mobile API.

```mermaid
flowchart LR
  Browser --> Flask[Gunicorn and Flask]
  Flask --> Auth[Account and role checks]
  Auth --> Owner[Recruiter routes]
  Auth --> Candidate[Candidate routes]
  Auth --> Chat[Recruiter assistant]
  Candidate --> Parser[PyMuPDF and optional extraction]
  Parser --> Gemini[Gemini API]
  Parser --> Draft[Private draft]
  Draft --> Submit[Confirmation and skill score]
  Submit --> SQL[(PostgreSQL)]
  Owner --> SQL
  Chat --> Retrieval[Owner scoped SQL and optional MiniLM]
  Retrieval --> SQL
  Retrieval --> Gemini
  Owner --> Mail[PostgreSQL queue and Resend]
  Submit --> Mail
```

## Where to make changes

| Area | Source | Behavior |
| --- | --- | --- |
| Startup | run.py, app/config.py, app/__init__.py, app/extensions.py | App factory, session policy, SQLAlchemy, migrations, CSRF, mail, health probes |
| Navigation and identity | app/blueprints/main and auth, app/utils/decorators.py | Role redirects, registration, bcrypt, login and POST logout |
| Hiring | app/blueprints/owner and app/services/application_workflow.py | Owner-scoped HTTP adapters; the application workflow service handles stage transitions, history, audit events and notifications |
| Applications | app/blueprints/candidate | Filters, deadlines, private upload, confirmation, progress and withdrawal |
| Data | app/models, migrations/versions | A user can own jobs or submit applications. Each application belongs to one job and candidate. The pair is unique. |
| Assistant | app/blueprints/chatbot, app/services/rag_service.py | Routes aggregate questions and job lists to SQL. Candidate queries retrieve up to five records for the current recruiter. |
| Presentation | app/templates | Main, auth, candidate, owner, chatbot, shared components, errors and notification email bodies |
| Integration | app/services | Parsing, model requests, matching, retrieval, embeddings and encrypted queue and production HTTPS mail delivery |

## Architecture roadmap

The first foundation step separates the hiring workflow operation from its HTTP adapter. Request validation and current ownership checks stay in the route. The service applies a validated change, records stage history and audit activity, sends a stage notification, and commits the unit of work. Optimistic revision conflicts are translated back to the existing refresh response.

The application table has composite indexes for the job and stage combinations used by pipeline lists and follow-up filters. These are additive and are applied by `4d61cb9935a7_application_query_indexes`.

The production container can now run the release migration, HTTP server and PostgreSQL task worker as distinct `PROCESS_ROLE` values. The default `all` mode preserves the compact Hugging Face deployment. A multi-process host can run one release job before independently scaling web and worker processes.

Production uploads enter the encrypted task queue by reference. The private SQL draft holds the upload for up to 30 minutes. The worker filters it before confirmation and runs optional extraction only with consent. An optional S3 archive stores encrypted PDFs after submission. Database reads remain available until the worker reads back and verifies the encrypted object. Deletion tasks survive the failed task purge.

Each founder owns one workspace keyed by their original account ID. This preserves existing jobs. Accepted memberships let verified recruiters switch portfolios. Every owner and assistant request resolves membership again. The route map in `app/services/access.py` denies unmapped workspace endpoints and supplies the permissions table on Team. Only the founder is Admin. Membership changes take effect on the next request.

| Role | Workspace access |
| --- | --- |
| Viewer | Profiles including contact details, pipeline, insights and aggregate CSV reports |
| Recruiter | Viewer access plus private feedback, résumés, assistant, interviews, candidate updates, offer drafting and job management |
| Hiring Manager | Viewer access plus private feedback, résumés, assistant, interviews, candidate updates, offer drafting, approval and withdrawal |
| Admin | All permissions including membership, billing, reindexing and job deletion |

The reporting API uses independent workspace credentials. Revoking a seat does not rotate those credentials.

PostgreSQL retrieves a bounded set of keyword and optional vector hits within the workspace. Local ranking combines normalized cosine similarity with token overlap. The score measures retrieval relevance only.

## What changed

The original upload path was web accessible and the confirmation form supplied the filename, text and summary. New PDFs enter a database draft keyed to a random token, job and account. Confirmation rechecks job availability, validates fields and consumes the draft in the application transaction. Downloads require job ownership. Pending withdrawal deletes the application including its PDF and vector.

The original persistent Chroma directory would be lost on a Space rebuild. SQL now holds optional normalized vectors alongside each record. Search scans one owner's applications in batches and computes cosine similarity, with keyword overlap for unembedded records. This favors simple small deployments. Search time grows linearly and keyword and cosine scores have different scales. Benchmark with representative data before expanding. Move to indexed vector search when volume warrants it.

New skill scores are the proportion of required normalized skills supplied by the applicant. Duplicate aliases count once. Additional skills and claimed years of experience do not inflate the score. The requirements are saved at submission. Existing legacy scores retain their original values. A submitted skill is a claim for human review. The score neither validates experience nor makes a hiring decision.

## Production controls

Account links expire after 30 minutes and use a per-user version for revocation. Verification requires the original password. A completed password reset revokes earlier sessions and leaves the second factor in place. Recruiters must be approved by email, verified and enrolled with an authenticator. Candidates can opt in from Security. Authenticator enrollment takes five minutes or less before expiry. Each recovery code works once. A user who loses both authenticator and codes needs a separately approved identity recovery procedure.

Production PDF processing runs in a fresh subprocess with a restricted environment and limits on memory, CPU, elapsed time, page count and rendered dimensions. The filter rejects selected active content and attachments, then reconstructs a flattened document. This removes clickable links and selectable text from the downloaded copy. This is content filtering, not antivirus certification or a separate security sandbox. Deploy an independently isolated scanner for higher-risk environments.

The candidate may skip Gemini. With permission, the parser sends up to 5,000 characters to the provider. Candidate search generation requires consent on all retrieved rows. Local results and previous assistant replies are not sent as chat history. Review any query before entering sensitive details. Treat model outputs as untrusted and verify against the résumé.

Application writes enqueue encrypted notification payloads in the same database transaction. Optional embeddings are also queued. Workers use row locks with SKIP LOCKED, retry with backoff and stop after five unsuccessful attempts. Resend receives an idempotency key. Interactive extraction and assistant queries still run within a bounded HTTP request. Development SMTP can use a background thread.

Request logs contain a request ID, route name, duration and status. Account and hiring actions create audit events. The Security page lists the signed-in user's recent events. The SQL rate limits use fixed ten-minute windows. Provider proxies can share IPs, so test throttling under representative traffic.

See [deployment and recovery](DEPLOY.md) for release gates, retention, scheduling, monitoring, backups and rollback. Live provider verification, sustained performance and accessibility testing, privacy review and incident response remain operational responsibilities.

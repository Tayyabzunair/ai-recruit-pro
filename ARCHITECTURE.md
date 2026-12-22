# Architecture and release notes

The baseline at fdabbba is a Flask monolith. The browser receives Jinja HTML, styled at runtime with Tailwind and enhanced with Alpine, charts and other CDN scripts. The chat page also sends JSON. There is no independent frontend server, task queue or mobile API.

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
  Owner --> Mail[Optional SMTP]
  Submit --> Mail
```

## Where to make changes

| Area | Source | Behavior |
| --- | --- | --- |
| Startup | run.py, app/config.py, app/__init__.py, app/extensions.py | App factory, session policy, SQLAlchemy, migrations, CSRF, mail, health probes |
| Navigation and identity | app/blueprints/main and auth, app/utils/decorators.py | Role redirects, registration, bcrypt, login and POST logout |
| Hiring | app/blueprints/owner | Owner-scoped jobs, pipeline statistics, candidate detail, status, notes and authorized PDF downloads |
| Applications | app/blueprints/candidate | Filters, deadlines, private upload, confirmation, progress and withdrawal |
| Data | app/models, migrations/versions | A user can own jobs or submit applications. Each application belongs to one job and candidate. The pair is unique. |
| Assistant | app/blueprints/chatbot, app/services/rag_service.py | Routes aggregate questions and job lists to SQL. Candidate queries retrieve up to five records for the current recruiter. |
| Presentation | app/templates | Main, auth, candidate, owner, chatbot, shared components, errors and notification email bodies |
| Integration | app/services | Parsing, model requests, matching, retrieval, embeddings and background mail threads |

## What changed

The original upload path was web accessible and the confirmation form supplied the filename, text and summary. New PDFs enter a database draft keyed to a random token, job and account. Confirmation rechecks job availability, validates fields and consumes the draft in the application transaction. Downloads require job ownership. Pending withdrawal deletes the application including its PDF and vector.

The original persistent Chroma directory would be lost on a Space rebuild. SQL now holds optional normalized vectors alongside each record. Search scans one owner's applications in batches and computes cosine similarity, with keyword overlap for unembedded records. This favors simple small deployments. Search time grows linearly and keyword and cosine scores have different scales. Benchmark with representative data before expanding. Move to indexed pgvector search and a durable worker queue when volume warrants it.

The skill score remains a heuristic. Normalized exact matches and half-credit substring matches contribute 70 points. The route supplies no numeric experience requirement, so every scored profile receives 20 baseline points. Additional skills add up to 10 points even when unrelated. Jobs without parsed skills score zero. Review the résumé and job criteria manually. Never use this number alone for decisions.

Chat history stays in browser memory and the client submits up to four prior messages. Answers render as plain text. Without Gemini the assistant returns scoped records and counts directly. With Gemini enabled the parser sends up to 5,000 characters and the assistant can send names, email addresses, skills, excerpts, status and chat context. Review data processing terms and candidate disclosures before enabling it. Résumé text and model answers remain untrusted.

## Outstanding work before real hiring

- Restrict recruiter enrollment, verify addresses, add password recovery and MFA. Apply rate limits and quotas for sign-in, uploads, inference and reindexing.
- Isolate PDF processing, scan files, limit decompression and memory, and move external calls into monitored jobs with retry policies. Email is currently best effort.
- Establish retention, audit events, encrypted backups, restore tests and deletion procedures. Purge expired drafts regularly, including when the app is idle.
- Bundle and pin browser assets, tighten content policy, review model quality, test accessibility and load, and validate the integration against the actual host.

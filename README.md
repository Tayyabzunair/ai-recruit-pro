---
title: AI Recruit Pro
emoji: 💼
colorFrom: indigo
colorTo: blue
sdk: docker
app_port: 7860
license: mit
---

# AI Recruit Pro

Recruiters post jobs, review applications, add private notes and track hiring stages. Candidates search open positions, upload a text PDF, correct the extracted fields, submit and track or withdraw pending applications.

See [architecture and release notes](ARCHITECTURE.md) and [deployment guide](DEPLOY.md). This build is intended for private staging with synthetic data until the production checklist has been completed.

## Hiring pipeline

Open **Pipeline** in the recruiter workspace. Select a card with a click or Enter, or drag it to a stage and confirm. Saved stage changes are visible to candidates and can trigger status email when configured. Follow-up dates and next actions stay private. Use **Due today** and **Overdue** to review them in UTC. Closing an application clears its follow-up.

Filter by job, name or skill and export counts by job and stage. The report omits candidate details and notes. Profiles show recorded stage changes. Older applications without a known stage date show time since applying and are excluded from the seven-day stage filter until their next move. If another tab saves first, refresh before retrying.

## Local development

Use Python 3.12. Run the following from the repository root.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m flask --app run db upgrade
python -m unittest discover -s tests
python run.py
```

Open http://127.0.0.1:5000. Register a recruiter and post a job. Sign out, register a candidate and apply using a synthetic PDF. Return as the recruiter to review the candidate and change the status.

Copy .env.example to .env for optional settings. With no API key the assistant answers statistics, job listings and keyword searches from SQL. Candidates can skip Gemini and fill in their details manually. Set GENAI_API_KEY and GEMINI_MODEL for extraction and generated replies. Install requirements-semantic.txt and set SEMANTIC_SEARCH=1 for local MiniLM retrieval. Reindex existing applications from the assistant after enabling it.

## Maintainer

[Muhammad Tayyab Zunair](https://github.com/Tayyabzunair) · [MIT license](LICENSE)

## Interface development

Compiled CSS, Inter, Lucide icons and JavaScript are served from app/assets. To rebuild after template or style changes use Node 22 or later, run `npm ci --ignore-scripts` and then `npm run build`. Commit regenerated assets alongside the source changes. No Node runtime is needed on the server.

In demo mode the home page opens sample recruiter and candidate workspaces with fictional records. Sign out and return to the home page to switch roles in the same browser. Data is temporary. Do not use personal information.

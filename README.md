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

Copy .env.example to .env for optional settings. With no API key the assistant answers statistics, job listings and keyword searches from SQL. The candidate fills in the form manually. Set GENAI_API_KEY and GEMINI_MODEL for extraction and generated replies. Install requirements-semantic.txt and set SEMANTIC_SEARCH=1 for local MiniLM retrieval. Reindex existing applications from the assistant after enabling it.

## Maintainer

[Muhammad Tayyab Zunair](https://github.com/Tayyabzunair) · [MIT license](LICENSE)

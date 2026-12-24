---
title: AutoJustice Nexus
emoji: ⚖️
colorFrom: blue
colorTo: gray
sdk: docker
pinned: false
---

# AutoJustice Nexus

Cybercrime complaint intake and case management for a police cyber cell.

- **Citizens** sign in with an emailed code, file a complaint with evidence, confirm their identity once, then follow the case, add evidence and exchange messages with the officer.
- **Only verified complaints are registered.** An officer compares a driving licence, voter ID, passport or PAN card with the details typed; the image is then deleted. High priority complaints reach officers at once, marked as unconfirmed. Aadhaar is never collected.
- **Officers** get each complaint sorted by category and priority with reasons, extracted leads (phone numbers, UPI IDs, links, amounts), text read from screenshots, evidence integrity checks, and a PDF report. They also get response deadlines, other cases naming the same suspect, and a list of repeated suspects.
- **Administrators** set the station's details, helpline numbers, deadlines, thresholds and legal provisions in Settings; none of these is fixed in the code.
- **Security:** two-step sign-in, lockout after repeated failures, encrypted evidence, and an audit log in which later changes can be detected.

Analysis runs on your own server and needs no external service. Google Gemini can be switched on as an optional second opinion.

This is not an official government service, and its output is advisory. An officer makes every decision.

## Run it

Needs Python 3.11 to 3.13 and [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki).

```bash
python -m venv venv
venv\Scripts\activate          # Windows; use: source venv/bin/activate on Linux or macOS
pip install -r requirements.txt
copy .env.example backend\.env # then edit it
python run.py
```

Open http://localhost:8000 for the complaint form and http://localhost:8000/login for officers. If `DEFAULT_ADMIN_PASSWORD` is blank, the first administrator's password is printed once in the log.

To try it without a mail service, set `DEBUG=true`; verification codes then appear in the log. For sample cases in a local SQLite database, run `python demo_seed.py`.

## Settings that matter in production

| Setting | Why |
|---|---|
| `SECRET_KEY` | Signs officer sessions. Without it, officers are signed out at every restart. |
| `DATA_KEY` | Encrypts evidence and identity documents and seals the audit log. Keep a copy: files cannot be opened without it. |
| `DEFAULT_ADMIN_PASSWORD` | First administrator, used only when the database is empty. It must be changed at the first sign-in. |
| `DATABASE_URL` | Use PostgreSQL. |
| `BREVO_API_KEY` | Required: complaints cannot be filed unless email codes can be sent. Steps in [SETUP.md](SETUP.md). |
| `TRUST_PROXY` | `true` behind a proxy (already set in the Docker image), otherwise `false`. |
| `EVIDENCE_STORE` | `auto` keeps evidence in PostgreSQL. With `disk`, `UPLOAD_DIR` must be on permanent storage. |
| `REQUIRE_PHONE` | `auto` requires a confirmed mobile number whenever an SMS provider is set. |
| `DEBUG` | Must be `false`. |
| `GEMINI_ENABLED` | `true` sends uncertain complaints and evidence images to Google. Get approval first. |

Run a single worker: verification codes and rate limits are held in memory.

## Tests

```bash
pip install pytest
pytest                          # full suite, under a minute
python tests/evaluate.py        # accuracy on the labelled complaints
```

How the analysis works, and how accurate it is: [docs/ANALYSIS.md](docs/ANALYSIS.md). Deployment: [SETUP.md](SETUP.md).

## Layout

```
backend/routers/    HTTP endpoints
backend/services/   pipeline.py runs the steps; text_analysis.py, ocr_service.py and image_forensics_service.py do the analysis
backend/data/       training examples for the category model
backend/templates/  pages        backend/static/  styles and scripts
tests/              tests and labelled complaints
```

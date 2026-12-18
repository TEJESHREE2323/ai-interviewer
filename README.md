# Thought Frameworks Interviewer

Resume-aware mock interviews. A candidate enters a name and a target role, uploads a PDF
resume, answers interview questions, and receives a rubric-based practice report.

The interview engine uses the Groq API. The UI is Streamlit. The API is FastAPI with a
SQLite database.

## What works

- Candidate name and target role validation.
- PDF resume upload with file-type, size, encryption and text checks.
- Resume text extraction with `pypdf` and LLM structuring into a candidate profile.
  If the LLM is unavailable, a local section splitter gives a conservative fallback profile.
- An interview plan of `MAX_INTERVIEW_QUESTIONS` questions (default 8), mixed across
  resume, role knowledge, scenarios and behavioural topics.
- Text interview: one question at a time, saved answers, optional follow-up on short answers,
  skip, early finish, and progress.
- A five-category rubric with configurable weights. The overall score is recalculated on the
  server from the category scores.
- A validated report with strengths, improvements, question feedback, topics and a disclaimer.
- Session delete for privacy.
- Video mode behind a Beyond Presence adapter. It stays disabled until the provider
  credentials and API endpoint are confirmed.

## Setup

Python 3.11 or newer.

```bash
python -m venv .venv
source .venv/Scripts/activate     # Windows Git Bash
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` and set `GROQ_API_KEY` and `GROQ_MODEL`. Check the current model list in the
Groq console, because model IDs and free-tier limits change.

Never commit `.env`. API keys are read only on the server.

## Run

Start the API:

```bash
uvicorn app.main:app --reload --port 8000
```

Start the UI in a second terminal:

```bash
streamlit run frontend/streamlit_app.py
```

Open http://127.0.0.1:8501. API docs are at http://127.0.0.1:8000/docs.

## Tests

```bash
pytest
```

The tests use a fake Groq service, so they do not need an API key or network access.

## API

All routes start with `/api/v1`.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| POST | `/interviews` | Create a session with name and role |
| GET | `/interviews/{id}` | Session status and details |
| POST | `/interviews/{id}/resume` | Upload a PDF resume (multipart) |
| POST | `/interviews/{id}/plan` | Generate interview questions |
| POST | `/interviews/{id}/start` | Start text or video mode |
| POST | `/interviews/{id}/answers` | Submit or skip an answer |
| POST | `/interviews/{id}/next` | Get the next unanswered question |
| POST | `/interviews/{id}/complete` | Complete the interview |
| POST | `/interviews/{id}/evaluate` | Evaluate and save the report |
| GET | `/interviews/{id}/report` | Read the report |
| POST | `/interviews/{id}/video-session` | Create a video interview room |
| POST | `/interviews/{id}/video-transcript` | Read the call transcript and save the spoken answers |
| DELETE | `/interviews/{id}` | Delete the session and its data |

Errors use this shape:

```json
{"error": {"code": "INVALID_RESUME", "message": "The uploaded PDF could not be read."}}
```

## Configuration

See `.env.example`. Important values:

- `MAX_RESUME_SIZE_MB` (default 3) and `MAX_RESUME_CHARS` (default 20000).
- `MAX_INTERVIEW_QUESTIONS` (default 8).
- `MAX_FOLLOW_UPS` (default 1) and `MIN_ANSWER_WORDS` (default 12).
- `LLM_TIMEOUT_SECONDS` and `LLM_MAX_RETRIES`.
- `SCORING_WEIGHTS` as JSON. Weights are normalised, so they need not sum exactly to 1.
- `ENABLE_VIDEO_INTERVIEW` (default false).
- `BEYOND_PRESENCE_API_KEY`, `BEYOND_PRESENCE_AGENT_ID` and `BEYOND_PRESENCE_API_URL` for video mode. The agent id comes from `POST /v1/agents`; users join the agent's room at `https://bey.chat/<agent-id>`.
- `BREVO_API_KEY`, `EMAIL_FROM` and `EMAIL_FROM_NAME` for report emails. Verify `EMAIL_FROM` as a sender in Brevo first. The report page has two options: "Send report to HR" sends to the saved `HR_REPORT_EMAIL` in one click, and "Send to this email" sends to any email typed by hand. The candidate can also type an optional HR email on the mode page (sent when the interview ends). Separate many emails with commas. `HR_REPORT_EMAIL` is required only for the one-click HR button.

## Project layout

```
app/
  main.py                 FastAPI app, error handlers, health check
  config.py               Environment settings
  api/deps.py             Service wiring
  api/routes/             interviews.py, resumes.py, reports.py
  services/               resume, groq, interview, evaluation, video
  schemas/                Pydantic request and response models
  models/                 SQLAlchemy tables
  prompts/                Prompt templates
  database/               Engine and repository
frontend/streamlit_app.py Screens and chat UI
tests/                    pytest suites
uploads/                  Temporary upload folder (not public)
```

## Privacy and limits

- Resume files are read in memory. Extracted text is held in the database for the session
  and is not served back to the browser.
- The resume text and answers go to Groq for processing. Video mode sends call data
  to Beyond Presence and any speech provider.
- Scores are practice feedback only. They are not a hiring decision.
- There is no OCR for scanned PDFs. Upload a text-based PDF.
- There are no user accounts. Anyone with a session ID can read it. Add authentication
  before a public multi-user deployment.
- Add rate limiting and HTTPS before public deployment.
- Video mode is not verified end to end. The adapter needs the current Beyond Presence API
  path and an STT/TTS transport choice. Text mode needs no video credentials.

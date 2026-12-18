"""API tests for the interview flow and error handling."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.deps import groq_dep
from app.database.connection import get_db
from app.main import app
from tests.conftest import FakeGroq, build_pdf

RESUME_TEXT = (
    "Alex Doe Python Developer Skills Python SQL Projects Task manager app "
    "Education BSc Computer Science Experience Software internship"
)
LONG_ANSWER = (
    "I built the task manager in Python with SQLite. I wrote the data layer, added tests "
    "and explained the main design trade-offs during the project review."
)


@pytest.fixture()
def client():
    def override_get_db():
        from app.database.connection import SessionLocal

        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[groq_dep] = lambda: FakeGroq()
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def create_session(client, name="Alex Doe", role="Python Developer"):
    response = client.post(
        "/api/v1/interviews",
        json={"candidate_name": name, "target_role": role},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_create_interview_trims_name(client):
    data = create_session(client, name="  Alex   Doe  ")
    assert data["candidate_name"] == "Alex Doe"
    assert data["status"] == "created"
    assert data["session_id"].startswith("int_")


@pytest.mark.parametrize("payload", [{"candidate_name": "   ", "target_role": "Developer"}, {"candidate_name": "Alex"}])
def test_invalid_create_request_uses_error_format(client, payload):
    response = client.post("/api/v1/interviews", json=payload)
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "INVALID_REQUEST"
    assert body["error"]["message"]


def test_full_interview_flow(client):
    session = create_session(client, role="Python Developer")
    sid = session["session_id"]

    upload = client.post(
        f"/api/v1/interviews/{sid}/resume",
        files={"file": ("resume.pdf", build_pdf(RESUME_TEXT), "application/pdf")},
    )
    assert upload.status_code == 200, upload.text
    assert upload.json()["status"] == "resume_processed"
    assert upload.json()["profile"]["skills"]

    plan = client.post(f"/api/v1/interviews/{sid}/plan")
    assert plan.status_code == 200, plan.text
    questions = plan.json()["questions"]
    assert len(questions) == 8

    start = client.post(f"/api/v1/interviews/{sid}/start", json={"mode": "text"})
    assert start.status_code == 200
    assert start.json()["current_question"]["id"] == "Q1"

    answer = client.post(
        f"/api/v1/interviews/{sid}/answers",
        json={"question_id": "Q1", "answer_text": LONG_ANSWER},
    )
    assert answer.status_code == 200
    assert answer.json()["saved"] is True
    assert answer.json()["next_question"]["id"] == "Q2"

    state = client.get(f"/api/v1/interviews/{sid}").json()
    assert state["answered_questions"] == 1
    assert state["status"] == "in_progress"

    complete = client.post(f"/api/v1/interviews/{sid}/complete")
    assert complete.status_code == 200
    assert complete.json()["status"] == "completed"
    assert complete.json()["partial"] is True

    evaluation = client.post(f"/api/v1/interviews/{sid}/evaluate")
    assert evaluation.status_code == 200, evaluation.text
    report = evaluation.json()
    assert 0 <= report["overall_score"] <= 100
    assert report["candidate_name"] == "Alex Doe"
    assert report["strengths"]
    assert report["improvements"]
    assert "practice feedback" in report["disclaimer"].lower()

    fetched = client.get(f"/api/v1/interviews/{sid}/report")
    assert fetched.status_code == 200
    assert fetched.json()["overall_score"] == report["overall_score"]


def test_completed_session_rejects_answers(client):
    sid = create_session(client)["session_id"]
    client.post(
        f"/api/v1/interviews/{sid}/resume",
        files={"file": ("resume.pdf", build_pdf(RESUME_TEXT), "application/pdf")},
    )
    client.post(f"/api/v1/interviews/{sid}/plan")
    client.post(f"/api/v1/interviews/{sid}/start", json={"mode": "text"})
    client.post(f"/api/v1/interviews/{sid}/complete")

    response = client.post(
        f"/api/v1/interviews/{sid}/answers",
        json={"question_id": "Q1", "answer_text": LONG_ANSWER},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "INVALID_SESSION_STATE"


def test_blank_answer_is_rejected(client):
    sid = create_session(client)["session_id"]
    response = client.post(
        f"/api/v1/interviews/{sid}/answers",
        json={"question_id": "Q1", "answer_text": "   "},
    )
    assert response.status_code == 422


def test_upload_rejects_wrong_file_type(client):
    sid = create_session(client)["session_id"]
    response = client.post(
        f"/api/v1/interviews/{sid}/resume",
        files={"file": ("resume.txt", b"plain text resume", "text/plain")},
    )
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"


def test_video_session_is_unavailable_without_configuration(client):
    sid = create_session(client)["session_id"]
    state = client.get(f"/api/v1/interviews/{sid}").json()
    assert state["video_available"] is False

    response = client.post(f"/api/v1/interviews/{sid}/video-session")
    assert response.status_code == 200
    assert response.json()["available"] is False

    start = client.post(f"/api/v1/interviews/{sid}/start", json={"mode": "video"})
    assert start.status_code == 409


def test_missing_session_returns_404(client):
    response = client.get("/api/v1/interviews/int_missing")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "SESSION_NOT_FOUND"


def test_delete_session(client):
    sid = create_session(client)["session_id"]
    deleted = client.delete(f"/api/v1/interviews/{sid}")
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/interviews/{sid}").status_code == 404


def test_health_does_not_leak_secrets(client):
    response = client.get("/health")
    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "ok"
    assert "test-key" not in response.text
    assert "groq_api_key" not in body


def test_email_report_sends_date_time_and_feedback(client, monkeypatch):
    sid = create_session(client, name="Alex Doe", role="Python Developer")["session_id"]
    client.post(
        f"/api/v1/interviews/{sid}/resume",
        files={"file": ("resume.pdf", build_pdf(RESUME_TEXT), "application/pdf")},
    )
    client.post(f"/api/v1/interviews/{sid}/plan")
    client.post(f"/api/v1/interviews/{sid}/start", json={"mode": "text"})
    client.post(
        f"/api/v1/interviews/{sid}/answers",
        json={"question_id": "Q1", "answer_text": LONG_ANSWER},
    )
    client.post(f"/api/v1/interviews/{sid}/complete")
    report = client.post(f"/api/v1/interviews/{sid}/evaluate")
    assert report.status_code == 200, report.text
    assert report.json()["completed_at"]

    sent = {}

    class FakeResponse:
        status_code = 201

        def json(self):
            return {"messageId": "msg_123"}

    def fake_post(url, headers=None, json=None, timeout=None):
        sent.update({"url": url, "headers": headers, "payload": json})
        return FakeResponse()

    monkeypatch.setenv("BREVO_API_KEY", "brevo-test-key")
    monkeypatch.setenv("EMAIL_FROM", "no-reply@example.com")
    monkeypatch.delenv("HR_REPORT_EMAIL", raising=False)
    monkeypatch.setattr("app.services.email_service.httpx.post", fake_post)

    response = client.post(
        f"/api/v1/interviews/{sid}/email-report",
        json={"hr_email": "HR@Example.com, manager@example.com"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["sent"] is True
    assert body["to"] == "hr@example.com, manager@example.com"
    assert sent["url"] == "https://api.brevo.com/v3/smtp/email"
    assert sent["headers"]["api-key"] == "brevo-test-key"
    payload = sent["payload"]
    assert payload["to"] == [
        {"email": "hr@example.com"},
        {"email": "manager@example.com"},
    ]
    assert payload["sender"]["email"] == "no-reply@example.com"
    assert "Alex Doe" in payload["subject"]
    assert "Interview date and time:" in payload["htmlContent"]
    assert "IST" in payload["htmlContent"]
    assert "Overall score: 82 / 100" in payload["htmlContent"]
    assert "Question-wise feedback" in payload["htmlContent"]
    assert "Clear and relevant answer." in payload["htmlContent"]

    bad = client.post(
        f"/api/v1/interviews/{sid}/email-report", json={"hr_email": "not-an-email"}
    )
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "INVALID_EMAIL"

    missing = client.post(f"/api/v1/interviews/{sid}/email-report", json={})
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == "HR_EMAIL_REQUIRED"

    sent.clear()
    monkeypatch.setenv("HR_REPORT_EMAIL", "hr@company.com")
    direct = client.post(f"/api/v1/interviews/{sid}/email-report", json={})
    assert direct.status_code == 200, direct.text
    assert direct.json()["to"] == "hr@company.com"
    assert sent["payload"]["to"] == [{"email": "hr@company.com"}]

"""Shared pytest fixtures and helpers."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

os.environ.setdefault("GROQ_API_KEY", "test-key")
os.environ["DATABASE_URL"] = f"sqlite:///{(Path(tempfile.mkdtemp()) / 'test.db').as_posix()}"
os.environ["ENABLE_VIDEO_INTERVIEW"] = "false"

from app.config import get_settings  # noqa: E402
from app.database.connection import SessionLocal, engine, init_db  # noqa: E402
from app.database.repository import InterviewRepository  # noqa: E402

init_db()


@pytest.fixture()
def settings():
    return get_settings()


@pytest.fixture()
def db_session():
    init_db()
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def repository(db_session):
    return InterviewRepository(db_session)


class FakeGroq:
    """Small stand-in for GroqService with per-prompt canned responses."""

    def __init__(self, responses=None, plan_size: int = 8):
        self.responses = responses or {}
        self.plan_size = plan_size
        self.calls: list[str] = []
        self.settings = get_settings()

    def chat_json(self, prompt_name, *, validator=None, **kwargs):
        self.calls.append(prompt_name)
        if prompt_name in self.responses:
            payload = self.responses[prompt_name]
        elif prompt_name == "resume_profile":
            payload = {
                "summary": "Final year student with Python project experience.",
                "education": ["BSc Computer Science"],
                "skills": ["Python", "SQL"],
                "projects": ["Task manager app built with Python and SQLite"],
                "experience": ["Internship at a small software company"],
                "certifications": [],
                "tools": ["Git", "SQLite"],
            }
        elif prompt_name == "question_generation":
            payload = {
                "role": kwargs.get("role", "Python Developer"),
                "questions": [
                    {
                        "id": f"Q{i}",
                        "type": ["resume", "technical", "scenario", "behavioural"][i % 4],
                        "difficulty": ["easy", "medium", "hard"][i % 3],
                        "question": f"Generated question {i} for {kwargs.get('role', 'the role')}?",
                        "evaluation_focus": ["accuracy", "clarity"],
                    }
                    for i in range(1, self.plan_size + 1)
                ],
            }
        elif prompt_name == "interviewer":
            payload = {"follow_up": "Can you give a specific example from that project?"}
        elif prompt_name == "evaluation":
            payload = {
                "overall_score": 82,
                "category_scores": {
                    "role_knowledge": 85,
                    "answer_relevance": 82,
                    "problem_solving": 78,
                    "communication": 80,
                    "resume_understanding": 84,
                },
                "strengths": ["Clear explanation of the project", "Good use of examples"],
                "improvements": ["Add more detail on trade-offs", "Mention measurable outcomes"],
                "question_feedback": [
                    {
                        "question_id": "Q1",
                        "score": 8,
                        "max_score": 10,
                        "feedback": "Clear and relevant answer.",
                        "suggested_points": ["Describe your own contribution"],
                    }
                ],
                "suggested_topics": ["Testing", "System design"],
                "overall_feedback": "Good foundation with room to add depth.",
            }
        else:
            payload = {}
        if validator is not None:
            validator(payload)
        return payload


@pytest.fixture()
def fake_groq():
    return FakeGroq()


def build_pdf(text: str = "Resume") -> bytes:
    """Build a minimal text-based PDF without third-party writer libraries."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>"
        ),
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{index} 0 obj\n".encode() + body + b"\nendobj\n"
    xref_position = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_position}\n%%EOF"
    ).encode()
    return bytes(out)


def seed_interview(repository, fake_groq, name="Alex", role="Python Developer"):
    """Create a session with a saved profile and a generated plan."""
    from app.services.interview_service import InterviewService

    service = InterviewService(repository, fake_groq)
    session = service.create_session(name, role)
    repository.save_profile(
        session.id,
        None,
        {
            "summary": "Python student",
            "education": [],
            "skills": ["Python"],
            "projects": ["Task app"],
            "experience": [],
            "certifications": [],
            "tools": ["Git"],
            "source": "llm",
        },
    )
    repository.update_session(session, status="resume_processed")
    service.generate_plan(session)
    return session

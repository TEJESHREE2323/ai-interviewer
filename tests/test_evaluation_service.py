"""Tests for rubric scoring and report validation."""
import pytest

from app.config import DEFAULT_WEIGHTS
from app.services.errors import ConflictingStateError
from app.services.evaluation_service import EvaluationService, score_band, weighted_score
from app.services.interview_service import InterviewService
from tests.conftest import FakeGroq, seed_interview

LONG_ANSWER = (
    "For that project I designed the schema, wrote the Python services and reviewed the "
    "trade-offs between a simple file store and a relational database."
)


def test_weighted_score_uses_configurable_weights():
    scores = {
        "role_knowledge": 80,
        "answer_relevance": 70,
        "problem_solving": 60,
        "communication": 90,
        "resume_understanding": 100,
    }
    expected = 80 * 0.30 + 70 * 0.25 + 60 * 0.20 + 90 * 0.15 + 100 * 0.10
    assert weighted_score(scores, DEFAULT_WEIGHTS) == pytest.approx(expected, abs=0.1)


def test_weighted_score_clamps_values():
    scores = {key: 200 for key in DEFAULT_WEIGHTS}
    assert weighted_score(scores, DEFAULT_WEIGHTS) == 100.0


def test_score_bands():
    assert score_band(10) == "Needs significant improvement"
    assert score_band(35) == "Beginner performance"
    assert score_band(55) == "Developing"
    assert score_band(75) == "Good"
    assert score_band(90) == "Strong"


def test_evaluation_requires_completed_session(repository, fake_groq):
    session = seed_interview(repository, fake_groq)
    service = EvaluationService(repository, fake_groq)
    with pytest.raises(ConflictingStateError):
        service.evaluate(session)


def test_evaluation_returns_validated_report(repository, fake_groq):
    session = seed_interview(repository, fake_groq)
    interview = InterviewService(repository, fake_groq)
    interview.start(session, "text")
    for index in range(1, 9):
        interview.submit_answer(session, f"Q{index}", LONG_ANSWER)

    evaluation = EvaluationService(repository, fake_groq)
    report = evaluation.evaluate(session)

    assert 0 <= report["overall_score"] <= 100
    assert report["overall_score"] == pytest.approx(82.0, abs=0.1)
    assert report["partial"] is False
    assert len(report["question_feedback"]) == 8
    assert report["disclaimer"]
    assert repository.get_report(session.id) is not None


def test_unanswered_questions_are_marked_not_scored(repository, fake_groq):
    session = seed_interview(repository, fake_groq)
    interview = InterviewService(repository, fake_groq)
    interview.start(session, "text")
    interview.submit_answer(session, "Q1", LONG_ANSWER, skip=False)
    interview.complete(session)

    evaluation = EvaluationService(repository, fake_groq)
    report = evaluation.evaluate(session)
    unanswered = [item for item in report["question_feedback"] if item["question_id"] != "Q1"]
    assert unanswered
    assert all(item["answered"] is False for item in unanswered)
    assert all(item["score"] == 0 for item in unanswered)
    assert report["partial"] is True


def test_invalid_evaluation_payload_is_rejected(repository):
    class BadGroq(FakeGroq):
        def chat_json(self, prompt_name, *, validator=None, **kwargs):
            payload = {"overall_score": 500}
            if validator:
                validator(payload)
            return payload

    session = seed_interview(repository, FakeGroq())
    interview = InterviewService(repository, FakeGroq())
    interview.start(session, "text")
    interview.submit_answer(session, "Q1", LONG_ANSWER)
    interview.complete(session)

    evaluation = EvaluationService(repository, BadGroq())
    with pytest.raises(Exception):
        evaluation.evaluate(session)

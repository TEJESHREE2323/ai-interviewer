"""Tests for session transitions, plan generation and answer handling."""
import pytest

from app.services.errors import ConflictingStateError
from app.services.interview_service import InterviewService
from tests.conftest import FakeGroq, seed_interview

LONG_ANSWER = (
    "In my project I built a task manager with Python and SQLite. I designed the data model, "
    "wrote the API layer and tested the main user flows before the demo."
)


def test_session_gets_unique_id(repository, fake_groq):
    service = InterviewService(repository, fake_groq)
    first = service.create_session("Alex", "Python Developer")
    second = service.create_session("Sam", "Data Analyst")
    assert first.id.startswith("int_")
    assert first.id != second.id
    assert first.status == "created"


def test_plan_has_configured_question_count(repository, fake_groq):
    session = seed_interview(repository, fake_groq)
    questions = repository.list_questions(session.id)
    assert len(questions) == 8
    assert [question.code for question in questions] == [f"Q{i}" for i in range(1, 9)]
    assert session.status == "ready"


def test_plan_requires_resume(repository, fake_groq):
    service = InterviewService(repository, fake_groq)
    session = service.create_session("Alex", "Python Developer")
    with pytest.raises(ConflictingStateError):
        service.generate_plan(session)


def test_start_and_answer_flow(repository, fake_groq):
    session = seed_interview(repository, fake_groq)
    service = InterviewService(repository, fake_groq)
    first = service.start(session, "text")
    assert session.status == "in_progress"
    assert first.code == "Q1"

    action, next_question = service.submit_answer(session, "Q1", LONG_ANSWER)
    assert action == "next_question"
    assert next_question.code == "Q2"
    assert repository.list_answers(session.id)[0].answer_text.startswith("In my project")


def test_short_answer_triggers_follow_up(repository, fake_groq):
    session = seed_interview(repository, fake_groq)
    service = InterviewService(repository, fake_groq)
    service.start(session, "text")
    action, question = service.submit_answer(session, "Q1", "A task app.")
    assert action == "follow_up"
    assert question.code == "Q1-F1"
    assert question.is_follow_up is True


def test_complete_blocks_new_answers(repository, fake_groq):
    session = seed_interview(repository, fake_groq)
    service = InterviewService(repository, fake_groq)
    service.start(session, "text")
    service.complete(session)
    assert session.status == "completed"
    with pytest.raises(ConflictingStateError):
        service.submit_answer(session, "Q1", LONG_ANSWER)


def test_skipped_answer_advances(repository, fake_groq):
    session = seed_interview(repository, fake_groq)
    service = InterviewService(repository, fake_groq)
    service.start(session, "text")
    action, question = service.submit_answer(session, "Q1", "", skip=True)
    assert action == "next_question"
    assert question.code == "Q2"


def test_finishing_all_questions_completes_session(repository, fake_groq):
    session = seed_interview(repository, fake_groq)
    service = InterviewService(repository, fake_groq)
    service.start(session, "text")
    for index in range(1, 9):
        action, question = service.submit_answer(session, f"Q{index}", LONG_ANSWER)
    assert action == "interview_complete"
    assert question is None
    assert session.status == "completed"
    assert session.completed_at is not None

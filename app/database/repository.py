"""Database access helpers for interview sessions and related records."""
from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    CandidateProfile,
    InterviewAnswer,
    InterviewQuestion,
    InterviewReport,
    InterviewSession,
    User,
)


class InterviewRepository:
    """Wraps a SQLAlchemy session with the queries the interview flow needs."""

    def __init__(self, db: Session) -> None:
        self.db = db

    # -- sessions ---------------------------------------------------------
    def create_session(self, candidate_name: str, target_role: str, session_id: str | None = None) -> InterviewSession:
        session = InterviewSession(
            id=session_id or f"int_{uuid4().hex[:12]}",
            candidate_name=candidate_name,
            target_role=target_role,
            status="created",
        )
        self.db.add(session)
        self.db.commit()
        self.db.refresh(session)
        return session

    def get_session(self, session_id: str) -> InterviewSession | None:
        return self.db.get(InterviewSession, session_id)

    def update_session(self, session: InterviewSession, **fields) -> InterviewSession:
        for key, value in fields.items():
            setattr(session, key, value)
        self.db.commit()
        self.db.refresh(session)
        return session

    def delete_session(self, session: InterviewSession) -> None:
        self.db.delete(session)
        self.db.commit()

    # -- profile ----------------------------------------------------------
    def save_profile(self, session_id: str, resume_text: str | None, profile: dict) -> CandidateProfile:
        existing = self.get_profile(session_id)
        if existing is not None:
            existing.resume_text = resume_text
            existing.profile_json = profile
            self.db.commit()
            self.db.refresh(existing)
            return existing
        record = CandidateProfile(
            id=f"prof_{uuid4().hex[:12]}",
            session_id=session_id,
            resume_text=resume_text,
            profile_json=profile,
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return record

    def get_profile(self, session_id: str) -> CandidateProfile | None:
        return self.db.scalar(
            select(CandidateProfile).where(CandidateProfile.session_id == session_id)
        )

    # -- questions --------------------------------------------------------
    def replace_questions(self, session_id: str, questions: list[dict]) -> list[InterviewQuestion]:
        for existing in self.list_questions(session_id):
            self.db.delete(existing)
        self.db.flush()

        records = []
        for item in questions:
            code = item["code"]
            record = InterviewQuestion(
                id=f"{session_id}:{code}",
                code=code,
                session_id=session_id,
                question_text=item["question_text"],
                question_type=item.get("question_type", "technical"),
                difficulty=item.get("difficulty", "medium"),
                evaluation_focus=item.get("evaluation_focus", []),
                sequence_number=item["sequence_number"],
                is_follow_up=item.get("is_follow_up", False),
            )
            self.db.add(record)
            records.append(record)
        self.db.commit()
        for record in records:
            self.db.refresh(record)
        return records

    def add_question(self, session_id: str, item: dict) -> InterviewQuestion:
        code = item["code"]
        record = InterviewQuestion(
            id=f"{session_id}:{code}",
            code=code,
            session_id=session_id,
            question_text=item["question_text"],
            question_type=item.get("question_type", "follow_up"),
            difficulty=item.get("difficulty", "medium"),
            evaluation_focus=item.get("evaluation_focus", []),
            sequence_number=item["sequence_number"],
            is_follow_up=item.get("is_follow_up", True),
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return record

    def list_questions(self, session_id: str) -> list[InterviewQuestion]:
        return list(
            self.db.scalars(
                select(InterviewQuestion)
                .where(InterviewQuestion.session_id == session_id)
                .order_by(InterviewQuestion.sequence_number, InterviewQuestion.code)
            )
        )

    def get_question_by_code(self, session_id: str, code: str) -> InterviewQuestion | None:
        return self.db.scalar(
            select(InterviewQuestion).where(
                InterviewQuestion.session_id == session_id,
                InterviewQuestion.code == code,
            )
        )

    # -- answers ----------------------------------------------------------
    def save_answer(self, session_id: str, question: InterviewQuestion, answer_text: str) -> InterviewAnswer:
        existing = self.get_answer(session_id, question.id)
        if existing is not None:
            existing.answer_text = answer_text
            existing.answered_at = datetime.utcnow()
            self.db.commit()
            self.db.refresh(existing)
            return existing
        record = InterviewAnswer(
            id=f"ans_{uuid4().hex[:12]}",
            session_id=session_id,
            question_id=question.id,
            answer_text=answer_text,
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return record

    def get_answer(self, session_id: str, question_id: str) -> InterviewAnswer | None:
        return self.db.scalar(
            select(InterviewAnswer).where(
                InterviewAnswer.session_id == session_id,
                InterviewAnswer.question_id == question_id,
            )
        )

    def list_answers(self, session_id: str) -> list[InterviewAnswer]:
        return list(
            self.db.scalars(
                select(InterviewAnswer)
                .where(InterviewAnswer.session_id == session_id)
                .order_by(InterviewAnswer.answered_at)
            )
        )

    # -- reports ----------------------------------------------------------
    def save_report(self, session_id: str, report: dict) -> InterviewReport:
        existing = self.get_report(session_id)
        if existing is not None:
            self.db.delete(existing)
            self.db.flush()
        record = InterviewReport(
            id=f"rep_{uuid4().hex[:12]}",
            session_id=session_id,
            overall_score=report["overall_score"],
            category_scores=report["category_scores"],
            strengths=report["strengths"],
            improvements=report["improvements"],
            question_feedback=report["question_feedback"],
            suggested_topics=report["suggested_topics"],
            overall_feedback=report["overall_feedback"],
            partial=report["partial"],
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return record

    def get_report(self, session_id: str) -> InterviewReport | None:
        return self.db.scalar(
            select(InterviewReport).where(InterviewReport.session_id == session_id)
        )

    # -- users -----------------------------------------------------------
    def get_user_by_email(self, email: str) -> User | None:
        return self.db.scalar(select(User).where(User.email == email))

    def create_user(self, email: str, name: str, password_hash: str, salt: str) -> User:
        from uuid import uuid4

        record = User(
            id=f"usr_{uuid4().hex[:12]}",
            email=email,
            name=name,
            password_hash=password_hash,
            salt=salt,
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return record

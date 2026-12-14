"""Interview orchestration: sessions, plans, answers and follow-ups."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from app.config import Settings, get_settings
from app.database.repository import InterviewRepository
from app.models import InterviewQuestion, InterviewSession
from app.services.errors import ConflictingStateError, LLMUnavailableError
from app.services.groq_service import GroqService

FINAL_STATUSES = {"completed", "failed"}
VALID_TYPES = {"resume", "technical", "scenario", "behavioural"}
VALID_DIFFICULTIES = {"easy", "medium", "hard"}


def question_to_dict(question: InterviewQuestion) -> dict:
    return {
        "id": question.code,
        "type": question.question_type,
        "difficulty": question.difficulty,
        "question": question.question_text,
        "evaluation_focus": list(question.evaluation_focus or []),
        "sequence_number": question.sequence_number,
        "is_follow_up": question.is_follow_up,
    }


class InterviewService:
    def __init__(
        self,
        repository: InterviewRepository,
        groq: GroqService | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.repo = repository
        self.settings = settings or get_settings()
        self.groq = groq or GroqService(self.settings)

    # -- session lifecycle ------------------------------------------------
    def create_session(self, candidate_name: str, target_role: str) -> InterviewSession:
        return self.repo.create_session(candidate_name=candidate_name, target_role=target_role)

    def save_profile(self, session: InterviewSession, profile_dict: dict, resume_chars: int) -> InterviewSession:
        self.repo.save_profile(session.id, None, profile_dict)
        return self.repo.update_session(session, status="resume_processed")

    # -- plan -------------------------------------------------------------
    def generate_plan(self, session: InterviewSession) -> list[InterviewQuestion]:
        if session.status in FINAL_STATUSES or session.status == "in_progress":
            raise ConflictingStateError("This interview can no longer change its plan.")
        profile = self.repo.get_profile(session.id)
        if profile is None:
            raise ConflictingStateError("Upload a resume before generating the interview plan.")

        profile_json = json.dumps(profile.profile_json, ensure_ascii=False)[:6000]
        requested = max(3, min(self.settings.max_interview_questions, 20))

        payload = self.groq.chat_json(
            "question_generation",
            role=session.target_role,
            mode=session.interview_mode or "text",
            num_questions=requested,
            profile_json=profile_json,
            temperature=0.6,
            max_tokens=3000,
            validator=self._validate_plan,
        )

        raw_questions = payload.get("questions", [])[:requested]
        records: list[dict] = []
        for index, item in enumerate(raw_questions, start=1):
            text = str(item.get("question", "")).strip()
            if not text:
                continue
            q_type = str(item.get("type", "technical")).lower()
            difficulty = str(item.get("difficulty", "medium")).lower()
            focus = item.get("evaluation_focus", [])
            records.append(
                {
                    "code": f"Q{index}",
                    "question_text": text,
                    "question_type": q_type if q_type in VALID_TYPES else "technical",
                    "difficulty": difficulty if difficulty in VALID_DIFFICULTIES else "medium",
                    "evaluation_focus": [str(point)[:80] for point in focus][:5] if isinstance(focus, list) else [],
                    "sequence_number": index,
                }
            )

        if len(records) < 3:
            raise LLMUnavailableError("The AI service did not return enough valid questions. Please retry.")

        questions = self.repo.replace_questions(session.id, records)
        self.repo.update_session(session, status="ready")
        return questions

    @staticmethod
    def _validate_plan(payload: dict) -> None:
        questions = payload.get("questions")
        if not isinstance(questions, list) or not questions:
            raise ValueError("The plan must contain a non-empty 'questions' list.")
        for item in questions:
            if not isinstance(item, dict) or not str(item.get("question", "")).strip():
                raise ValueError("Every planned question needs a 'question' string.")

    # -- interview --------------------------------------------------------
    def start(self, session: InterviewSession, mode: str) -> InterviewQuestion | None:
        if session.status in FINAL_STATUSES:
            raise ConflictingStateError("This interview is already finished.")
        if mode == "video" and not self.settings.video_configured:
            raise ConflictingStateError("Video interviews are not available right now. Please use text mode.")
        questions = self.repo.list_questions(session.id)
        if not questions:
            raise ConflictingStateError("Generate the interview plan before starting.")
        self.repo.update_session(session, interview_mode=mode, status="in_progress")
        return self.next_question(session)

    def next_question(self, session: InterviewSession) -> InterviewQuestion | None:
        answered_ids = {answer.question_id for answer in self.repo.list_answers(session.id)}
        for question in self.repo.list_questions(session.id):
            if question.id not in answered_ids:
                return question
        return None

    def submit_answer(
        self,
        session: InterviewSession,
        question_code: str,
        answer_text: str,
        skip: bool = False,
    ) -> tuple[str, InterviewQuestion | None]:
        if session.status != "in_progress":
            raise ConflictingStateError("This interview is not in progress, or it is already complete.")

        question = self.repo.get_question_by_code(session.id, question_code)
        if question is None:
            raise ConflictingStateError("That question does not belong to this interview.")
        if self.repo.get_answer(session.id, question.id) is not None:
            raise ConflictingStateError("This question has already been answered.")

        text = "" if skip else answer_text.strip()[: self.settings.max_answer_chars]
        self.repo.save_answer(session.id, question, text)

        if not skip and self._needs_follow_up(question, text):
            follow_up = self._create_follow_up(session, question, text)
            if follow_up is not None:
                return "follow_up", follow_up

        upcoming = self.next_question(session)
        if upcoming is not None:
            return "next_question", upcoming

        self.complete(session)
        return "interview_complete", None

    def _needs_follow_up(self, question: InterviewQuestion, answer_text: str) -> bool:
        if self.settings.max_follow_ups <= 0:
            return False
        if len(answer_text.split()) >= self.settings.min_answer_words:
            return False
        base_code = question.code.split("-F")[0]
        existing = [
            item
            for item in self.repo.list_questions(question.session_id)
            if item.code.startswith(f"{base_code}-F")
        ]
        return len(existing) < self.settings.max_follow_ups

    def _create_follow_up(
        self, session: InterviewSession, question: InterviewQuestion, answer_text: str
    ) -> InterviewQuestion | None:
        base_code = question.code.split("-F")[0]
        existing = [
            item
            for item in self.repo.list_questions(session.id)
            if item.code.startswith(f"{base_code}-F")
        ]
        profile = self.repo.get_profile(session.id)
        profile_json = json.dumps(profile.profile_json if profile else {}, ensure_ascii=False)[:3000]

        try:
            payload = self.groq.chat_json(
                "interviewer",
                role=session.target_role,
                question=question.question_text,
                answer=answer_text,
                profile_json=profile_json,
                temperature=0.5,
                max_tokens=300,
            )
        except Exception:
            return None

        follow_text = str(payload.get("follow_up", "")).strip()
        if not follow_text:
            return None

        number = len(existing) + 1
        return self.repo.add_question(
            session.id,
            {
                "code": f"{base_code}-F{number}",
                "question_text": follow_text[:600],
                "question_type": "follow_up",
                "difficulty": question.difficulty,
                "evaluation_focus": list(question.evaluation_focus or []),
                "sequence_number": question.sequence_number,
                "is_follow_up": True,
            },
        )

    def import_video_transcript(
        self, session: InterviewSession, messages: list[dict]
    ) -> int:
        """Store the candidate's spoken lines as answers, then return how many."""
        if session.status == "completed":
            return 0
        if session.status != "in_progress":
            raise ConflictingStateError("This interview is not in progress, or it is already complete.")

        lines = [
            str(item.get("message", "")).strip()
            for item in messages
            if str(item.get("sender", "")).lower() == "user"
        ]
        lines = [line for line in lines if line]
        if not lines:
            return 0

        answered_ids = {answer.question_id for answer in self.repo.list_answers(session.id)}
        pending = [
            question
            for question in self.repo.list_questions(session.id)
            if question.id not in answered_ids
        ]
        if not pending:
            return 0

        saved = 0
        for index, question in enumerate(pending):
            if index >= len(lines):
                break
            text = lines[index]
            if index == len(pending) - 1:
                text = " ".join(lines[index:])
            text = text[: self.settings.max_answer_chars]
            self.repo.save_answer(session.id, question, text)
            saved += 1
        return saved

    def complete(self, session: InterviewSession) -> dict:
        if session.status == "completed":
            return self.summary(session)
        if session.status != "in_progress":
            raise ConflictingStateError("This interview has not started yet.")
        completed_at = datetime.now(timezone.utc)
        self.repo.update_session(session, status="completed", completed_at=completed_at)
        return self.summary(session)

    def summary(self, session: InterviewSession) -> dict:
        return {
            "session_id": session.id,
            "status": session.status,
            "answered_questions": self.answered_count(session),
            "total_questions": len(self.repo.list_questions(session.id)),
            "partial": self.answered_count(session) < len(self.repo.list_questions(session.id)),
        }

    def answered_count(self, session: InterviewSession) -> int:
        questions = self.repo.list_questions(session.id)
        answered_ids = {
            answer.question_id
            for answer in self.repo.list_answers(session.id)
            if answer.answer_text and answer.answer_text.strip()
        }
        return sum(1 for question in questions if question.id in answered_ids)

    def progress(self, session: InterviewSession) -> dict:
        questions = self.repo.list_questions(session.id)
        answered = self.repo.list_answers(session.id)
        answered_ids = {answer.question_id for answer in answered}
        return {
            "total_questions": len(questions),
            "answered_questions": self.answered_count(session),
            "stored_answers": len(answered_ids),
        }

    def plan_question_count(self, session: InterviewSession) -> int:
        return len(self.repo.list_questions(session.id))


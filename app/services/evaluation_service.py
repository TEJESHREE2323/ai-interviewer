"""Rubric-based evaluation and report generation."""
from __future__ import annotations

import json

from app.config import Settings, get_settings
from app.database.repository import InterviewRepository
from app.models import InterviewSession
from app.schemas.interview import EvaluationResult
from app.services.errors import AppError, ConflictingStateError
from app.services.groq_service import GroqService

CATEGORY_LABELS = {
    "role_knowledge": "Role-specific knowledge",
    "answer_relevance": "Answer relevance and accuracy",
    "problem_solving": "Problem-solving and reasoning",
    "communication": "Communication and structure",
    "resume_understanding": "Resume and project understanding",
}

DISCLAIMER = (
    "This report is AI-generated practice feedback, not a hiring decision or a "
    "probability of being hired. AI evaluation can be imperfect. Use it as guidance."
)


class EvaluationService:
    def __init__(
        self,
        repository: InterviewRepository,
        groq: GroqService | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.repo = repository
        self.settings = settings or get_settings()
        self.groq = groq or GroqService(self.settings)

    def evaluate(self, session: InterviewSession) -> dict:
        if session.status != "completed":
            raise ConflictingStateError("Finish the interview before you request an evaluation.")
        if self.repo.get_report(session.id) is not None and self.repo.list_answers(session.id):
            return self.serialize_report(session)

        questions = self.repo.list_questions(session.id)
        if not questions:
            raise ConflictingStateError("This interview has no questions to evaluate.")

        answers = {answer.question_id: answer for answer in self.repo.list_answers(session.id)}
        if not any(answer.answer_text.strip() for answer in answers.values()):
            raise AppError("NO_ANSWERS", "There are no answers to evaluate. Please retry the interview.", 400)

        items = []
        unanswered = []
        for question in questions:
            answer = answers.get(question.id)
            text = answer.answer_text.strip() if answer else ""
            if not text:
                unanswered.append(question.code)
            items.append(
                {
                    "question_id": question.code,
                    "type": question.question_type,
                    "difficulty": question.difficulty,
                    "question": question.question_text,
                    "answer": text,
                    "answered": bool(text),
                }
            )

        profile = self.repo.get_profile(session.id)
        profile_json = json.dumps(profile.profile_json if profile else {}, ensure_ascii=False)[:6000]
        weights_json = {
            key: round(value * 100) for key, value in self.settings.scoring_weights.items()
        }

        payload = self.groq.chat_json(
            "evaluation",
            role=session.target_role,
            mode=session.interview_mode or "text",
            profile_json=profile_json,
            qa_json=json.dumps(items, ensure_ascii=False)[:12000],
            unanswered=", ".join(unanswered) if unanswered else "none",
            weights_json=json.dumps(weights_json),
            temperature=0.2,
            max_tokens=3500,
            validator=self._validate_payload,
        )

        result = EvaluationResult.model_validate(payload)
        report = self._normalise(result, items, unanswered)
        self.repo.save_report(session.id, report)
        return self.serialize_report(session)

    @staticmethod
    def _validate_payload(payload: dict) -> None:
        EvaluationResult.model_validate(payload)

    def _normalise(self, result: EvaluationResult, items: list[dict], unanswered: list[str]) -> dict:
        category_scores = result.category_scores.model_dump()
        overall = weighted_score(category_scores, self.settings.scoring_weights)

        feedback_by_id = {entry.question_id: entry for entry in result.question_feedback}
        question_feedback = []
        for item in items:
            entry = feedback_by_id.get(item["question_id"])
            if entry is None:
                unanswered_mark = not item["answered"]
                question_feedback.append(
                    {
                        "question_id": item["question_id"],
                        "score": 0.0,
                        "max_score": 10.0,
                        "feedback": "No answer was recorded for this question."
                        if unanswered_mark
                        else "No specific feedback was returned for this answer.",
                        "suggested_points": [],
                        "answered": item["answered"],
                    }
                )
                continue
            max_score = max(float(entry.max_score), 1.0)
            score = min(max(float(entry.score), 0.0), max_score)
            if not item["answered"]:
                score = 0.0
            question_feedback.append(
                {
                    "question_id": entry.question_id,
                    "score": score,
                    "max_score": max_score,
                    "feedback": entry.feedback.strip(),
                    "suggested_points": [point for point in entry.suggested_points][:6],
                    "answered": item["answered"],
                }
            )

        strengths = [str(point).strip() for point in result.strengths if str(point).strip()][:8]
        improvements = [str(point).strip() for point in result.improvements if str(point).strip()][:8]
        topics = [str(point).strip() for point in result.suggested_topics if str(point).strip()][:8]

        if not strengths:
            strengths = ["You completed the interview and produced answer evidence to review."]
        if not improvements:
            improvements = ["Practise answering each question with a clear structure and concrete examples."]
        if not topics:
            topics = _focus_topics(items)

        answered_total = sum(1 for item in items if item["answered"])
        return {
            "overall_score": overall,
            "category_scores": category_scores,
            "strengths": strengths,
            "improvements": improvements,
            "question_feedback": question_feedback,
            "suggested_topics": topics,
            "overall_feedback": result.overall_feedback.strip()
            or "See the category scores and question feedback for details.",
            "partial": answered_total < len(items),
        }

    def serialize_report(self, session: InterviewSession) -> dict:
        report = self.repo.get_report(session.id)
        if report is None:
            raise AppError("REPORT_NOT_FOUND", "No report exists for this interview yet.", 404)
        return {
            "session_id": session.id,
            "candidate_name": session.candidate_name,
            "target_role": session.target_role,
            "interview_mode": session.interview_mode or "text",
            "interview_date": session.created_at,
            "completed_at": session.completed_at,
            "overall_score": round(float(report.overall_score), 1),
            "category_scores": report.category_scores,
            "strengths": report.strengths,
            "improvements": report.improvements,
            "question_feedback": report.question_feedback,
            "suggested_topics": report.suggested_topics,
            "overall_feedback": report.overall_feedback,
            "partial": report.partial,
            "disclaimer": DISCLAIMER,
        }


def weighted_score(category_scores: dict[str, float], weights: dict[str, float]) -> float:
    """Calculate the overall score from category scores and configurable weights."""
    total_weight = sum(max(weight, 0.0) for weight in weights.values())
    if total_weight <= 0:
        return 0.0
    total = 0.0
    for key, weight in weights.items():
        score = float(category_scores.get(key, 0.0))
        score = min(max(score, 0.0), 100.0)
        total += score * max(weight, 0.0)
    return round(total / total_weight, 1)


def score_band(score: float) -> str:
    if score <= 20:
        return "Needs significant improvement"
    if score <= 40:
        return "Beginner performance"
    if score <= 60:
        return "Developing"
    if score <= 80:
        return "Good"
    return "Strong"


def _focus_topics(items: list[dict]) -> list[str]:
    seen: list[str] = []
    for item in items:
        for point in item.get("evaluation_focus", []) or []:
            if point not in seen:
                seen.append(point)
    return seen[:6] or ["Role-specific fundamentals", "Answer structure"]


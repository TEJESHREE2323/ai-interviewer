"""Pydantic schemas for interview sessions, questions and answers."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

InterviewMode = Literal["text", "video"]
SessionStatus = Literal[
    "created", "resume_processed", "ready", "in_progress", "completed", "failed"
]


class InterviewCreate(BaseModel):
    candidate_name: str = Field(min_length=1, max_length=120)
    target_role: str = Field(min_length=1, max_length=160)

    @field_validator("candidate_name", "target_role")
    @classmethod
    def clean_text(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("This field is required.")
        return cleaned


class InterviewCreateResponse(BaseModel):
    session_id: str
    status: str
    candidate_name: str
    target_role: str


class QuestionOut(BaseModel):
    id: str
    type: str
    difficulty: str
    question: str
    evaluation_focus: list[str] = Field(default_factory=list)
    sequence_number: int = 1
    is_follow_up: bool = False


class ResumeProfileOut(BaseModel):
    summary: str = ""
    education: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    projects: list[str] = Field(default_factory=list)
    experience: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    source: Literal["llm", "heuristic"] = "heuristic"


class ResumeUploadResponse(BaseModel):
    session_id: str
    status: str
    resume_chars: int
    resume_truncated: bool = False
    profile: ResumeProfileOut


class PlanResponse(BaseModel):
    session_id: str
    status: str
    role: str
    questions: list[QuestionOut]


class InterviewStartRequest(BaseModel):
    mode: InterviewMode = "text"


class InterviewStartResponse(BaseModel):
    session_id: str
    mode: str
    status: str
    total_questions: int
    answered_questions: int
    current_question: QuestionOut | None = None


class AnswerCreate(BaseModel):
    question_id: str = Field(min_length=1, max_length=64)
    answer_text: str = ""
    skip: bool = False

    @field_validator("answer_text")
    @classmethod
    def clean_answer(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def answer_or_skip(self) -> "AnswerCreate":
        if not self.skip and not self.answer_text:
            raise ValueError("Please type an answer, or choose to skip the question.")
        return self


class AnswerResponse(BaseModel):
    saved: bool
    next_action: Literal["next_question", "follow_up", "interview_complete"]
    session_id: str
    next_question: QuestionOut | None = None
    answered_questions: int
    total_questions: int


class NextQuestionResponse(BaseModel):
    session_id: str
    status: str
    next_question: QuestionOut | None = None
    answered_questions: int
    total_questions: int


class CompleteResponse(BaseModel):
    session_id: str
    status: str
    answered_questions: int
    total_questions: int
    partial: bool


class VideoTranscriptResponse(BaseModel):
    session_id: str
    imported_answers: int
    answered_questions: int
    total_questions: int
    message: str


class VideoSessionResponse(BaseModel):
    session_id: str
    mode: str = "video"
    available: bool
    avatar_id: str | None = None
    room_url: str | None = None
    connection: dict | None = None
    message: str = ""


class SessionOut(BaseModel):
    session_id: str
    candidate_name: str
    target_role: str
    interview_mode: str | None = None
    status: str
    created_at: datetime | None = None
    completed_at: datetime | None = None
    total_questions: int = 0
    answered_questions: int = 0
    current_question: QuestionOut | None = None
    profile: ResumeProfileOut | None = None
    video_available: bool = False
    has_report: bool = False


class CategoryScores(BaseModel):
    role_knowledge: float = Field(ge=0, le=100)
    answer_relevance: float = Field(ge=0, le=100)
    problem_solving: float = Field(ge=0, le=100)
    communication: float = Field(ge=0, le=100)
    resume_understanding: float = Field(ge=0, le=100)


class QuestionFeedback(BaseModel):
    question_id: str
    score: float = Field(ge=0)
    max_score: float = Field(gt=0)
    feedback: str = ""
    suggested_points: list[str] = Field(default_factory=list)
    answered: bool = True


class EvaluationResult(BaseModel):
    overall_score: float = Field(ge=0, le=100)
    category_scores: CategoryScores
    strengths: list[str] = Field(default_factory=list)
    improvements: list[str] = Field(default_factory=list)
    question_feedback: list[QuestionFeedback] = Field(default_factory=list)
    suggested_topics: list[str] = Field(default_factory=list)
    overall_feedback: str = ""


class ReportEmailRequest(BaseModel):
    hr_email: str = Field(min_length=3, max_length=254)

    @field_validator("hr_email")
    @classmethod
    def clean_email(cls, value: str) -> str:
        return value.strip().lower()


class ReportEmailResponse(BaseModel):
    sent: bool
    to: str
    message_id: str = ""
    sent_at: datetime | None = None
    message: str = ""


class ReportOut(EvaluationResult):
    session_id: str
    candidate_name: str
    target_role: str
    interview_mode: str
    interview_date: datetime | None = None
    completed_at: datetime | None = None
    partial: bool = False
    disclaimer: str = (
        "This report is AI-generated practice feedback. It is not a hiring decision "
        "or a measured probability of getting a job. AI evaluation can be imperfect."
    )

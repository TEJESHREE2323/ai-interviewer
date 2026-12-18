"""Shared FastAPI dependencies and service wiring."""
from __future__ import annotations

from fastapi import Depends
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database.connection import get_db
from app.database.repository import InterviewRepository
from app.services.avatar_service import AvatarService
from app.services.email_service import EmailService
from app.services.evaluation_service import EvaluationService
from app.services.groq_service import GroqService
from app.services.interview_service import InterviewService
from app.services.resume_service import ResumeService


def settings_dep() -> Settings:
    return get_settings()


def repository_dep(db: Session = Depends(get_db)) -> InterviewRepository:
    return InterviewRepository(db)


def groq_dep(settings: Settings = Depends(settings_dep)) -> GroqService:
    return GroqService(settings)


def interview_service_dep(
    repository: InterviewRepository = Depends(repository_dep),
    groq: GroqService = Depends(groq_dep),
    settings: Settings = Depends(settings_dep),
) -> InterviewService:
    return InterviewService(repository, groq, settings)


def resume_service_dep(
    groq: GroqService = Depends(groq_dep),
    settings: Settings = Depends(settings_dep),
) -> ResumeService:
    return ResumeService(groq, settings)


def evaluation_service_dep(
    repository: InterviewRepository = Depends(repository_dep),
    groq: GroqService = Depends(groq_dep),
    settings: Settings = Depends(settings_dep),
) -> EvaluationService:
    return EvaluationService(repository, groq, settings)


def avatar_service_dep(settings: Settings = Depends(settings_dep)) -> AvatarService:
    return AvatarService(settings)


def email_service_dep(settings: Settings = Depends(settings_dep)) -> EmailService:
    return EmailService(settings)

"""Report retrieval endpoint."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import evaluation_service_dep, repository_dep
from app.api.routes.interviews import get_session_or_404
from app.database.repository import InterviewRepository
from app.schemas.interview import ReportOut
from app.services.evaluation_service import EvaluationService

router = APIRouter(prefix="/interviews", tags=["reports"])


@router.get("/{session_id}/report", response_model=ReportOut)
def get_report(
    session_id: str,
    repository: InterviewRepository = Depends(repository_dep),
    evaluation: EvaluationService = Depends(evaluation_service_dep),
) -> ReportOut:
    session = get_session_or_404(repository, session_id)
    return ReportOut(**evaluation.serialize_report(session))

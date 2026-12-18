"""Report retrieval endpoint."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import email_service_dep, evaluation_service_dep, repository_dep
from app.api.routes.interviews import get_session_or_404
from app.database.repository import InterviewRepository
from app.schemas.interview import ReportEmailRequest, ReportEmailResponse, ReportOut
from app.services.email_service import EmailService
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


@router.post("/{session_id}/email-report", response_model=ReportEmailResponse)
def email_report(
    session_id: str,
    payload: ReportEmailRequest | None = None,
    repository: InterviewRepository = Depends(repository_dep),
    evaluation: EvaluationService = Depends(evaluation_service_dep),
    emailer: EmailService = Depends(email_service_dep),
) -> ReportEmailResponse:
    session = get_session_or_404(repository, session_id)
    report = evaluation.serialize_report(session)
    result = emailer.send_report(
        report,
        session.completed_at or session.created_at,
        payload.hr_email if payload else "",
    )
    return ReportEmailResponse(
        sent=True,
        to=result["to"],
        message_id=result.get("message_id", ""),
        sent_at=result.get("sent_at"),
        message=f"Report sent to {result['to']}.",
    )

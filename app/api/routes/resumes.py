"""Resume upload and processing endpoint."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile

from app.api.deps import interview_service_dep, repository_dep, resume_service_dep
from app.api.routes.interviews import get_session_or_404
from app.database.repository import InterviewRepository
from app.schemas.interview import ResumeProfileOut, ResumeUploadResponse
from app.services.errors import ConflictingStateError
from app.services.interview_service import InterviewService
from app.services.resume_service import ResumeService

router = APIRouter(prefix="/interviews", tags=["resumes"])


@router.post("/{session_id}/resume", response_model=ResumeUploadResponse)
def upload_resume(
    session_id: str,
    file: UploadFile = File(...),
    repository: InterviewRepository = Depends(repository_dep),
    service: InterviewService = Depends(interview_service_dep),
    resumes: ResumeService = Depends(resume_service_dep),
) -> ResumeUploadResponse:
    session = get_session_or_404(repository, session_id)
    if session.status in {"in_progress", "completed", "failed"}:
        raise ConflictingStateError("This interview can no longer accept a new resume.")

    data = file.file.read(resumes.settings.max_resume_bytes + 1)
    resumes.validate_upload(file.filename, data)
    text = resumes.extract_text(data)
    profile, truncated = resumes.build_profile(text, session.target_role)

    service.save_profile(session, profile.model_dump(), len(text))
    return ResumeUploadResponse(
        session_id=session.id,
        status=session.status,
        resume_chars=len(text),
        resume_truncated=truncated,
        profile=ResumeProfileOut(**profile.model_dump()),
    )

"""Interview session endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status

from app.api.deps import (
    avatar_service_dep,
    evaluation_service_dep,
    interview_service_dep,
    repository_dep,
)
from app.database.repository import InterviewRepository
from app.models import InterviewSession
from app.schemas.interview import (
    AnswerCreate,
    AnswerResponse,
    CompleteResponse,
    InterviewCreate,
    InterviewCreateResponse,
    InterviewStartRequest,
    InterviewStartResponse,
    NextQuestionResponse,
    PlanResponse,
    QuestionOut,
    SessionOut,
    VideoSessionResponse,
    VideoTranscriptResponse,
)
from app.services.avatar_service import AvatarService
from app.services.errors import ConflictingStateError, NotFoundError
from app.services.evaluation_service import EvaluationService
from app.services.interview_service import InterviewService, question_to_dict

router = APIRouter(prefix="/interviews", tags=["interviews"])


def get_session_or_404(repository: InterviewRepository, session_id: str) -> InterviewSession:
    session = repository.get_session(session_id)
    if session is None:
        raise NotFoundError()
    return session


def build_session_out(repository: InterviewRepository, service: InterviewService, session: InterviewSession) -> SessionOut:
    profile = repository.get_profile(session.id)
    questions = repository.list_questions(session.id)
    progress = service.progress(session)
    current = None
    if session.status == "in_progress":
        question = service.next_question(session)
        if question is not None:
            current = QuestionOut(**question_to_dict(question))
    return SessionOut(
        session_id=session.id,
        candidate_name=session.candidate_name,
        target_role=session.target_role,
        interview_mode=session.interview_mode,
        status=session.status,
        created_at=session.created_at,
        completed_at=session.completed_at,
        total_questions=len(questions),
        answered_questions=progress["answered_questions"],
        current_question=current,
        profile=profile.profile_json if profile else None,
        video_available=service.settings.video_configured,
        has_report=repository.get_report(session.id) is not None,
    )


@router.post("", response_model=InterviewCreateResponse, status_code=status.HTTP_201_CREATED)
def create_interview(
    payload: InterviewCreate,
    repository: InterviewRepository = Depends(repository_dep),
    service: InterviewService = Depends(interview_service_dep),
) -> InterviewCreateResponse:
    session = service.create_session(payload.candidate_name, payload.target_role)
    return InterviewCreateResponse(
        session_id=session.id,
        status=session.status,
        candidate_name=session.candidate_name,
        target_role=session.target_role,
    )


@router.get("/{session_id}", response_model=SessionOut)
def get_interview(
    session_id: str,
    repository: InterviewRepository = Depends(repository_dep),
    service: InterviewService = Depends(interview_service_dep),
) -> SessionOut:
    session = get_session_or_404(repository, session_id)
    return build_session_out(repository, service, session)


@router.post("/{session_id}/plan", response_model=PlanResponse)
def generate_plan(
    session_id: str,
    repository: InterviewRepository = Depends(repository_dep),
    service: InterviewService = Depends(interview_service_dep),
) -> PlanResponse:
    session = get_session_or_404(repository, session_id)
    questions = service.generate_plan(session)
    return PlanResponse(
        session_id=session.id,
        status=session.status,
        role=session.target_role,
        questions=[QuestionOut(**question_to_dict(question)) for question in questions],
    )


@router.post("/{session_id}/start", response_model=InterviewStartResponse)
def start_interview(
    session_id: str,
    payload: InterviewStartRequest,
    repository: InterviewRepository = Depends(repository_dep),
    service: InterviewService = Depends(interview_service_dep),
) -> InterviewStartResponse:
    session = get_session_or_404(repository, session_id)
    question = service.start(session, payload.mode)
    progress = service.progress(session)
    return InterviewStartResponse(
        session_id=session.id,
        mode=session.interview_mode or payload.mode,
        status=session.status,
        total_questions=progress["total_questions"],
        answered_questions=progress["answered_questions"],
        current_question=QuestionOut(**question_to_dict(question)) if question else None,
    )


@router.post("/{session_id}/answers", response_model=AnswerResponse)
def submit_answer(
    session_id: str,
    payload: AnswerCreate,
    repository: InterviewRepository = Depends(repository_dep),
    service: InterviewService = Depends(interview_service_dep),
) -> AnswerResponse:
    session = get_session_or_404(repository, session_id)
    next_action, question = service.submit_answer(
        session, payload.question_id, payload.answer_text, skip=payload.skip
    )
    progress = service.progress(session)
    return AnswerResponse(
        saved=True,
        next_action=next_action,
        session_id=session.id,
        next_question=QuestionOut(**question_to_dict(question)) if question else None,
        answered_questions=progress["answered_questions"],
        total_questions=progress["total_questions"],
    )


@router.post("/{session_id}/next", response_model=NextQuestionResponse)
def next_question(
    session_id: str,
    repository: InterviewRepository = Depends(repository_dep),
    service: InterviewService = Depends(interview_service_dep),
) -> NextQuestionResponse:
    session = get_session_or_404(repository, session_id)
    if session.status == "completed":
        raise ConflictingStateError("This interview is already complete.")
    question = service.next_question(session)
    progress = service.progress(session)
    return NextQuestionResponse(
        session_id=session.id,
        status=session.status,
        next_question=QuestionOut(**question_to_dict(question)) if question else None,
        answered_questions=progress["answered_questions"],
        total_questions=progress["total_questions"],
    )


@router.post("/{session_id}/complete", response_model=CompleteResponse)
def complete_interview(
    session_id: str,
    repository: InterviewRepository = Depends(repository_dep),
    service: InterviewService = Depends(interview_service_dep),
) -> CompleteResponse:
    session = get_session_or_404(repository, session_id)
    summary = service.complete(session)
    return CompleteResponse(**summary)


@router.post("/{session_id}/evaluate")
def evaluate_interview(
    session_id: str,
    repository: InterviewRepository = Depends(repository_dep),
    service: InterviewService = Depends(interview_service_dep),
    evaluation: EvaluationService = Depends(evaluation_service_dep),
) -> dict:
    session = get_session_or_404(repository, session_id)
    if session.status == "in_progress":
        service.complete(session)
    return evaluation.evaluate(session)


@router.post("/{session_id}/video-transcript", response_model=VideoTranscriptResponse)
def import_video_transcript(
    session_id: str,
    repository: InterviewRepository = Depends(repository_dep),
    service: InterviewService = Depends(interview_service_dep),
    avatar: AvatarService = Depends(avatar_service_dep),
) -> VideoTranscriptResponse:
    """Read what the candidate said in the video call and save it as answers."""
    session = get_session_or_404(repository, session_id)
    if session.status == "completed":
        progress = service.progress(session)
        return VideoTranscriptResponse(
            session_id=session.id,
            imported_answers=0,
            answered_questions=progress["answered_questions"],
            total_questions=progress["total_questions"],
            message="This interview is already finished. Building your report.",
        )
    if session.status != "in_progress":
        raise ConflictingStateError("This interview is not in progress, or it is already complete.")
    messages = avatar.fetch_transcript(session.created_at)
    imported = service.import_video_transcript(session, messages)
    progress = service.progress(session)
    if imported:
        message = f"I saved {imported} spoken answers from your call."
    else:
        message = "I could not find your spoken words yet. Talk with the interviewer first."
    return VideoTranscriptResponse(
        session_id=session.id,
        imported_answers=imported,
        answered_questions=progress["answered_questions"],
        total_questions=progress["total_questions"],
        message=message,
    )


@router.post("/{session_id}/video-session", response_model=VideoSessionResponse)
def create_video_session(
    session_id: str,
    repository: InterviewRepository = Depends(repository_dep),
    avatar: AvatarService = Depends(avatar_service_dep),
) -> VideoSessionResponse:
    session = get_session_or_404(repository, session_id)
    if not avatar.available:
        return VideoSessionResponse(
            session_id=session.id,
            available=False,
            message=avatar.availability_message(),
        )
    data = avatar.create_video_session(session.id, session.target_role)
    connection = data.get("connection") or {}
    return VideoSessionResponse(
        session_id=session.id,
        available=True,
        avatar_id=data.get("avatar_id"),
        room_url=connection.get("room_url"),
        connection=connection,
        message="Your video interview is ready.",
    )


@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_interview(
    session_id: str,
    repository: InterviewRepository = Depends(repository_dep),
) -> Response:
    session = get_session_or_404(repository, session_id)
    repository.delete_session(session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

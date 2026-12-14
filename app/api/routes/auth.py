"""Authentication endpoints for user accounts."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import repository_dep
from app.database.repository import InterviewRepository
from app.schemas.auth import AuthResponse, LoginRequest, SignupRequest
from app.services.auth_service import AuthService
from app.services.errors import AppError

router = APIRouter(prefix="/auth", tags=["auth"])


def _clean_email(email: str) -> str:
    email = email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise AppError("INVALID_EMAIL", "Please enter a valid email address.", 422)
    return email


@router.post("/signup", response_model=AuthResponse, status_code=201)
def signup(
    payload: SignupRequest,
    repository: InterviewRepository = Depends(repository_dep),
) -> AuthResponse:
    email = _clean_email(payload.email)
    if repository.get_user_by_email(email) is not None:
        raise AppError("EMAIL_TAKEN", "An account with this email already exists.", 409)
    auth = AuthService()
    password_hash, salt = auth.hash_password(payload.password)
    user = repository.create_user(email, payload.name.strip(), password_hash, salt)
    return AuthResponse(email=user.email, name=user.name, message="Account created.")


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest,
    repository: InterviewRepository = Depends(repository_dep),
) -> AuthResponse:
    email = _clean_email(payload.email)
    user = repository.get_user_by_email(email)
    if user is None:
        raise AppError("INVALID_CREDENTIALS", "Incorrect email or password.", 401)
    auth = AuthService()
    if not auth.verify_password(payload.password, user.password_hash, user.salt):
        raise AppError("INVALID_CREDENTIALS", "Incorrect email or password.", 401)
    return AuthResponse(email=user.email, name=user.name, message="Login successful.")

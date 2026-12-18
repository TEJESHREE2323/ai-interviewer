"""Environment and application configuration."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, replace
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / ".env"
load_dotenv(ENV_FILE)

DEFAULT_WEIGHTS: dict[str, float] = {
    "role_knowledge": 0.30,
    "answer_relevance": 0.25,
    "problem_solving": 0.20,
    "communication": 0.15,
    "resume_understanding": 0.10,
}


def _get_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _get_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def _get_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw.strip())
    except ValueError:
        return default


def _get_weights() -> dict[str, float]:
    raw = os.getenv("SCORING_WEIGHTS")
    if not raw or not raw.strip():
        return dict(DEFAULT_WEIGHTS)
    try:
        parsed = json.loads(raw)
        weights = {str(key): float(value) for key, value in parsed.items()}
    except (ValueError, TypeError, AttributeError):
        return dict(DEFAULT_WEIGHTS)
    if set(weights) != set(DEFAULT_WEIGHTS) or any(value < 0 for value in weights.values()):
        return dict(DEFAULT_WEIGHTS)
    if sum(weights.values()) <= 0:
        return dict(DEFAULT_WEIGHTS)
    return weights


@dataclass(frozen=True)
class Settings:
    """Runtime settings. Secrets are read from the server environment only."""

    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    beyond_presence_api_key: str = ""
    beyond_presence_agent_id: str = ""
    beyond_presence_api_url: str = "https://api.bey.dev"
    database_url: str = "sqlite:///./interviews.db"
    max_resume_size_mb: int = 3
    max_resume_chars: int = 20000
    max_interview_questions: int = 8
    max_follow_ups: int = 1
    min_answer_words: int = 12
    enable_video_interview: bool = False
    llm_timeout_seconds: float = 30.0
    llm_max_retries: int = 2
    max_answer_chars: int = 6000
    max_name_chars: int = 120
    max_role_chars: int = 160
    brevo_api_key: str = ""
    email_from: str = ""
    email_from_name: str = "Thought Frameworks Interviewer"
    hr_report_email: str = ""
    upload_dir: Path = BASE_DIR / "uploads"
    scoring_weights: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))

    @property
    def max_resume_bytes(self) -> int:
        return self.max_resume_size_mb * 1024 * 1024

    @property
    def video_configured(self) -> bool:
        return bool(
            self.enable_video_interview
            and self.beyond_presence_api_key
            and self.beyond_presence_agent_id
        )

    @property
    def email_configured(self) -> bool:
        return bool(self.brevo_api_key and self.email_from)

    @property
    def hr_report_emails(self) -> list[str]:
        """HR email addresses from HR_REPORT_EMAIL. Separate many with commas."""
        return [
            item.strip().lower()
            for item in self.hr_report_email.split(",")
            if item.strip()
        ]


def get_settings() -> Settings:
    """Read the current environment on every call so updated secrets apply."""
    return Settings(
        groq_api_key=os.getenv("GROQ_API_KEY", "").strip(),
        groq_model=os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip(),
        beyond_presence_api_key=os.getenv("BEYOND_PRESENCE_API_KEY", "").strip(),
        beyond_presence_agent_id=os.getenv("BEYOND_PRESENCE_AGENT_ID", "").strip(),
        beyond_presence_api_url=os.getenv("BEYOND_PRESENCE_API_URL", "https://api.bey.dev").strip(),
        database_url=os.getenv("DATABASE_URL", "sqlite:///./interviews.db").strip(),
        max_resume_size_mb=_get_int("MAX_RESUME_SIZE_MB", 3),
        max_resume_chars=_get_int("MAX_RESUME_CHARS", 20000),
        max_interview_questions=_get_int("MAX_INTERVIEW_QUESTIONS", 8),
        max_follow_ups=_get_int("MAX_FOLLOW_UPS", 1),
        min_answer_words=_get_int("MIN_ANSWER_WORDS", 12),
        enable_video_interview=_get_bool("ENABLE_VIDEO_INTERVIEW", False),
        llm_timeout_seconds=_get_float("LLM_TIMEOUT_SECONDS", 30.0),
        llm_max_retries=_get_int("LLM_MAX_RETRIES", 2),
        max_answer_chars=_get_int("MAX_ANSWER_CHARS", 6000),
        max_name_chars=_get_int("MAX_NAME_CHARS", 120),
        max_role_chars=_get_int("MAX_ROLE_CHARS", 160),
        brevo_api_key=os.getenv("BREVO_API_KEY", "").strip(),
        email_from=os.getenv("EMAIL_FROM", "").strip(),
        email_from_name=os.getenv("EMAIL_FROM_NAME", "Thought Frameworks Interviewer").strip(),
        hr_report_email=os.getenv("HR_REPORT_EMAIL", "").strip(),
        upload_dir=BASE_DIR / "uploads",
        scoring_weights=_get_weights(),
    )


def settings_with(settings: Settings, **overrides) -> Settings:
    """Return a copy of the settings with explicit overrides (used by tests)."""
    return replace(settings, **overrides)

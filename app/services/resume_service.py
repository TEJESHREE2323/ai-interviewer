"""PDF resume validation, text extraction and profile preparation."""
from __future__ import annotations

import io
import re
from pathlib import Path

from pypdf import PdfReader

from app.config import Settings, get_settings
from app.schemas.resume import CandidateProfile
from app.services.errors import InvalidResumeError, ScannedResumeError
from app.services.groq_service import GroqService

MAX_PAGES = 20
_WHITESPACE = re.compile(r"[ \t\u00a0]+")
_BLANK_LINES = re.compile(r"\n{3,}")
_SECTION_KEYS = {
    "education": ("education", "academic", "qualification"),
    "skills": ("skills", "technical skills", "core competencies", "expertise"),
    "projects": ("projects", "project experience", "academic projects"),
    "experience": ("experience", "internship", "work history", "employment"),
    "certifications": ("certification", "certificate", "licenses"),
    "tools": ("tools", "technologies", "tech stack", "languages"),
}


class ResumeService:
    """Validates an uploaded PDF and turns it into a candidate profile."""

    def __init__(self, groq: GroqService | None = None, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.groq = groq or GroqService(self.settings)

    # -- validation and extraction ---------------------------------------
    def validate_upload(self, filename: str | None, data: bytes) -> None:
        if not filename:
            raise InvalidResumeError("Please choose a PDF resume to upload.")
        if Path(filename).suffix.lower() != ".pdf":
            raise InvalidResumeError(
                "Only PDF resumes are supported. Please upload a .pdf file.",
                code="UNSUPPORTED_FILE_TYPE",
                status_code=415,
            )
        if not data:
            raise InvalidResumeError("The uploaded file is empty. Please upload a text-based PDF.")
        if len(data) > self.settings.max_resume_bytes:
            raise InvalidResumeError(
                f"The file is larger than the {self.settings.max_resume_size_mb} MB limit.",
                code="FILE_TOO_LARGE",
                status_code=413,
            )
        if not data.lstrip().startswith(b"%PDF"):
            raise InvalidResumeError("The uploaded file is not a valid PDF.")

    def extract_text(self, data: bytes) -> str:
        try:
            reader = PdfReader(io.BytesIO(data))
        except Exception as exc:
            raise InvalidResumeError(
                "The uploaded PDF could not be read. Please upload a text-based PDF."
            ) from exc

        if getattr(reader, "is_encrypted", False):
            try:
                if reader.decrypt("") == 0:
                    raise InvalidResumeError(
                        "This PDF is password protected. Please upload an unlocked PDF.",
                        code="ENCRYPTED_PDF",
                    )
            except InvalidResumeError:
                raise
            except Exception as exc:
                raise InvalidResumeError(
                    "This PDF is password protected. Please upload an unlocked PDF.",
                    code="ENCRYPTED_PDF",
                ) from exc

        if len(reader.pages) > MAX_PAGES:
            raise InvalidResumeError(
                f"The PDF has too many pages (limit: {MAX_PAGES}). Please upload a shorter resume.",
                code="RESUME_TOO_LONG",
            )

        chunks: list[str] = []
        try:
            for page in reader.pages:
                chunks.append(page.extract_text() or "")
        except Exception as exc:
            raise InvalidResumeError(
                "The uploaded PDF could not be read. Please upload a text-based PDF."
            ) from exc

        text = self._normalise("\n".join(chunks))
        if len(text) < 30:
            raise ScannedResumeError()
        return text

    @staticmethod
    def _normalise(text: str) -> str:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        text = _WHITESPACE.sub(" ", text)
        lines = [line.strip() for line in text.split("\n")]
        return _BLANK_LINES.sub("\n\n", "\n".join(lines)).strip()

    # -- profile ----------------------------------------------------------
    def build_profile(self, resume_text: str, target_role: str) -> tuple[CandidateProfile, bool]:
        """Return the profile and whether the resume text was truncated."""
        truncated = len(resume_text) > self.settings.max_resume_chars
        text_for_model = resume_text[: self.settings.max_resume_chars]

        payload = None
        try:
            payload = self.groq.chat_json(
                "resume_profile",
                target_role=target_role,
                resume_text=text_for_model,
                temperature=0.1,
                max_tokens=1800,
            )
        except Exception:
            payload = None

        if payload is not None:
            data = {
                key: payload.get(key, []) if key != "summary" else str(payload.get("summary", ""))
                for key in ("summary", "education", "skills", "projects", "experience", "certifications", "tools")
            }
            data["source"] = "llm"
            try:
                profile = CandidateProfile.model_validate(data)
                if any(
                    [
                        profile.summary,
                        profile.education,
                        profile.skills,
                        profile.projects,
                        profile.experience,
                        profile.certifications,
                        profile.tools,
                    ]
                ):
                    return profile, truncated
            except Exception:
                pass

        return self._heuristic_profile(text_for_model), truncated

    @staticmethod
    def _heuristic_profile(resume_text: str) -> CandidateProfile:
        """Simple offline fallback: split obvious resume sections without inventing facts."""
        lines = [line.strip(" -•\t") for line in resume_text.split("\n") if line.strip()]
        sections: dict[str, list[str]] = {key: [] for key in _SECTION_KEYS}
        current = None
        for line in lines:
            lowered = line.lower().strip(":")
            matched = next(
                (key for key, names in _SECTION_KEYS.items() if any(name in lowered for name in names) and len(line) < 60),
                None,
            )
            if matched is not None and (lowered.endswith(":") or len(line) < 40):
                current = matched
                continue
            if current is None:
                continue
            if len(sections[current]) >= 12:
                continue
            sections[current].append(line[:300])

        summary = lines[0][:300] if lines else ""
        profile = CandidateProfile(
            summary=summary,
            education=sections["education"],
            skills=_split_items(sections["skills"]),
            projects=sections["projects"],
            experience=sections["experience"],
            certifications=sections["certifications"],
            tools=_split_items(sections["tools"]),
            source="heuristic",
        )
        return profile


def _split_items(lines: list[str]) -> list[str]:
    items: list[str] = []
    for line in lines:
        for part in re.split(r"[,;|]", line):
            cleaned = part.strip(" -•\t")
            if cleaned and cleaned not in items:
                items.append(cleaned[:120])
    return items[:30]

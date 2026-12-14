"""Tests for PDF validation, extraction and profile creation."""
import pytest

from app.config import settings_with
from app.services.errors import InvalidResumeError, ScannedResumeError
from app.services.resume_service import ResumeService
from tests.conftest import FakeGroq, build_pdf

RESUME_TEXT = "Alex Doe Python Developer Skills Python SQL Projects Task manager application Education BSc Computer Science"


def test_valid_pdf_extracts_text(settings):
    service = ResumeService(FakeGroq(), settings)
    text = service.extract_text(build_pdf(RESUME_TEXT))
    assert "Python" in text
    assert len(text) > 30


@pytest.mark.parametrize("filename", ["resume.txt", "resume.docx", None])
def test_rejects_non_pdf_names(settings, filename):
    service = ResumeService(FakeGroq(), settings)
    with pytest.raises(InvalidResumeError) as exc:
        service.validate_upload(filename, build_pdf(RESUME_TEXT))
    assert exc.value.code in {"UNSUPPORTED_FILE_TYPE", "INVALID_RESUME"}


def test_rejects_empty_file(settings):
    service = ResumeService(FakeGroq(), settings)
    with pytest.raises(InvalidResumeError):
        service.validate_upload("resume.pdf", b"")


def test_rejects_non_pdf_content(settings):
    service = ResumeService(FakeGroq(), settings)
    with pytest.raises(InvalidResumeError):
        service.validate_upload("resume.pdf", b"not a pdf at all")


def test_rejects_oversized_file(settings):
    service = ResumeService(FakeGroq(), settings_with(settings, max_resume_size_mb=0))
    with pytest.raises(InvalidResumeError) as exc:
        service.validate_upload("resume.pdf", build_pdf(RESUME_TEXT))
    assert exc.value.code == "FILE_TOO_LARGE"


def test_scanned_pdf_without_text_is_reported(settings):
    service = ResumeService(FakeGroq(), settings)
    with pytest.raises(ScannedResumeError):
        service.extract_text(build_pdf(""))


def test_corrupt_pdf_is_rejected(settings):
    service = ResumeService(FakeGroq(), settings)
    with pytest.raises(InvalidResumeError):
        service.extract_text(b"%PDF-1.4 broken content")


def test_profile_comes_from_llm(settings):
    service = ResumeService(FakeGroq(), settings)
    profile, truncated = service.build_profile("Python SQL resume text", "Python Developer")
    assert profile.source == "llm"
    assert "Python" in profile.skills
    assert truncated is False


def test_profile_falls_back_when_llm_fails(settings):
    class BrokenGroq(FakeGroq):
        def chat_json(self, *args, **kwargs):
            raise RuntimeError("provider down")

    service = ResumeService(BrokenGroq(), settings)
    profile, _ = service.build_profile(
        "Summary line\n\nSkills\nPython, SQL\n\nProjects\nTask manager app", "Python Developer"
    )
    assert profile.source == "heuristic"
    assert "Python" in profile.skills


def test_long_resume_is_truncated(settings):
    service = ResumeService(FakeGroq(), settings_with(settings, max_resume_chars=50))
    _, truncated = service.build_profile("word " * 200, "Python Developer")
    assert truncated is True

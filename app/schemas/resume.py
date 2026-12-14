"""Pydantic schemas for resume extracted profiles."""
from typing import Literal

from pydantic import BaseModel, Field


class CandidateProfile(BaseModel):
    summary: str = ""
    education: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    projects: list[str] = Field(default_factory=list)
    experience: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    source: Literal["llm", "heuristic"] = "heuristic"


def empty_profile(source: Literal["llm", "heuristic"] = "heuristic") -> CandidateProfile:
    return CandidateProfile(source=source)

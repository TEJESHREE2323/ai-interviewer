"""Groq LLM integration: prompts, retries, and JSON validation."""
from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from pathlib import Path
from string import Template
from typing import Any

from app.config import BASE_DIR, Settings, get_settings
from app.services.errors import LLMNotConfiguredError, LLMUnavailableError

PROMPTS_DIR = BASE_DIR / "app" / "prompts"
_PROMPT_CACHE: dict[str, Template] = {}
logger = logging.getLogger("ai_interviewer.groq")

_JSON_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def load_prompt(name: str) -> Template:
    """Load a prompt template from app/prompts/<name>.txt."""
    if name not in _PROMPT_CACHE:
        path: Path = PROMPTS_DIR / f"{name}.txt"
        _PROMPT_CACHE[name] = Template(path.read_text(encoding="utf-8"))
    return _PROMPT_CACHE[name]


def render_prompt(name: str, **values: Any) -> str:
    return load_prompt(name).safe_substitute(**values)


def extract_json(text: str) -> dict:
    """Parse a JSON object from model output, tolerating code fences and prose."""
    if not text or not text.strip():
        raise ValueError("The model returned an empty response.")
    cleaned = _JSON_FENCE.sub("", text.strip())
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("The model response did not contain a JSON object.") from None
        parsed = json.loads(cleaned[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("The model response was not a JSON object.")
    return parsed


class GroqService:
    """Central place for Groq chat calls with bounded retries."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._client = None

    @property
    def configured(self) -> bool:
        return bool(self.settings.groq_api_key)

    def _get_client(self):
        if not self.configured:
            raise LLMNotConfiguredError()
        if self._client is None:
            from groq import Groq

            self._client = Groq(
                api_key=self.settings.groq_api_key,
                timeout=self.settings.llm_timeout_seconds,
            )
        return self._client

    def _call_model(self, system_prompt: str, user_prompt: str, temperature: float, max_tokens: int) -> str:
        client = self._get_client()
        try:
            response = client.chat.completions.create(
                model=self.settings.groq_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=temperature,
                max_tokens=max_tokens,
            )
        except Exception as exc:  # provider errors are converted to safe messages
            status = getattr(exc, "status_code", None)
            logger.warning(
                "Groq call failed: %s status=%s", exc.__class__.__name__, status
            )
            if status == 429:
                raise LLMUnavailableError(
                    "The AI service is busy (rate limit). Please retry in a moment."
                ) from exc
            if status in (401, 403):
                raise LLMUnavailableError(
                    "The AI service rejected the server key. Check GROQ_API_KEY on the server."
                ) from exc
            if status == 404:
                raise LLMUnavailableError(
                    "The AI model is not available. Check GROQ_MODEL on the server."
                ) from exc
            if status is not None and status >= 500:
                raise LLMUnavailableError("The AI service had a temporary failure. Please retry.") from exc
            if status is not None and status >= 400:
                raise LLMUnavailableError(
                    "The AI service refused the request. Check GROQ_API_KEY and GROQ_MODEL on the server."
                ) from exc
            if exc.__class__.__name__ in {"APITimeoutError", "APIConnectionError", "TimeoutException"}:
                raise LLMUnavailableError("The AI service did not respond in time. Please retry.") from exc
            raise LLMUnavailableError() from exc

        try:
            content = response.choices[0].message.content
        except (AttributeError, IndexError) as exc:
            raise LLMUnavailableError("The AI service returned an unexpected response.") from exc
        if not content:
            raise LLMUnavailableError("The AI service returned an empty response.")
        return content

    def chat_json(
        self,
        prompt_name: str,
        *,
        validator: Callable[[dict], Any] | None = None,
        system_prompt: str | None = None,
        temperature: float = 0.4,
        max_tokens: int = 2500,
        **values: Any,
    ) -> dict:
        """Render a prompt, call Groq and return validated JSON.

        A rate limit or server error is retried with backoff. Invalid JSON or a
        failed schema validation gets one correction attempt, then fails safely.
        """
        user_prompt = render_prompt(prompt_name, **values)
        system_prompt = system_prompt or load_prompt("system").template.strip()
        correction = ""
        json_attempts = 0
        transport_attempts = 0

        while True:
            try:
                raw = self._call_model(
                    system_prompt,
                    user_prompt + correction,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
            except LLMUnavailableError:
                if transport_attempts >= self.settings.llm_max_retries:
                    raise
                transport_attempts += 1
                time.sleep(min(1.5 * transport_attempts, 4.0))
                continue

            try:
                payload = extract_json(raw)
                if validator is not None:
                    validator(payload)
                return payload
            except (ValueError, TypeError) as exc:
                if json_attempts >= 1:
                    raise LLMUnavailableError(
                        "The AI service returned an invalid response. Please retry."
                    ) from exc
                json_attempts += 1
                correction = (
                    "\n\nYour previous response was not valid for the required JSON schema: "
                    f"{exc}. Return only one valid JSON object that matches the schema."
                )

"""Beyond Presence video adapter.

All provider-specific calls live here so the interview engine stays independent
of the video vendor.

Beyond Presence runs the video interviewer in a "managed agent": a saved
presenter plus a system prompt. The user joins that agent's own room at
``https://bey.chat/<agent-id>``, which needs no session API call and works on
every plan. See https://docs.bey.dev/api-reference/agents/create-agent.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

import httpx

from app.config import Settings, get_settings
from app.services.errors import VideoUnavailableError

DEFAULT_API_URL = "https://api.bey.dev"
ROOM_URL_TEMPLATE = "https://bey.chat/{agent_id}"
logger = logging.getLogger("ai_interviewer.avatar")


class AvatarService:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    @property
    def available(self) -> bool:
        return self.settings.video_configured

    @property
    def room_url(self) -> str:
        return ROOM_URL_TEMPLATE.format(agent_id=self.settings.beyond_presence_agent_id)

    def availability_message(self) -> str:
        if self.available:
            return "The video interview is available."
        return "Video interviews are temporarily unavailable. Please choose text mode."

    def _headers(self) -> dict:
        return {
            "x-api-key": self.settings.beyond_presence_api_key,
            "Content-Type": "application/json",
        }

    def _agent_url(self) -> str:
        base = (self.settings.beyond_presence_api_url or DEFAULT_API_URL).rstrip("/")
        return f"{base}/v1/agents/{self.settings.beyond_presence_agent_id}"

    def fetch_transcript(self, since: datetime | None = None) -> list[dict]:
        """Return the messages of the newest call that started after ``since``."""
        try:
            listing = self._get("/v1/calls", {"limit": 20})
        except VideoUnavailableError:
            return []

        calls = [
            call
            for call in listing.get("data", [])
            if call.get("agent_id") == self.settings.beyond_presence_agent_id
        ]
        if since is not None:
            if since.tzinfo is None:
                since = since.replace(tzinfo=timezone.utc)
            filtered = [call for call in calls if self._call_started_at(call) >= since]
            # If no call started after the session, fall back to the most recent
            # call for this agent. This avoids returning nothing when the clock
            # or the session creation time is slightly off.
            if filtered:
                calls = filtered
        if not calls:
            return []

        latest = max(calls, key=self._call_started_at)
        call_id = latest.get("id")
        if not call_id:
            return []
        try:
            messages = self._get(f"/v1/calls/{call_id}/messages")
        except VideoUnavailableError:
            return []
        if not isinstance(messages, list):
            return []
        return [item for item in messages if isinstance(item, dict)]

    @staticmethod
    def _call_started_at(call: dict) -> datetime:
        status = call.get("status") or {}
        raw = status.get("started_at") or call.get("started_at") or ""
        try:
            stamp = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        except ValueError:
            return datetime.min.replace(tzinfo=timezone.utc)
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        return stamp

    def _get(self, path: str, params: dict | None = None):
        base = (self.settings.beyond_presence_api_url or DEFAULT_API_URL).rstrip("/")
        try:
            response = httpx.get(
                f"{base}{path}", headers=self._headers(), params=params, timeout=20.0
            )
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise VideoUnavailableError(
                "The video service is unreachable. Please retry or use text mode."
            ) from exc

    def create_video_session(self, session_id: str, target_role: str) -> dict:
        """Check the managed agent and return the room the user should join."""
        if not self.available:
            raise VideoUnavailableError(self.availability_message())

        try:
            response = httpx.get(self._agent_url(), headers=self._headers(), timeout=20.0)
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            logger.warning("Beyond Presence agent check failed: status=%s", status)
            if status in (401, 403):
                raise VideoUnavailableError(
                    "The video service rejected the server key. Check BEYOND_PRESENCE_API_KEY on the server."
                ) from exc
            if status == 404:
                raise VideoUnavailableError(
                    "The video service did not find the agent. Check BEYOND_PRESENCE_AGENT_ID on the server."
                ) from exc
            if status == 429:
                raise VideoUnavailableError(
                    "The video service is busy (rate limit). Please retry in a moment."
                ) from exc
            raise VideoUnavailableError(
                "The video service rejected the interview room. Please retry or use text mode."
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise VideoUnavailableError(
                "The video service is unreachable. Please retry or use text mode."
            ) from exc

        return {
            "avatar_id": data.get("avatar_id"),
            "agent_name": data.get("name"),
            "connection": {
                "provider": "beyond_presence",
                "agent_id": self.settings.beyond_presence_agent_id,
                "avatar_id": data.get("avatar_id"),
                "room_url": self.room_url,
                "interview_session_id": session_id,
                "target_role": target_role,
            },
        }

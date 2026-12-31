"""Persistence of recordings and notes in Supabase (Postgres + Storage).

Pure service layer — **no Streamlit here**. Every row is scoped to a ``user_id``
and the queries always filter by it explicitly; Row Level Security (see
``supabase/schema.sql``) enforces the same rule server-side, so a user can never
read or write another user's data even with the anon key.

When Supabase is not configured the functions degrade gracefully: writes are
skipped and reads return empty, so the app keeps working as a single-session
tool.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .config import Settings
from .models import Notes, Transcript
from .supabase_client import get_client

NOTES_TABLE = "notes"
RECORDINGS_TABLE = "recordings"

# Columns returned for the history list (no heavy JSONB).
_LIST_COLUMNS = (
    "id, title, language, duration, word_count, speaker_count, diarized, "
    "stt_provider, stt_model, recording_id, created_at, updated_at"
)


@dataclass
class SaveResult:
    ok: bool
    note_id: str | None = None
    message: str = ""


def is_available() -> bool:
    """True when Supabase persistence can be used."""
    return get_client() is not None


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------
def save_note(
    *,
    user_id: str,
    transcript: Transcript,
    notes: Notes,
    filename: str = "recording.wav",
    mime: str = "audio/wav",
    audio: bytes | None = None,
) -> SaveResult:
    """Persist one conversation: an optional audio clip + the note + transcript.

    Returns a :class:`SaveResult`. On any failure the in-session result is kept
    and the caller can tell the user the note was not saved to history.
    """
    client = get_client()
    if client is None:
        return SaveResult(False, message="not-configured")
    if not user_id:
        return SaveResult(False, message="no-user")

    settings = Settings.load()
    try:
        audio_path = None
        size_bytes = len(audio) if audio else 0

        # 1. Recording row (metadata; audio uploaded separately if requested).
        recording = client.table(RECORDINGS_TABLE).insert(
            {
                "user_id": user_id,
                "filename": filename or "recording.wav",
                "mime": mime or "audio/wav",
                "size_bytes": size_bytes,
                "duration": round(float(transcript.duration or 0), 3),
            }
        ).execute()
        recording_id = _first_id(recording)

        # 2. Optional audio upload to private storage.
        if audio and recording_id and settings.store_audio:
            audio_path = _upload_audio(client, settings, user_id, recording_id, audio, mime)
            if audio_path:
                client.table(RECORDINGS_TABLE).update({"audio_path": audio_path}) \
                    .eq("id", recording_id).eq("user_id", user_id).execute()

        # 3. Note row (transcript + structured notes as JSONB).
        note = client.table(NOTES_TABLE).insert(
            {
                "user_id": user_id,
                "recording_id": recording_id,
                "title": (notes.title or "Untitled note").strip() or "Untitled note",
                "language": transcript.language,
                "duration": round(float(transcript.duration or 0), 3),
                "word_count": int(transcript.word_count()),
                "speaker_count": len(transcript.speakers()),
                "stt_provider": transcript.stt_provider,
                "stt_model": transcript.stt_model,
                "diarized": bool(transcript.diarized),
                "transcript": transcript.to_dict(),
                "notes": notes.to_dict(),
                "warnings": list(transcript.warnings),
            }
        ).execute()
        note_id = _first_id(note)
        return SaveResult(True, note_id=note_id)
    except Exception as exc:  # noqa: BLE001 - never crash the app over history
        return SaveResult(False, message=str(getattr(exc, "message", "") or exc))


def update_note(user_id: str, note_id: str, *, notes: Notes | None = None,
                title: str | None = None) -> bool:
    """Persist edits to an existing note (title and/or the notes JSON)."""
    client = get_client()
    if client is None or not note_id:
        return False
    patch: dict[str, Any] = {}
    if title is not None:
        patch["title"] = title.strip() or "Untitled note"
    if notes is not None:
        patch["notes"] = notes.to_dict()
        if title is None and notes.title:
            patch["title"] = notes.title.strip() or "Untitled note"
    if not patch:
        return True
    try:
        client.table(NOTES_TABLE).update(patch) \
            .eq("id", note_id).eq("user_id", user_id).execute()
        return True
    except Exception:  # noqa: BLE001
        return False


def delete_note(user_id: str, note_id: str) -> bool:
    """Delete a note (its recording row is removed via ON DELETE SET NULL / cascade)."""
    client = get_client()
    if client is None or not note_id:
        return False
    try:
        client.table(NOTES_TABLE).delete().eq("id", note_id).eq("user_id", user_id).execute()
        return True
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------
def list_notes(user_id: str, *, limit: int = 100, search: str = "") -> list[dict]:
    """Return note metadata for the history view, newest first."""
    client = get_client()
    if client is None or not user_id:
        return []
    try:
        query = client.table(NOTES_TABLE).select(_LIST_COLUMNS) \
            .eq("user_id", user_id).order("created_at", desc=True).limit(limit)
        term = (search or "").strip()
        if term:
            query = query.ilike("title", f"%{term}%")
        response = query.execute()
        return list(response.data or [])
    except Exception:  # noqa: BLE001
        return []


def get_note(user_id: str, note_id: str) -> dict | None:
    """Return the full note row (transcript + notes JSON) or ``None``."""
    client = get_client()
    if client is None or not user_id or not note_id:
        return None
    try:
        # Embed the recording row so the caller can rebuild an audio player.
        response = client.table(NOTES_TABLE) \
            .select("*, recordings(filename, mime, audio_path)") \
            .eq("id", note_id).eq("user_id", user_id).limit(1).execute()
        rows = response.data or []
        return rows[0] if rows else None
    except Exception:  # noqa: BLE001
        return None


def count_notes(user_id: str) -> int:
    """How many notes this user has saved (used for usage tracking)."""
    client = get_client()
    if client is None or not user_id:
        return 0
    try:
        response = client.table(NOTES_TABLE).select("id", count="exact") \
            .eq("user_id", user_id).execute()
        return int(getattr(response, "count", 0) or 0)
    except Exception:  # noqa: BLE001
        return 0


def download_audio(user_id: str, recording_id: str) -> bytes | None:
    """Fetch the stored audio clip for replay, or ``None`` if unavailable."""
    client = get_client()
    if client is None or not user_id or not recording_id:
        return None
    settings = Settings.load()
    try:
        meta = client.table(RECORDINGS_TABLE).select("audio_path") \
            .eq("id", recording_id).eq("user_id", user_id).limit(1).execute()
        rows = meta.data or []
        if not rows or not rows[0].get("audio_path"):
            return None
        return client.storage.from_(settings.supabase_storage_bucket) \
            .download(rows[0]["audio_path"])
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _first_id(response: Any) -> str | None:
    rows = getattr(response, "data", None) or []
    if rows and isinstance(rows[0], dict):
        value = rows[0].get("id")
        return str(value) if value else None
    return None


def _upload_audio(client: Any, settings: Settings, user_id: str, recording_id: str,
                  audio: bytes, mime: str) -> str | None:
    path = f"{user_id}/{recording_id}.mp3"
    try:
        client.storage.from_(settings.supabase_storage_bucket).upload(
            path,
            audio,
            {"content-type": mime or "audio/mpeg", "upsert": "true"},
        )
        return path
    except Exception:  # noqa: BLE001 - audio is a nice-to-have, not essential
        return None


__all__ = [
    "SaveResult",
    "count_notes",
    "delete_note",
    "download_audio",
    "get_note",
    "is_available",
    "list_notes",
    "save_note",
    "update_note",
]

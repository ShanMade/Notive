"""Unit tests for the Supabase auth + persistence layers.

These use an in-memory fake Supabase client, so they exercise our code paths
(the chained query builder, insert/update/delete/select, storage upload/download,
and the auth flows) without any network or real credentials.
"""

from __future__ import annotations

import uuid

import pytest

from services import auth, store
from services.models import Notes, Segment, Transcript


# ---------------------------------------------------------------------------
# In-memory fake Supabase client
# ---------------------------------------------------------------------------
class FakeResponse:
    def __init__(self, data=None, count=None):
        self.data = data
        self.count = count


class FakeQuery:
    def __init__(self, table, op, payload=None, select="*", count=None):
        self._table = table
        self._op = op
        self._payload = payload or {}
        self._select = select
        self._count = count
        self._filters: list[tuple[str, object]] = []
        self._ilike: tuple[str, str] | None = None
        self._order: tuple[str, bool] | None = None
        self._limit: int | None = None

    def eq(self, col, val):
        self._filters.append((col, val))
        return self

    def ilike(self, col, pattern):
        self._ilike = (col, pattern)
        return self

    def order(self, col, desc=False):
        self._order = (col, desc)
        return self

    def limit(self, n):
        self._limit = n
        return self

    def execute(self):
        return self._table._run(self)


class FakeTable:
    def __init__(self, name, rows):
        self.name = name
        self.rows = rows

    def insert(self, payload):
        return FakeQuery(self, "insert", payload)

    def update(self, payload):
        return FakeQuery(self, "update", payload)

    def delete(self):
        return FakeQuery(self, "delete")

    def select(self, cols="*", count=None):
        return FakeQuery(self, "select", select=cols, count=count)

    def _matches(self, row, query):
        for col, val in query._filters:
            if row.get(col) != val:
                return False
        if query._ilike:
            col, pattern = query._ilike
            needle = pattern.strip("%").lower()
            if needle not in str(row.get(col, "")).lower():
                return False
        return True

    def _project(self, row, cols):
        # A leading "*" (optionally with embedded relations like
        # "*, recordings(...)") means "the whole row".
        if cols.strip() == "*" or cols.strip().startswith("*"):
            return dict(row)
        keys = [c.strip() for c in cols.split(",")]
        return {k: row.get(k) for k in keys}

    def _run(self, query):
        if query._op == "insert":
            row = dict(query._payload)
            row.setdefault("id", str(uuid.uuid4()))
            self.rows.append(row)
            return FakeResponse(data=[dict(row)])
        if query._op == "update":
            changed = []
            for row in self.rows:
                if self._matches(row, query):
                    row.update(query._payload)
                    changed.append(dict(row))
            return FakeResponse(data=changed)
        if query._op == "delete":
            removed = [r for r in self.rows if self._matches(r, query)]
            self.rows[:] = [r for r in self.rows if not self._matches(r, query)]
            return FakeResponse(data=[dict(r) for r in removed])
        # select
        rows = [dict(r) for r in self.rows if self._matches(r, query)]
        if query._order:
            col, desc = query._order
            rows.sort(key=lambda r: str(r.get(col, "")), reverse=desc)
        if query._limit is not None:
            rows = rows[: query._limit]
        projected = [self._project(r, query._select) for r in rows]
        return FakeResponse(data=projected, count=len(rows))


class FakeStorageBucket:
    def __init__(self):
        self.files: dict[str, bytes] = {}

    def upload(self, path, data, opts=None):
        self.files[path] = data
        return {"path": path}

    def download(self, path):
        return self.files.get(path, b"")


class FakeStorage:
    def __init__(self):
        self.buckets: dict[str, FakeStorageBucket] = {}

    def from_(self, name):
        return self.buckets.setdefault(name, FakeStorageBucket())


class _User:
    def __init__(self, uid, email):
        self.id = uid
        self.email = email


class _Session:
    def __init__(self, access="acc", refresh="ref", expires_at=1_900_000_000):
        self.access_token = access
        self.refresh_token = refresh
        self.expires_at = expires_at


class _AuthResponse:
    def __init__(self, user=None, session=None):
        self.user = user
        self.session = session


class FakeAuth:
    def __init__(self):
        self._user: _User | None = None
        self.signed_out = False
        self.reset_email = None

    def sign_up(self, payload):
        self._user = _User(str(uuid.uuid4()), payload["email"])
        return _AuthResponse(user=self._user, session=_Session())

    def sign_in_with_password(self, payload):
        self._user = _User(str(uuid.uuid4()), payload["email"])
        return _AuthResponse(user=self._user, session=_Session())

    def set_session(self, access, refresh):
        self._user = _User("user-1", "a@b.com")

    def get_user(self):
        return _AuthResponse(user=self._user)

    def refresh_session(self, refresh):
        return _AuthResponse(session=_Session(access="new", refresh="newref"))

    def sign_out(self):
        self.signed_out = True
        self._user = None

    def reset_password_for_email(self, email):
        self.reset_email = email


class FakeClient:
    def __init__(self):
        self.tables: dict[str, list] = {}
        self.storage = FakeStorage()
        self.auth = FakeAuth()

    def table(self, name):
        return FakeTable(name, self.tables.setdefault(name, []))


@pytest.fixture()
def fake_client(monkeypatch):
    client = FakeClient()
    monkeypatch.setattr(store, "get_client", lambda: client)
    monkeypatch.setattr(auth, "get_client", lambda: client)
    return client


def _transcript():
    return Transcript(
        segments=[Segment(0, 2, "Hello team", "Speaker 1"), Segment(2, 4, "Hi", "Speaker 2")],
        language="en",
        duration=4.0,
        stt_provider="gemini",
        stt_model="gemini-test",
        diarized=True,
        warnings=[],
    )


def _notes():
    return Notes(
        title="Sprint sync",
        summary="The team aligned on the sprint.",
        topics=["Sprint"],
        key_points=["Ship the MVP"],
        decisions=["Cut scope"],
        open_questions=[],
        model="gemini-test",
        generated_at="2026-12-30 10:00 UTC",
    )


# ---------------------------------------------------------------------------
# store
# ---------------------------------------------------------------------------
def test_save_list_and_get_note(fake_client):
    result = store.save_note(user_id="u1", transcript=_transcript(), notes=_notes())
    assert result.ok and result.note_id

    listed = store.list_notes("u1")
    assert len(listed) == 1
    assert listed[0]["title"] == "Sprint sync"
    # Listing must not drag the heavy JSONB columns.
    assert "transcript" not in listed[0] and "notes" not in listed[0]

    full = store.get_note("u1", result.note_id)
    assert full is not None
    rebuilt = Transcript.from_dict(full["transcript"])
    assert rebuilt.word_count() == 3
    assert [s.speaker for s in rebuilt.segments] == ["Speaker 1", "Speaker 2"]
    assert Notes.from_dict(full["notes"]).title == "Sprint sync"


def test_notes_are_scoped_per_user(fake_client):
    store.save_note(user_id="u1", transcript=_transcript(), notes=_notes())
    assert store.list_notes("u2") == []
    assert store.get_note("u2", "anything") is None


def test_search_by_title(fake_client):
    store.save_note(user_id="u1", transcript=_transcript(), notes=_notes())
    other = _notes()
    other.title = "Budget review"
    store.save_note(user_id="u1", transcript=_transcript(), notes=other)
    assert len(store.list_notes("u1")) == 2
    hits = store.list_notes("u1", search="budget")
    assert len(hits) == 1 and hits[0]["title"] == "Budget review"


def test_update_and_delete_note(fake_client):
    result = store.save_note(user_id="u1", transcript=_transcript(), notes=_notes())
    assert store.update_note("u1", result.note_id, title="Renamed")
    assert store.get_note("u1", result.note_id)["title"] == "Renamed"
    assert store.delete_note("u1", result.note_id)
    assert store.get_note("u1", result.note_id) is None
    assert store.count_notes("u1") == 0


def test_audio_roundtrip(fake_client, monkeypatch):
    from services.config import Settings
    monkeypatch.setattr(Settings, "load", classmethod(lambda cls: Settings(store_audio=True)))
    result = store.save_note(
        user_id="u1", transcript=_transcript(), notes=_notes(),
        filename="recording.wav", mime="audio/mpeg", audio=b"ID3fakebytes",
    )
    assert result.ok
    rec_id = store.get_note("u1", result.note_id)["recording_id"]
    assert store.download_audio("u1", rec_id) == b"ID3fakebytes"


def test_store_unavailable_without_client(monkeypatch):
    monkeypatch.setattr(store, "get_client", lambda: None)
    result = store.save_note(user_id="u1", transcript=_transcript(), notes=_notes())
    assert not result.ok and result.message == "not-configured"
    assert store.list_notes("u1") == []


# ---------------------------------------------------------------------------
# auth
# ---------------------------------------------------------------------------
def test_sign_in_returns_tokens(fake_client):
    result = auth.sign_in("a@b.com", "pw")
    assert result.ok and result.user and result.tokens
    assert result.tokens.access_token == "acc"


def test_sign_up_and_restore_session(fake_client):
    up = auth.sign_up("a@b.com", "pw")
    assert up.ok and up.tokens
    restored = auth.restore_session(up.tokens)
    assert restored.ok and restored.user.id == "user-1"


def test_password_reset(fake_client):
    result = auth.send_password_reset("a@b.com")
    assert result.ok
    assert fake_client.auth.reset_email == "a@b.com"


def test_auth_unavailable_without_client(monkeypatch):
    monkeypatch.setattr(auth, "get_client", lambda: None)
    assert auth.is_available() is False
    assert not auth.sign_in("a@b.com", "pw").ok

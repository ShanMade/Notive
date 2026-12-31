"""User authentication backed by Supabase Auth.

Pure service layer — **no Streamlit here**. It performs the raw auth operations
and returns plain dataclasses; persisting the session across Streamlit reruns is
the job of :mod:`components.auth` (which owns ``st.session_state``).

When Supabase is not configured every entry point reports "not available" and the
app keeps working in its original single-session mode.
"""

from __future__ import annotations

from dataclasses import dataclass

from .errors import VoiceNoteError
from .supabase_client import get_client

NOT_CONFIGURED = "Accounts are not available: Supabase is not configured."


@dataclass
class SessionTokens:
    access_token: str
    refresh_token: str
    expires_at: int = 0  # unix seconds


@dataclass
class AuthUser:
    id: str
    email: str


@dataclass
class AuthResult:
    ok: bool
    message: str = ""
    user: AuthUser | None = None
    tokens: SessionTokens | None = None
    needs_confirmation: bool = False


def is_available() -> bool:
    """True when Supabase auth can be used."""
    return get_client() is not None


def _user_from(raw) -> AuthUser | None:
    if raw is None:
        return None
    uid = getattr(raw, "id", None)
    if not uid:
        return None
    return AuthUser(id=str(uid), email=str(getattr(raw, "email", "") or ""))


def _tokens_from(session) -> SessionTokens | None:
    if session is None:
        return None
    access = getattr(session, "access_token", None)
    refresh = getattr(session, "refresh_token", None)
    if not access or not refresh:
        return None
    return SessionTokens(
        access_token=str(access),
        refresh_token=str(refresh),
        expires_at=int(getattr(session, "expires_at", 0) or 0),
    )


def sign_up(email: str, password: str) -> AuthResult:
    """Create an account. May require email confirmation before a session exists."""
    client = get_client()
    if client is None:
        return AuthResult(False, NOT_CONFIGURED)
    try:
        response = client.auth.sign_up({"email": email, "password": password})
    except Exception as exc:  # noqa: BLE001 - SDK raises many subclasses
        return AuthResult(False, _friendly(exc))
    user = _user_from(getattr(response, "user", None))
    tokens = _tokens_from(getattr(response, "session", None))
    if tokens and user:
        return AuthResult(True, "Account created.", user=user, tokens=tokens)
    if user:
        return AuthResult(
            True,
            "Account created. Check your inbox to confirm your email, then sign in.",
            user=user,
            needs_confirmation=True,
        )
    return AuthResult(False, "Could not create the account. Try again.")


def sign_in(email: str, password: str) -> AuthResult:
    """Sign in with email + password and return a fresh session."""
    client = get_client()
    if client is None:
        return AuthResult(False, NOT_CONFIGURED)
    try:
        response = client.auth.sign_in_with_password({"email": email, "password": password})
    except Exception as exc:  # noqa: BLE001
        return AuthResult(False, _friendly(exc))
    user = _user_from(getattr(response, "user", None))
    tokens = _tokens_from(getattr(response, "session", None))
    if not user or not tokens:
        return AuthResult(False, "Sign-in did not return a session. Try again.")
    return AuthResult(True, "Signed in.", user=user, tokens=tokens)


def restore_session(tokens: SessionTokens) -> AuthResult:
    """Re-apply a stored session on a fresh client (each Streamlit rerun).

    If the access token has expired but the refresh token is still valid the
    session is transparently refreshed and the new tokens are returned.
    """
    client = get_client()
    if client is None:
        return AuthResult(False, NOT_CONFIGURED)
    try:
        client.auth.set_session(tokens.access_token, tokens.refresh_token)
        response = client.auth.get_user()
        user = _user_from(getattr(response, "user", None))
        if user:
            return AuthResult(True, user=user, tokens=tokens)
    except Exception:  # noqa: BLE001 - fall through to a refresh attempt
        pass

    try:
        refreshed = client.auth.refresh_session(tokens.refresh_token)
        new_tokens = _tokens_from(getattr(refreshed, "session", None))
        response = client.auth.get_user()
        user = _user_from(getattr(response, "user", None))
        if user and new_tokens:
            return AuthResult(True, user=user, tokens=new_tokens)
    except Exception:  # noqa: BLE001
        pass
    return AuthResult(False, "Your session expired. Please sign in again.")


def sign_out() -> None:
    """Clear the current session on the shared client."""
    client = get_client()
    if client is None:
        return
    try:
        client.auth.sign_out()
    except Exception:  # noqa: BLE001 - best effort
        pass


def send_password_reset(email: str) -> AuthResult:
    """Email the user a password-reset link."""
    client = get_client()
    if client is None:
        return AuthResult(False, NOT_CONFIGURED)
    try:
        client.auth.reset_password_for_email(email)
    except Exception as exc:  # noqa: BLE001
        return AuthResult(False, _friendly(exc))
    return AuthResult(True, "If that email is registered, a reset link is on its way.")


def _friendly(exc: Exception) -> str:
    """Turn a Supabase/GoTrue error into a short, safe, user-facing message."""
    text = str(getattr(exc, "message", "") or exc).strip()
    lowered = text.lower()
    if "invalid login" in lowered or "invalid credentials" in lowered:
        return "Incorrect email or password."
    if "already registered" in lowered or "already been registered" in lowered:
        return "An account with that email already exists. Try signing in."
    if "email not confirmed" in lowered:
        return "Confirm your email first — check your inbox for the confirmation link."
    if "rate limit" in lowered or "too many" in lowered:
        return "Too many attempts. Please wait a moment and try again."
    if "password" in lowered and ("short" in lowered or "least" in lowered or "pound" in lowered):
        return "That password is too weak. Use at least 8 characters."
    if "network" in lowered or "fetch" in lowered or "connect" in lowered:
        return "Could not reach the authentication service. Check your connection."
    return text or "Something went wrong. Please try again."


__all__ = [
    "AuthResult",
    "AuthUser",
    "SessionTokens",
    "VoiceNoteError",  # re-exported for callers that catch it uniformly
    "is_available",
    "restore_session",
    "send_password_reset",
    "sign_in",
    "sign_out",
    "sign_up",
]

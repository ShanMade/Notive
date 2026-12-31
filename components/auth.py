"""Authentication UI and session glue (the only Streamlit-aware auth layer).

The raw auth operations live in :mod:`services.auth`; this module owns the
Streamlit session (persisting the Supabase tokens across reruns) and renders the
logged-out landing screen plus the account menu.

Everything here is a no-op when Supabase is not configured, so the original
single-session app is unchanged in that case.
"""

from __future__ import annotations

import streamlit as st

from services import auth as auth_service
from services.auth import AuthUser

_USER_KEY = "auth_user"
_TOKENS_KEY = "auth_tokens"


# ---------------------------------------------------------------------------
# Session lifecycle
# ---------------------------------------------------------------------------
def ensure_session() -> None:
    """Restore a stored Supabase session on each rerun (no network if none)."""
    if not auth_service.is_available():
        return
    if st.session_state.get(_USER_KEY) is not None:
        return
    tokens = st.session_state.get(_TOKENS_KEY)
    if tokens is None:
        return
    result = auth_service.restore_session(tokens)
    if result.ok and result.user:
        st.session_state[_USER_KEY] = result.user
        if result.tokens:
            st.session_state[_TOKENS_KEY] = result.tokens
    else:
        st.session_state[_TOKENS_KEY] = None


def current_user() -> AuthUser | None:
    return st.session_state.get(_USER_KEY)


def is_signed_in() -> bool:
    return current_user() is not None


def _establish(result) -> None:
    st.session_state[_USER_KEY] = result.user
    st.session_state[_TOKENS_KEY] = result.tokens


def logout() -> None:
    """Sign out and clear the workspace so nothing leaks between accounts."""
    auth_service.sign_out()
    st.session_state[_USER_KEY] = None
    st.session_state[_TOKENS_KEY] = None
    for key in (
        "audio_state", "audio_sha", "source_label", "transcript_state",
        "processed_signature", "transcription_error", "notes_state",
        "notes_error", "notes_edit", "saved_note_id",
    ):
        st.session_state[key] = None if key != "notes_edit" else False
    st.session_state.rec_nonce = st.session_state.get("rec_nonce", 0) + 1
    st.rerun()


# ---------------------------------------------------------------------------
# Account menu (shown in the top bar when signed in)
# ---------------------------------------------------------------------------
def user_menu() -> None:
    user = current_user()
    if user is None:
        return
    label = user.email or "Account"
    with st.popover(label, width="content"):
        st.caption("Signed in")
        if st.button("Sign out", width="stretch"):
            logout()


# ---------------------------------------------------------------------------
# Logged-out landing + auth forms
# ---------------------------------------------------------------------------
def render_auth_screen() -> None:
    """Full-screen landing with login / create-account. Caller returns after."""
    _spacer("small")
    _, center, _ = st.columns([1, 1.35, 1])
    with center:
        st.markdown(
            """
<div class="vn-auth-hero">
  <div class="vn-auth-mark">🎙️</div>
  <div class="vn-auth-word">Notive</div>
  <h1>Conversations in. Notes that act, out.</h1>
  <p>Record or upload a meeting, get a speaker-labelled transcript and structured
     notes — summary, decisions and action items — then keep everything in your
     private history. Sign in to continue.</p>
</div>
            """,
            unsafe_allow_html=True,
        )

        with st.container(border=True):
            st.markdown('<span class="vn-cardsig"></span>', unsafe_allow_html=True)
            login_tab, signup_tab = st.tabs(["Sign in", "Create account"])
            with login_tab:
                _login_form()
            with signup_tab:
                _signup_form()

        with st.expander("Forgot your password?"):
            _reset_form()

        st.markdown(
            '<div class="vn-auth-foot">Audio and notes are private to your account. '
            "Speakers are always anonymous clusters, never identified people.</div>",
            unsafe_allow_html=True,
        )


def _login_form() -> None:
    with st.form("login_form", border=False):
        email = st.text_input("Email", key="login_email", placeholder="you@example.com")
        password = st.text_input("Password", type="password", key="login_password")
        submitted = st.form_submit_button("Sign in", type="primary", width="stretch")
    if submitted:
        if not email or not password:
            st.error("Enter your email and password.")
            return
        result = auth_service.sign_in(email.strip(), password)
        if result.ok and result.user and result.tokens:
            _establish(result)
            st.rerun()
        else:
            st.error(result.message or "Could not sign in.")


def _signup_form() -> None:
    with st.form("signup_form", border=False):
        email = st.text_input("Email", key="signup_email", placeholder="you@example.com")
        password = st.text_input("Password", type="password", key="signup_password",
                                 help="At least 8 characters.")
        confirm = st.text_input("Confirm password", type="password", key="signup_confirm")
        agreed = st.checkbox("I understand this is a demo product and audio is sent to "
                             "the configured AI providers for transcription.")
        submitted = st.form_submit_button("Create account", type="primary", width="stretch")
    if submitted:
        if not email or not password:
            st.error("Enter your email and a password.")
            return
        if password != confirm:
            st.error("The passwords don't match.")
            return
        if not agreed:
            st.error("Please confirm you understand how audio is processed.")
            return
        result = auth_service.sign_up(email.strip(), password)
        if result.needs_confirmation:
            st.info(result.message)
        elif result.ok and result.user and result.tokens:
            _establish(result)
            st.rerun()
        else:
            st.error(result.message or "Could not create the account.")


def _reset_form() -> None:
    with st.form("reset_form", border=False):
        email = st.text_input("Account email", key="reset_email")
        submitted = st.form_submit_button("Send reset link", width="stretch")
    if submitted:
        if not email:
            st.error("Enter the email you signed up with.")
            return
        result = auth_service.send_password_reset(email.strip())
        (st.success if result.ok else st.error)(result.message)


def _spacer(size: str = "medium") -> None:
    height = {"small": "1.2rem", "medium": "2.4rem", "large": "4rem"}.get(size, "2.4rem")
    st.markdown(f'<div style="height:{height}"></div>', unsafe_allow_html=True)


__all__ = ["current_user", "ensure_session", "is_signed_in", "logout", "render_auth_screen", "user_menu"]

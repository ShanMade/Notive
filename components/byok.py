"""Bring Your Own Key controls using Streamlit-native widgets."""

from __future__ import annotations

import streamlit as st

from services.config import Settings

_KEY_GEMINI = "byok_gemini_api_key"
_KEY_GROQ = "byok_groq_api_key"


def apply_browser_keys(settings: Settings) -> Settings:
    """Apply keys entered for this browser session to the active settings."""
    gemini_key = str(st.session_state.get(_KEY_GEMINI, "")).strip()
    groq_key = str(st.session_state.get(_KEY_GROQ, "")).strip()
    return settings.with_changes(
        gemini_api_key=gemini_key or settings.gemini_api_key,
        groq_api_key=groq_key or settings.groq_api_key,
    )


def render_key_setup(settings: Settings) -> Settings:
    """Render native password fields and apply keys for the current session."""
    st.markdown("##### API keys")
    st.caption("Enter keys once for this browser session. Values are not shown after saving.")

    gemini_key = st.text_input(
        "Gemini API key",
        type="password",
        key="byok_gemini_input",
        help="Stored only in this Streamlit session and not written to the repository.",
    )
    groq_key = st.text_input(
        "Groq API key",
        type="password",
        key="byok_groq_input",
        help="Stored only in this Streamlit session and not written to the repository.",
    )

    save_col, clear_col = st.columns(2)
    with save_col:
        save = st.button("Save for this session", key="byok_save", width="stretch")
    with clear_col:
        clear = st.button("Remove keys", key="byok_clear", width="stretch")

    if clear:
        st.session_state[_KEY_GEMINI] = ""
        st.session_state[_KEY_GROQ] = ""
        st.session_state["byok_gemini_input"] = ""
        st.session_state["byok_groq_input"] = ""
        st.success("API keys removed.")
        st.rerun()

    if save:
        st.session_state[_KEY_GEMINI] = gemini_key.strip()
        st.session_state[_KEY_GROQ] = groq_key.strip()
        st.success("API keys saved for this browser session.")
        st.rerun()

    configured = []
    if settings.gemini_api_key:
        configured.append("Gemini")
    if settings.groq_api_key:
        configured.append("Groq")
    if configured:
        st.caption(f"Configured: {' + '.join(configured)}")
    else:
        st.warning("Add at least one API key to use transcription and notes.")

    return apply_browser_keys(settings)

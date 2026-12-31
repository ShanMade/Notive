"""Browser-local API key storage for Bring Your Own Key (BYOK)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import streamlit as st
from streamlit.components.v1 import declare_component

from services.config import Settings

_COMPONENT_DIR = Path(__file__).resolve().parent / "byok_component"
_COMPONENT = declare_component("notive_byok", path=str(_COMPONENT_DIR))

_KEY_GEMINI = "byok_gemini_api_key"
_KEY_GROQ = "byok_groq_api_key"
_KEY_SETUP = "byok_setup_needed"


def apply_browser_keys(settings: Settings) -> Settings:
    """Apply keys stored in this Streamlit session to the active settings."""
    gemini_key = str(st.session_state.get(_KEY_GEMINI, "")).strip()
    groq_key = str(st.session_state.get(_KEY_GROQ, "")).strip()
    return settings.with_changes(
        gemini_api_key=gemini_key or settings.gemini_api_key,
        groq_api_key=groq_key or settings.groq_api_key,
    )


def render_key_setup(settings: Settings) -> Settings:
    """Render browser-local key setup and apply the resulting keys."""
    if not st.session_state.get(_KEY_SETUP, True):
        configured = []
        if settings.gemini_api_key:
            configured.append("Gemini")
        if settings.groq_api_key:
            configured.append("Groq")
        label = " + ".join(configured) if configured else "none"
        st.caption(f"API keys: {label}")
        if st.button("Manage API keys", key="byok_manage", width="stretch"):
            st.session_state[_KEY_SETUP] = True
            st.rerun()
        return settings

    payload: Any = _COMPONENT(key="notive_byok_storage")
    if isinstance(payload, dict) and payload:
        gemini_key = str(payload.get("gemini_api_key", "")).strip()
        groq_key = str(payload.get("groq_api_key", "")).strip()
        cleared = bool(payload.get("cleared"))

        st.session_state[_KEY_GEMINI] = "" if cleared else gemini_key
        st.session_state[_KEY_GROQ] = "" if cleared else groq_key
        st.session_state[_KEY_SETUP] = cleared or (not gemini_key and not groq_key)
        st.rerun()

    return settings

"""Headless UI tests for the accounts gate (Streamlit AppTest).

We isolate the app from the real ``.env`` by stubbing ``load_env`` and driving
configuration purely through environment variables, so these run without any
network access or real Supabase project.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture()
def clean_env(monkeypatch):
    """Stop the app auto-loading the repo .env; control config via os.environ."""
    import services.config as cfg
    import services.supabase_client as sc

    monkeypatch.setattr(cfg, "load_env", lambda: None)
    for key in (
        "SUPABASE_URL", "SUPABASE_ANON_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY",
        "GROQ_API_KEY",
    ):
        monkeypatch.delenv(key, raising=False)
    sc.reset_client()
    yield
    sc.reset_client()


def _run() -> AppTest:
    return AppTest.from_file(APP_PATH, default_timeout=30).run()


def _button_labels(at: AppTest) -> list[str]:
    return [b.label for b in at.button]


def test_unconfigured_renders_full_workspace(clean_env):
    at = _run()
    assert not at.exception
    labels = _button_labels(at)
    assert "New session" in labels           # the normal workspace is visible
    assert "Sign in" not in labels           # no auth gate


def test_configured_signed_out_shows_login(clean_env, monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "sb_publishable_test_key")
    at = _run()
    assert not at.exception
    labels = _button_labels(at)
    assert "Sign in" in labels               # login form rendered
    assert "Create account" in labels
    assert "New session" not in labels       # workspace hidden until signed in

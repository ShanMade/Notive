"""Shared Supabase client factory.

Both :mod:`services.auth` and :mod:`services.store` talk to Supabase through a
single cached client built here. When Supabase is not configured the factory
returns ``None`` and callers fall back to the original single-session behaviour
(see :mod:`docs.notive-roadmap`).

Only the **anon/publishable** key is ever used. Row Level Security (see
``supabase/schema.sql``) is what keeps each user's rows private; the
service_role key must never reach the client.
"""

from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING, Any

from .config import Settings

if TYPE_CHECKING:  # pragma: no cover - typing only
    from supabase import Client


def _credentials() -> tuple[str, str] | None:
    """Return ``(url, anon_key)`` from settings/env, or ``None`` if unset."""
    settings = Settings.load()
    if not settings.has_supabase:
        return None
    return settings.supabase_url, settings.supabase_anon_key


def is_configured() -> bool:
    """True when a Supabase project is available for auth + persistence."""
    return _credentials() is not None


@lru_cache(maxsize=1)
def get_client() -> Client | None:
    """A cached Supabase client, or ``None`` when Supabase is not configured."""
    creds = _credentials()
    if creds is None:
        return None
    url, key = creds
    try:
        from supabase import create_client
    except Exception:  # pragma: no cover - dependency is pinned
        return None
    return create_client(url, key)


def reset_client() -> None:
    """Drop the cached client (used by tests and after a settings change)."""
    get_client.cache_clear()


def unwrap(result: Any) -> Any:
    """Return the ``.data`` of a postgrest/supabase response, tolerating dicts."""
    if result is None:
        return None
    if isinstance(result, dict):
        return result.get("data")
    return getattr(result, "data", result)

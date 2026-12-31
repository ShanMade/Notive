# Notive — conversion roadmap

Turning the **VoiceNote** course prototype into **Notive**, a multi-user, commercial
product. Stack: **Streamlit (Community Cloud) + Supabase (free tier) + Gemini/Groq**.
Pure Python; no separate backend server.

## Product decisions (locked)

- **Multi-user with saved history** — accounts + persistent transcripts/notes.
- **No billing yet** — build a great free product first; metering hooks are added so
  paid tiers can come later without a rewrite.
- **Free managed services allowed** — Supabase provides Auth, Postgres, and Storage.

## Guiding principles (inherited from VoiceNote)

1. **Nothing is faked.** Unavailable capability → say so, never imitate it.
2. **Graceful degradation.** If Supabase is not configured the app runs exactly as the
   original single-session tool; configure it and accounts + history light up. This
   keeps the app usable in dev and the test-suite green.
3. **Strict layering.** `app.py` is layout only; `components/` are widgets;
   `services/` hold all logic and never import Streamlit (except the session-aware
   auth glue, which lives in `components/`).

## Architecture additions

```
services/auth.py     Pure Supabase Auth operations (sign up/in/out, session refresh).
services/store.py    Persistence: save / list / get / delete notes & recordings.
components/auth.py   Login / signup / logout UI + st.session_state session handling.
supabase/schema.sql  Tables, Row Level Security, private storage bucket.
```

Data model: `auth.users` (identity) → `recordings` (one per clip, optional audio in
Storage) → `notes` (one per conversation; transcript + notes as JSONB). Every table is
owner-scoped by RLS (`auth.uid() = user_id`); the client only ever holds the anon key.

## Phases

| Phase | Scope | Status |
| --- | --- | --- |
| 1. Foundation | Supabase config, schema + RLS, auth & store service layer, tests | ✅ in progress |
| 2. Accounts UI | Login / signup / logout, session persistence, protected workspace, password reset | ⏳ |
| 3. History & dashboard | Save every run; searchable past-notes list; reopen / rename / delete; audio replay | ⏳ |
| 4. Rebrand → Notive | Name, wordmark, palette, copy, landing page, favicon | ⏳ |
| 5. Hardening | Usage tracking, rate-limit handling, empty/error states, onboarding, a11y | ⏳ |
| 6. Deploy | Push to `ShanMade/Notive`, Streamlit Cloud secrets, README | ⏳ |

## Configuration (new)

| Variable | Meaning |
| --- | --- |
| `SUPABASE_URL` | Project URL, e.g. `https://xxxx.supabase.co` |
| `SUPABASE_ANON_KEY` | Publishable/anon key (safe in the client; RLS protects data) |
| `SUPABASE_STORAGE_BUCKET` | Audio bucket name (default `recordings`) |
| `STORE_AUDIO` | `1` to upload clips to Supabase Storage, `0` to keep them session-only |

The **service_role** key is never used by the app.

"""Saved-notes history: browse, reopen and delete past conversations.

Only meaningful when the user is signed in and Supabase persistence is
available; otherwise it renders nothing.
"""

from __future__ import annotations

import hashlib
import html

import streamlit as st

from services import store
from services.audio import human_duration
from services.pipeline import transcription_signature

from . import auth


def render_history(settings) -> None:
    user = auth.current_user()
    if user is None or not store.is_available():
        return
    rows = store.list_notes(user.id, limit=100)
    if not rows:
        return
    with st.expander(f"Your notes · {len(rows)}", expanded=False):
        for row in rows:
            _render_row(user, row, settings)


def _render_row(user, row: dict, settings) -> None:
    note_id = row.get("id")
    title = row.get("title") or "Untitled note"
    bits = [human_duration(float(row.get("duration") or 0))]
    if row.get("speaker_count"):
        bits.append(f"{row['speaker_count']} speaker(s)")
    if row.get("word_count"):
        bits.append(f"{row['word_count']} words")
    if row.get("created_at"):
        bits.append(str(row["created_at"])[:10])
    meta = " &middot; ".join(html.escape(b) for b in bits)

    left, open_col, del_col = st.columns([7, 1, 1], vertical_alignment="center")
    with left:
        st.markdown(
            f'<div class="vn-hist"><b>{html.escape(title)}</b>'
            f'<span class="vn-hist-meta">{meta}</span></div>',
            unsafe_allow_html=True,
        )
    with open_col:
        if st.button("Open", key=f"open_{note_id}", width="stretch"):
            _open_note(user, note_id, settings)
            st.rerun()
    with del_col:
        if st.button("Delete", key=f"del_{note_id}", width="stretch"):
            store.delete_note(user.id, note_id)
            if st.session_state.get("saved_note_id") == note_id:
                st.session_state.saved_note_id = None
            st.toast("Note deleted")
            st.rerun()


def _open_note(user, note_id: str, settings) -> None:
    full = store.get_note(user.id, note_id)
    if not full:
        st.error("That note could not be opened. It may have been deleted.")
        return

    st.session_state.transcript_state = full.get("transcript")
    st.session_state.notes_state = full.get("notes")
    st.session_state.notes_error = None
    st.session_state.notes_edit = False
    st.session_state.transcription_error = None
    st.session_state.saved_note_id = full.get("id")
    st.session_state.source_label = full.get("title") or "Saved note"

    # Restore the audio clip for replay + exports when it was stored.
    audio = store.download_audio(user.id, full.get("recording_id") or "")
    recording = full.get("recordings") or {}
    if audio:
        mime = recording.get("mime") or "audio/mpeg"
        filename = recording.get("filename") or "recording.mp3"
        duration = float(full.get("duration") or 0)
        st.session_state.audio_state = {
            "data": audio, "mime": mime, "filename": filename, "duration": duration,
        }
        st.session_state.audio_sha = hashlib.sha256(audio).hexdigest()
        payload = None
        from services.audio import AudioPayload
        payload = AudioPayload.from_state(st.session_state.audio_state)
        st.session_state.processed_signature = (
            transcription_signature(payload, settings) if payload else None
        )
    else:
        st.session_state.audio_state = None
        st.session_state.audio_sha = None
        st.session_state.processed_signature = None

    st.toast("Note opened")


__all__ = ["render_history"]

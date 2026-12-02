"""Legacy Streamlit access sessions. Auth tokens are never written by browser JavaScript.

An HttpOnly access cookie issued by the React API may be resumed; otherwise the token
lives only in server-side Streamlit state. Refresh-token rotation belongs to the API.
"""
from __future__ import annotations
import streamlit as st
import auth

COOKIE = "pc_session"
_CHECKED = "_pc_cookie_checked"


def remember(token):
    st.session_state.session_token = token


def forget():
    st.session_state.pop("session_token", None)
    st.session_state.pop("user_id", None)


@st.fragment(run_every=30)
def _check_session():
    token = st.session_state.get("session_token")
    if not token:
        return
    from database import SessionLocal
    with SessionLocal() as db:
        valid = auth.session_user(db, token)
    if valid is None:
        st.session_state.clear()
        st.rerun()


def render():
    _check_session()


def restore(db):
    if st.session_state.get("user_id") or st.session_state.get(_CHECKED):
        return
    st.session_state[_CHECKED] = True
    token = st.context.cookies.get(COOKIE)
    if not token:
        return
    user = auth.session_user(db, token)
    if user:
        import auth_ui
        auth_ui.resume_session(user, token)


def user_agent():
    return str(st.context.headers.get("User-Agent", ""))[:200]

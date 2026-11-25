"""Keep people signed in across refreshes and server restarts.

Streamlit keeps sign-in in the server's memory, tied to one browser connection, so a refresh or
a restart used to sign everyone out. Now a signed-in device also gets a random token in a
cookie. On a new connection the app reads the cookie (`st.context.cookies`) and looks the token
up in `user_sessions`. Only the token's hash is stored, sessions expire after 14 days, and
signing out revokes the session on the server, so a copied or lingering cookie stops working.

Streamlit has no way to set a cookie from Python, so a tiny component writes it from the
browser. JavaScript cannot set HttpOnly, which is the one protection this cookie lacks.
"""
from __future__ import annotations

import time

import streamlit as st

import auth

COOKIE = "pc_session"
_PENDING = "_pc_cookie_pending"
_CHECKED = "_pc_cookie_checked"

_JS = """
export default function(component){
  const {data, setTriggerValue} = component;
  if(!data || !data.nonce) return;
  const secure = location.protocol === 'https:' ? '; Secure' : '';
  const value = data.op === 'set' ? encodeURIComponent(data.value) : '';
  const age = data.op === 'set' ? data.max_age : 0;
  document.cookie = `${data.name}=${value}; Max-Age=${age}; Path=/; SameSite=Lax${secure}`;
  setTriggerValue('done', data.nonce);
}
"""
_CSS = ".pc-cookie{display:none}"
_WRITER = st.components.v2.component("propclue_session_cookie", html="<span class='pc-cookie'></span>",
                                     css=_CSS, js=_JS)


def remember(token: str) -> None:
    """Ask the browser to keep this token. Written on the next render."""
    st.session_state[_PENDING] = {"op": "set", "value": token, "nonce": f"{time.time_ns()}"}


def forget() -> None:
    """Ask the browser to drop the cookie."""
    st.session_state[_PENDING] = {"op": "clear", "value": "", "nonce": f"{time.time_ns()}"}


def _written() -> None:
    result = st.session_state.get("pc-session-cookie")
    pending = st.session_state.get(_PENDING)
    if pending and getattr(result, "done", None) == pending["nonce"]:
        st.session_state.pop(_PENDING, None)


def render() -> None:
    """Call once per run, early, on every page. Writes a pending cookie change, if any."""
    pending = st.session_state.get(_PENDING)
    if not pending:
        return
    st.html("<style>.st-key-pc-cookie-box{position:absolute;width:1px;height:1px;overflow:hidden;"
            "opacity:0;pointer-events:none}</style>")
    with st.container(key="pc-cookie-box", border=False):
        _WRITER(key="pc-session-cookie", height="content", on_done_change=_written,
                data={**pending, "name": COOKIE, "max_age": int(auth.SESSION_LIFETIME.total_seconds())})


def restore(db) -> None:
    """On a new connection, sign the person back in from their cookie. Checked once per connection."""
    if st.session_state.get("user_id") or st.session_state.get(_CHECKED):
        return
    st.session_state[_CHECKED] = True
    try:
        token = st.context.cookies.get(COOKIE)
    except Exception:
        return
    if not isinstance(token, str) or not token:
        return
    user = auth.session_user(db, token)
    if user is None:
        forget()  # expired or signed out elsewhere: tidy the browser too
        return
    import auth_ui
    auth_ui.resume_session(user, token)


def user_agent() -> str:
    try:
        return str(st.context.headers.get("User-Agent", ""))[:200]
    except Exception:
        return ""

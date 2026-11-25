"""Sign-in, sign-up, onboarding and password reset screens.

One narrow, centred column on every screen size, so the same layout works on a phone
and a desktop. The landing page opens these screens by setting ``show_auth`` and
``login-mode`` in session state.
"""
from __future__ import annotations

import os
import time
import uuid
from collections.abc import Callable

import streamlit as st
from sqlalchemy import select

import auth
import auth_design
import session_cookie
from database import Builder, User

VIEW_KEY = "auth_view"
FAILED_SIGNIN_LIMIT = 5
SIGNIN_COOLDOWN_SECONDS = 30
ROLE_ICONS = {"Buyer": ":material/home:", "Builder": ":material/apartment:", "Channel partner": ":material/handshake:"}

AUTH_CSS = """
<style>
.pc-auth-title{margin:0 0 .25rem;font-size:1.5rem;font-weight:700;letter-spacing:-.02em;color:#0c213c}
.pc-auth-sub{margin:0 0 1rem;color:#5b6f80;font-size:.92rem;line-height:1.5}
.st-key-auth-shell [data-testid="stElementToolbar"]{display:none}
.pc-auth-note{text-align:center;color:#7a8a98;font-size:.78rem;line-height:1.5;margin-top:1rem}
.st-key-auth-shell button[kind="tertiary"]{padding:0;min-height:0;color:#0d7d70}
@media(max-width:640px){.pc-auth-title{font-size:1.3rem}}
</style>
"""


def setting(name: str) -> str:
    try:
        value = st.secrets.get(name)
        if value is not None:
            return str(value).strip()
    except Exception:
        pass
    return os.environ.get(name, "").strip()


def _go(view: str) -> None:
    st.session_state[VIEW_KEY] = view
    st.rerun()


def _start_session(db, user: User, keep: bool = True) -> None:
    """Sign in on this connection and, unless the person opted out, keep this device signed in."""
    resume_session(user, None)
    if keep:
        token = auth.start_session(db, user, session_cookie.user_agent())
        st.session_state.session_token = token
        session_cookie.remember(token)


def resume_session(user: User, token: str | None) -> None:
    """Set up the signed-in state, either after a sign-in or from a remembered device."""
    for key in ("signin_failures", "signin_locked_until", "pending_onboarding_user", VIEW_KEY):
        st.session_state.pop(key, None)
    if token:
        st.session_state.session_token = token
    st.session_state.user_id = user.id
    st.session_state.city_filter = user.city
    st.session_state.pop("market_slug", None)  # The header resolves the market from city_filter.
    st.session_state.demo_session = str(uuid.uuid4())
    st.session_state.auth_mode = "password"
    st.session_state.show_auth = False


def _heading(title: str, subtitle: str = "") -> None:
    st.html(f"<p class='pc-auth-title'>{title}</p>" + (f"<p class='pc-auth-sub'>{subtitle}</p>" if subtitle else ""))


def _sign_in(db) -> None:
    _heading("Sign in", "Welcome back. Pick up your research where you left it.")
    locked_until = st.session_state.get("signin_locked_until", 0)
    wait = int(locked_until - time.time())
    with st.form("signin-form", border=False):
        email = st.text_input("Email", placeholder="you@gmail.com", autocomplete="email")
        password = st.text_input("Password", type="password", autocomplete="current-password")
        keep = st.checkbox("Keep me signed in on this device", value=True,
                           help="For 14 days. Untick this on a shared computer.")
        submitted = st.form_submit_button("Sign in", type="primary", width="stretch")
    if submitted and wait > 0:
        st.error(f"Too many attempts. Try again in {wait} seconds.")
    elif submitted:
        try:
            user = auth.authenticate(db, email, password)
        except auth.AuthError as exc:
            failures = st.session_state.get("signin_failures", 0) + 1
            st.session_state.signin_failures = failures
            if failures >= FAILED_SIGNIN_LIMIT:
                st.session_state.signin_locked_until = time.time() + SIGNIN_COOLDOWN_SECONDS
                st.session_state.signin_failures = 0
            st.error(str(exc))
        else:
            _start_session(db, user, keep)
            st.rerun()
    if st.button("Forgot password?", key="auth-forgot", type="tertiary"):
        _go("forgot")
    st.divider()
    with st.container(horizontal=True, horizontal_alignment="center", vertical_alignment="center", gap="small", width="stretch"):
        st.caption("New to PropClue?", width="content")
        if st.button("Create an account", key="auth-to-signup", type="tertiary", width="content"):
            _go("signup")


def _sign_up(db) -> None:
    _heading("Create your account", "Save areas, compare them and keep your shortlist in one place.")
    role_label = st.segmented_control("I am a", list(auth.SIGNUP_ROLES), default="Buyer", key="signup-role",
                                      format_func=lambda label: f"{ROLE_ICONS[label]} {label}", width="stretch")
    role_label = role_label or "Buyer"
    builders = db.scalars(select(Builder).order_by(Builder.name)).all()
    with st.form("signup-form", border=False):
        name = st.text_input("Full name", autocomplete="name")
        email = st.text_input("Email", placeholder="you@gmail.com", autocomplete="email",
                              help="Your own inbox. Favourites, saved areas and recent searches stay with this account.")
        password = st.text_input("Password", type="password", autocomplete="new-password",
                                 placeholder=f"At least {auth.MIN_PASSWORD_LENGTH} characters")
        builder_id = None
        partner_company = ""
        if role_label in {"Builder", "Channel partner"}:
            label = "Your company" if role_label == "Builder" else "Builder you work with"
            options = {f"{b.name} · {b.city}": b.id for b in builders}
            choice = st.selectbox(label, list(options), index=None, placeholder="Choose a builder")
            builder_id = options.get(choice) if choice else None
            if role_label == "Channel partner":
                partner_company = st.text_input("Your firm's name (optional)", max_chars=120)
        submitted = st.form_submit_button("Create account", type="primary", width="stretch")
    if submitted:
        try:
            user = auth.create_account(db, auth.SignupDetails(role_label, name, email, password, builder_id, partner_company))
        except auth.AuthError as exc:
            st.error(str(exc))
        else:
            st.session_state.pending_onboarding_user = user.id
            _go("onboarding")
    st.divider()
    with st.container(horizontal=True, horizontal_alignment="center", vertical_alignment="center", gap="small", width="stretch"):
        st.caption("Already have an account?", width="content")
        if st.button("Sign in", key="auth-to-signin", type="tertiary", width="content"):
            _go("signin")


def _onboarding(db, market_options: list[str]) -> None:
    user = db.get(User, st.session_state.get("pending_onboarding_user"))
    if not user:
        _go("signin")
    first_name = user.name.split()[0] if user.name else "there"
    _heading(f"Welcome, {first_name}", "Two quick choices and you're in. You can change both later.")
    with st.form("onboarding-form", border=False):
        if user.role == "buyer":
            options = market_options or ["Bengaluru"]
            default = options.index("Bengaluru") if "Bengaluru" in options else 0
            city = st.selectbox("Where are you looking?", options, index=default)
        else:
            city = user.city
            st.text_input("Market", value=city, disabled=True, help="Set by your builder company.")
        analytics = st.checkbox("Use my activity to improve PropClue", value=False,
                                help="We record which areas and projects you open. You can turn this off in Privacy at any time.")
        submitted = st.form_submit_button("Start exploring", type="primary", width="stretch")
    if submitted:
        auth.record_onboarding(db, user, city, analytics)
        _start_session(db, user)
        st.rerun()


def _forgot(db) -> None:
    _heading("Reset your password", "Enter the email you signed up with. We'll send you a link to set a new password.")
    with st.form("forgot-form", border=False):
        email = st.text_input("Email", placeholder="you@gmail.com", autocomplete="email")
        submitted = st.form_submit_button("Send reset link", type="primary", width="stretch")
    if submitted:
        token = auth.start_password_reset(db, email)
        if token:
            # No email provider is connected yet. Log the link for whoever runs the server.
            print(f"[PropClue] Password reset link: ?reset={token}", flush=True)
            if setting("PROPCLUE_SHOW_RESET_LINKS") == "1":
                st.session_state.dev_reset_token = token
        _go("forgot_sent")
    if st.button("Back to sign in", key="auth-forgot-back", type="tertiary", icon=":material/arrow_back:"):
        _go("signin")


def _forgot_sent() -> None:
    _heading("Check your inbox", "If that email has a PropClue account, a reset link is on its way. "
             "It works for 30 minutes. Check your spam folder if you don't see it.")
    token = st.session_state.pop("dev_reset_token", None)
    if token:
        st.caption("Local testing: email isn't connected, so here is the link.")
        st.link_button("Open reset link", f"?reset={token}", width="stretch")
    if st.button("Back to sign in", key="auth-sent-back", type="tertiary", icon=":material/arrow_back:"):
        _go("signin")


def _reset(db, token: str) -> None:
    if not auth.reset_token_is_valid(db, token):
        _heading("This link has expired", "Reset links work once, for 30 minutes. Request a new one.")
        if st.button("Request a new link", type="primary", width="stretch"):
            st.query_params.clear()
            _go("forgot")
        return
    _heading("Set a new password", f"Use at least {auth.MIN_PASSWORD_LENGTH} characters.")
    with st.form("reset-form", border=False):
        password = st.text_input("New password", type="password", autocomplete="new-password")
        confirm = st.text_input("Confirm new password", type="password", autocomplete="new-password")
        submitted = st.form_submit_button("Save password and sign in", type="primary", width="stretch")
    if submitted:
        if password != confirm:
            st.error("The two passwords don't match.")
            return
        try:
            user = auth.complete_password_reset(db, token, password)
        except auth.AuthError as exc:
            st.error(str(exc))
            return
        st.query_params.clear()
        _start_session(db, user)
        st.rerun()


def render_auth(db, market_options: list[str], on_home: Callable[[], None]) -> None:
    """Draw whichever account screen is active."""
    requested = st.session_state.pop("login-mode", None)
    if requested:
        st.session_state[VIEW_KEY] = "signup" if requested == "Create account" else "signin"
    view = st.session_state.get(VIEW_KEY, "signin")
    reset_token = st.query_params.get("reset", "")

    st.html(AUTH_CSS)
    auth_design.render_styles()
    with st.container(key="auth-page", horizontal=True, horizontal_alignment="center"), \
            st.container(key="auth-shell", width=480):
        with st.container(horizontal=True, vertical_alignment="center", horizontal_alignment="distribute"):
            auth_design.render_brand()
            if not reset_token and view != "onboarding":
                if st.button("Home", icon=":material/home:", key="auth-home", type="tertiary"):
                    on_home()
        with st.container(key="auth-card"):
            if reset_token:
                _reset(db, reset_token)
            elif view == "signup":
                _sign_up(db)
            elif view == "onboarding":
                _onboarding(db, market_options)
            elif view == "forgot":
                _forgot(db)
            elif view == "forgot_sent":
                _forgot_sent()
            else:
                _sign_in(db)
        st.html("<p class='pc-auth-note'>PropClue helps you research. Confirm prices, approvals and legal status "
                "with the builder and the issuing authority before you decide.</p>")

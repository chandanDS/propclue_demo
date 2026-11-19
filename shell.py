"""The signed-in app shell: page chrome and the header shared by every page.

The header follows the earlier PropClue React navbar: a light bar with the logo and
"Propclue" wordmark, bold navigation links with an underline on the active page, a city
switcher, and the account menu at the top right.
"""
from __future__ import annotations

import html
from collections.abc import Callable

import streamlit as st

LOGO = "assets/propclue-logo.png"

# Applied on every screen, signed in or not. Removes Streamlit's empty top band.
BASE_CSS = """
<style>
header[data-testid="stHeader"]{background:transparent;height:0;min-height:0}
header[data-testid="stHeader"] [data-testid="stToolbar"]{background:transparent;min-height:0;height:0;padding:0}
/* Loader: Streamlit shows its status widget while a rerun is running. Turn that into a visible
   progress bar under the header and a small pill, since the toolbar itself is hidden. */
[data-testid="stStatusWidget"]{position:fixed!important;top:72px;right:16px;z-index:100001;background:#fff;border:1px solid #e1e8ec;
  border-radius:999px;padding:.15rem .7rem;box-shadow:0 6px 18px rgba(12,33,60,.14)}
[data-testid="stStatusWidget"] *{font-size:12px!important}
.stApp:has([data-testid="stStatusWidget"])::before{content:"";position:fixed;top:0;left:0;height:3px;width:35%;z-index:100002;
  background:linear-gradient(90deg,transparent,#1D9E75,transparent);animation:pc-loading 1s ease-in-out infinite}
@keyframes pc-loading{0%{left:-35%}100%{left:100%}}
.stMainBlockContainer,.block-container{padding-top:1rem!important;padding-bottom:3rem}
/* Landing page: let each section's background run edge to edge. The content inside keeps its own max widths. */
.stMainBlockContainer:has(.st-key-public-landing){max-width:none!important;padding-left:0!important;padding-right:0!important}
.st-key-public-landing{max-width:none!important}
.st-key-public-landing .st-key-landing-nav{width:calc(100% - 48px)!important;max-width:1232px;margin-left:auto;margin-right:auto}
</style>
"""

APP_CSS = """
<style>
.stMainBlockContainer,.block-container{padding-top:76px!important;max-width:1440px}
.st-key-pc-header{position:fixed;top:0;left:0;right:0;width:100vw!important;z-index:99990;min-height:64px;
  padding:.55rem max(1.5rem,calc((100vw - 1440px)/2 + 1.5rem));background:rgba(255,255,255,.86);
  backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);border-bottom:1px solid #f1f3f5}
section[data-testid="stSidebar"]{top:64px!important;height:calc(100dvh - 64px)!important}
header[data-testid="stHeader"]{overflow:visible}
[data-testid="stSidebarHeader"]{height:.5rem;min-height:0;padding:0}
[data-testid="stSidebarUserContent"]{padding-top:.5rem}
[data-testid="stSidebarCollapseButton"]{position:absolute;top:.4rem;right:.5rem;z-index:2}
[data-testid="stExpandSidebarButton"]{position:fixed;top:76px;left:12px;z-index:99991;background:#fff;
  border:1px solid #e5e7eb;border-radius:12px;box-shadow:0 4px 14px #0c213c14;width:auto;padding:0 .6rem;gap:.3rem}
[data-testid="stExpandSidebarButton"]::after{content:"Filters";font-size:13px;font-weight:700;color:#1f2937}
.st-key-pc-nav a>span:first-child:not(:last-child){display:none}
.st-key-pc-nav a{gap:0!important}
.pc-side-title{font-size:11px;font-weight:900;letter-spacing:.12em;text-transform:uppercase;color:#1D9E75;margin:.35rem 0 .1rem}
.pc-side-title span{margin-left:.4rem;font-size:11px;font-weight:600;letter-spacing:0;text-transform:none;color:#9ca3af}
.st-key-pc-brand{position:relative;cursor:pointer}
.st-key-pc-home{position:absolute!important;inset:0;z-index:2;margin:0!important}
.st-key-pc-home button{width:100%;height:100%;min-height:0;opacity:0;cursor:pointer}
.st-key-pc-brand img{height:32px;width:auto;filter:contrast(1.25) saturate(1.5)}
.pc-wordmark{font-size:1.25rem;font-weight:600;letter-spacing:-.02em;color:#111827;white-space:nowrap;line-height:1}
.pc-wordmark b{font-weight:600;color:#1D9E75}
.st-key-pc-nav{gap:2rem!important}
.st-key-pc-nav a{padding:.35rem 0!important;border-radius:0!important;background:none!important;position:relative}
.st-key-pc-nav a p{font-size:13px!important;font-weight:700!important;letter-spacing:-.01em;color:#9ca3af!important}
.st-key-pc-nav a:hover p{color:#111827!important}
[class*="st-key-pc-nav-on"] a p,[class*="st-key-pc-nav-on"] a:hover p{color:#1D9E75!important}
[class*="st-key-pc-nav-on"] a::after{content:"";position:absolute;left:0;right:0;bottom:0;height:2px;border-radius:2px;background:#1D9E75}
.st-key-pc-market [data-baseweb="select"]>div{min-height:36px;border-radius:12px;background:#f9fafb;font-size:13px;font-weight:600}
.st-key-pc-bell button{border-radius:14px;min-height:40px;padding:.25rem .6rem;background:#f9fafb;border-color:#f1f3f5}
.st-key-pc-bell button p{font-size:12px;font-weight:800}
[class*="st-key-pc-bell-on"] .st-key-pc-bell button{background:#fff7ed;border-color:#fed7aa}
[class*="st-key-pc-bell-on"] .st-key-pc-bell button p{color:#c2410c}
.st-key-pc-bell button [data-testid="stIconMaterial"]{color:#334155}
[class*="st-key-pc-bell-on"] .st-key-pc-bell button [data-testid="stIconMaterial"]{color:#c2410c}
.st-key-pc-bell button svg[data-testid="stPopoverIcon"],.st-key-pc-bell [data-testid="stExpanderToggleIcon"]{display:none}
.pc-note{display:flex;gap:.55rem;padding:.55rem .2rem;border-bottom:1px solid #f0f2f4;max-width:340px}
.pc-note b{font-size:13px;color:#0c213c}.pc-note p{margin:.1rem 0;font-size:12.5px;color:#4b5a63;line-height:1.4}
.pc-note small{font-size:11px;color:#8a949b}
.pc-note-dot{flex-shrink:0;width:8px;height:8px;margin-top:.35rem;border-radius:50%;background:#ea580c}
.pc-note:not(.unread){padding-left:1.1rem}
.st-key-pc-profile button{border-radius:14px;min-height:40px;padding:.25rem .75rem;background:#f9fafb;border-color:#f1f3f5}
.st-key-pc-profile button p{font-size:13px;font-weight:700;color:#1f2937}
.pc-menu-who{display:flex;align-items:center;gap:.7rem;padding:.2rem 0 .6rem}
.pc-menu-avatar{display:flex;align-items:center;justify-content:center;width:40px;height:40px;border-radius:50%;
  background:#e6f6f1;color:#1D9E75;font-weight:800;font-size:.9rem;flex-shrink:0}
.pc-menu-who strong{display:block;font-size:.92rem;color:#111827}
.pc-menu-who span{display:block;font-size:.78rem;color:#6b7280;overflow:hidden;text-overflow:ellipsis}
.pc-persona{display:inline-flex;align-items:center;gap:.35rem;font-size:10px;font-weight:900;letter-spacing:.12em;
  text-transform:uppercase;color:#1D9E75;margin-top:.15rem}
.pc-persona::before{content:"";width:6px;height:6px;border-radius:50%;background:#1D9E75}
.st-key-catalog-recent button{min-height:30px;padding:.15rem .7rem;border-radius:999px;font-size:12px;background:#f9fafb;border-color:#eef0f3}
.st-key-catalog-recent button p{font-size:12px}
.st-key-catalog-property-detail button[kind="tertiary"]{color:#e11d48;min-height:32px}
.st-key-catalog-property-detail button[kind="tertiary"] span{font-size:1.35rem}
.st-key-catalog-quick-filters>div{flex:1 1 150px;min-width:140px}
.st-key-catalog-quick-filters label p{font-size:12px;font-weight:600;color:#5b6872}
.st-key-catalog-more{flex:0 0 auto!important;min-width:0!important}
.st-key-catalog-result-bar{margin:.25rem 0 .1rem}
[class*="st-key-catalog-card-"] button[kind="tertiary"]{min-height:28px;padding:0 .2rem}
[class*="st-key-catalog-card-"] [class*="st-key-compare-card"] button [data-testid="stIconMaterial"]{color:inherit}
.st-key-pd-tabs-row{margin:.25rem 0 .5rem}
.st-key-pd-tabs-row [data-testid="stButtonGroup"] button{border-radius:10px!important;font-weight:600}
.st-key-pd-tabs-row [data-testid="stButtonGroup"] button[aria-checked="true"],
.st-key-pd-tabs-row [data-testid="stButtonGroup"] button[kind*="Active"]{background:#1D9E75!important;border-color:#1D9E75!important;color:#fff!important}
.st-key-pd-tabs-row [data-testid="stButtonGroup"] button[aria-checked="true"] *,
.st-key-pd-tabs-row [data-testid="stButtonGroup"] button[kind*="Active"] *{color:#fff!important}
.pc-card-price{font-size:1.05rem;font-weight:800;color:#0c213c;letter-spacing:-.01em}.pc-card-price.muted{font-size:.9rem;font-weight:600;color:#8a949b}
.pc-facts{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.1rem 1.5rem;margin:.5rem 0 1rem}
.pc-fact{display:flex;justify-content:space-between;gap:1rem;padding:.55rem 0;border-bottom:1px solid #eef1f3;font-size:.9rem}
.pc-fact span{color:#5b6872}.pc-fact b i{font-style:normal;font-size:10px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;color:#b45309;background:#fef3c7;border-radius:5px;padding:.05rem .3rem;margin-left:.4rem}.pc-fact b{text-align:right;overflow-wrap:anywhere}.pc-fact b.muted{color:#9aa4ab;font-weight:500}
@media(max-width:720px){.pc-facts{grid-template-columns:1fr}}
.pc-page-title{margin:0 0 .6rem}.pc-page-title h1{font-size:1.6rem;font-weight:800;letter-spacing:-.03em;color:#0c213c;margin:0;padding:0}
.pc-page-title p{margin:.25rem 0 0;color:#6b7280;font-size:.92rem}
@media (max-width:720px){
  .stMainBlockContainer,.block-container{padding-top:98px!important;padding-left:.75rem!important;padding-right:.75rem!important}
  .st-key-pc-header{padding:.45rem .75rem .25rem;gap:.15rem .5rem!important;min-height:0}
  .st-key-pc-header>[data-testid="stLayoutWrapper"]:has(>.st-key-pc-brand){order:1}
  .st-key-pc-header>[data-testid="stLayoutWrapper"]:has(>.st-key-pc-tools){order:2;flex:1 1 0;min-width:0}
  .st-key-pc-header>[data-testid="stLayoutWrapper"]:has(>.st-key-pc-nav){order:3;flex:1 0 100%;width:100%}
  .st-key-pc-nav{width:100%!important;justify-content:space-around;gap:.5rem!important;border-top:1px solid #f1f3f5;padding-top:.15rem}
  .st-key-pc-tools{flex-wrap:nowrap!important}
  .st-key-pc-market{width:124px!important}
  .st-key-pc-profile button{padding:.25rem .5rem}.st-key-pc-profile button p{display:none}
  .pc-wordmark{font-size:1.1rem}
  .pc-page-title h1{font-size:1.3rem}
  section[data-testid="stSidebar"]{top:100px!important;height:calc(100dvh - 100px)!important}
  [data-testid="stExpandSidebarButton"]{top:auto;bottom:16px;left:50%;transform:translateX(-50%);
    border-radius:999px;padding:.35rem 1rem;box-shadow:0 8px 24px #0c213c33}
}
[data-testid="stElementToolbar"]:has(+ * img),.st-key-pc-brand [data-testid="stElementToolbar"],.st-key-auth-shell [data-testid="stElementToolbar"]{display:none}
</style>
"""

PERSONA_LABELS = {"buyer": "Buyer", "builder": "Builder", "channel_partner": "Channel partner", "admin": "Admin"}


def apply_base_css() -> None:
    st.html(BASE_CSS)


def page_title(title: str, subtitle: str = "") -> None:
    st.html(f"<div class='pc-page-title'><h1>{html.escape(title)}</h1>"
            + (f"<p>{html.escape(subtitle)}</p>" if subtitle else "") + "</div>")


def _initials(name: str) -> str:
    return "".join(part[0] for part in name.split()[:2]).upper() or "U"


def _notification_menu(notes: dict, pages: dict) -> None:
    """The bell. `notes` has unread (int), items (title, body, age, unread, page) and on_read (callable)."""
    unread = int(notes.get("unread") or 0)
    label = str(unread if unread < 10 else "9+") if unread else "\u200b"
    with st.container(key=f"pc-bell-{'on' if unread else 'off'}", width="content"):
        with st.popover(label, icon=":material/notifications:", key="pc-bell", help="Notifications"):
            with st.container(horizontal=True, vertical_alignment="center"):
                st.markdown("**Notifications**")
                st.space("stretch")
                if unread and st.button("Mark all as read", key="pc-bell-read", type="tertiary"):
                    notes["on_read"]()
                    st.rerun()
            items = notes.get("items") or []
            if not items:
                st.caption("Nothing yet. Updates on your enquiries, site visits and campaigns show up here.")
            for title, body, age, is_unread, page in items:
                dot = "<i class='pc-note-dot'></i>" if is_unread else ""
                st.html(f"<div class='pc-note{' unread' if is_unread else ''}'>{dot}<div><b>{html.escape(title)}</b>"
                        f"<p>{html.escape(body)}</p><small>{html.escape(age)}</small></div></div>")
                if page in pages:
                    st.page_link(pages[page], label="Open", icon=":material/arrow_forward:")


def render_header(user, nav: list[tuple[st.Page, str]], menu: list[tuple[st.Page, str, str]],
                  market_selector: Callable[[], str], on_sign_out: Callable[[], None], current_path: str = "",
                  on_home: Callable[[], None] | None = None, notifications: dict | None = None) -> str:
    """Draw the header and return the selected city."""
    st.html(APP_CSS)
    with st.container(key="pc-header", horizontal=True, vertical_alignment="center", gap="large"):
        with st.container(key="pc-brand", horizontal=True, vertical_alignment="center", gap="small", width="content"):
            st.image(LOGO, width=32)
            st.html("<span class='pc-wordmark'>Prop<b>clue</b></span>", width="content")
            # An invisible button stretched over the logo and wordmark, so the whole brand is one link home.
            if on_home and st.button("Go to the PropClue home page", key="pc-home", type="tertiary"):
                on_home()
        with st.container(key="pc-nav", horizontal=True, vertical_alignment="center", width="content"):
            for index, (page, label) in enumerate(nav):
                state = "on" if page.url_path == current_path else "off"
                with st.container(key=f"pc-nav-{state}-{index}", width="content"):
                    st.page_link(page, label=label)
        with st.container(key="pc-tools", horizontal=True, horizontal_alignment="right",
                          vertical_alignment="center", gap="small"):
            with st.container(key="pc-market", width=170):
                city = market_selector()
            if notifications is not None:
                _notification_menu(notifications, {p.url_path: p for p, *_ in [*nav, *menu]})
            first_name = user.name.split()[0] if user.name else "Account"
            with st.popover(first_name, icon=":material/account_circle:", key="pc-profile"):
                persona = PERSONA_LABELS.get(user.role, "Member")
                st.html(f"<div class='pc-menu-who'><div class='pc-menu-avatar'>{html.escape(_initials(user.name))}</div>"
                        f"<div><strong>{html.escape(user.name)}</strong><span>{html.escape(user.email)}</span>"
                        f"<div class='pc-persona'>{persona}</div></div></div>")
                for page, label, icon in menu:
                    st.page_link(page, label=label, icon=icon, width="stretch")
                st.divider()
                if st.button("Sign out", icon=":material/logout:", key="pc-sign-out", type="tertiary"):
                    on_sign_out()
    return city

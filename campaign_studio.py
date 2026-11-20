"""The builder's Campaigns page: a simulation of making social media content for a project and
pushing it through each platform's pipeline. Nothing is posted anywhere.
"""
from __future__ import annotations

import hashlib
import html
import json
from datetime import datetime, timedelta

import pandas as pd
import streamlit as st
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

import enquiries as enq
from database import AuditLog, Base, Builder, User
from gallery import project_photos

# One campaign day passes every minute on the demo clock, so a two-week campaign plays out in 14 minutes.
DEMO_DAY_SECONDS = 60
REFRESH_SECONDS = 3


class SocialCampaign(Base):
    __tablename__ = "social_campaigns"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    builder_id: Mapped[int] = mapped_column(ForeignKey("builders.id"), index=True)
    listing_id: Mapped[int] = mapped_column(Integer)
    project_name: Mapped[str] = mapped_column(String(200))
    goal: Mapped[str] = mapped_column(String(40))
    tone: Mapped[str] = mapped_column(String(40))
    platforms_json: Mapped[str] = mapped_column(Text)
    posts_json: Mapped[str] = mapped_column(Text, default="{}")
    photos_json: Mapped[str] = mapped_column(Text, default="{}")
    budget_per_day: Mapped[int] = mapped_column(Integer)
    days: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="Draft")  # Draft, Live, Paused, Completed
    live_seconds: Mapped[int] = mapped_column(Integer, default=0)  # time live before the current run
    resumed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

PLATFORMS = {
    "Instagram": {"colour": "#d62976", "format": "Square post and Reel", "handle": "@", "limit": 2200},
    "Facebook": {"colour": "#1877f2", "format": "Feed post with lead form", "handle": "", "limit": 600},
    "LinkedIn": {"colour": "#0a66c2", "format": "Company page post", "handle": "", "limit": 700},
    "YouTube Shorts": {"colour": "#ff0000", "format": "30 second walkthrough", "handle": "", "limit": 100},
    "X": {"colour": "#111111", "format": "Post with image", "handle": "@", "limit": 280},
    "WhatsApp channel": {"colour": "#25d366", "format": "Channel update", "handle": "", "limit": 700},
}
GOALS = {"Site visits": "Book your site visit", "Enquiries": "Send an enquiry", "Launch buzz": "Register your interest"}
TONES = ["Warm and family-first", "Premium", "Straight to the facts"]
STAGES = ["Content ready", "Brand and RERA check", "Scheduled", "Publishing", "Live"]

CSS = """<style>
.cs-studio{display:grid;gap:.45rem;margin:.4rem 0 1rem}
.cs-task{display:flex;align-items:center;gap:.55rem;font-size:13px;color:#334155;opacity:0;animation:cs-in .35s ease forwards}
.cs-task i{width:18px;height:18px;border-radius:50%;background:#e7f7f0;color:#0f7a5c;display:grid;place-items:center;font-style:normal;font-size:11px;font-weight:900}
@keyframes cs-in{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:none}}
.cs-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:.9rem}
.cs-post{background:#fff;border:1px solid #e6eaee;border-radius:14px;overflow:hidden;box-shadow:0 1px 3px rgba(12,33,60,.06);opacity:0;animation:cs-in .4s ease forwards}
.cs-post header{display:flex;align-items:center;gap:.5rem;padding:.55rem .7rem;font-size:12.5px;font-weight:800}
.cs-post header b{width:26px;height:26px;border-radius:50%;display:grid;place-items:center;color:#fff;font-size:11px}
.cs-post header small{display:block;font-weight:600;color:#8a949b;font-size:11px}
.cs-post .ph{position:relative;aspect-ratio:1/1;background:#e9eef2 center/cover no-repeat}
.cs-post .ph span{position:absolute;left:.6rem;bottom:.6rem;right:.6rem;background:rgba(12,33,60,.82);color:#fff;font-weight:800;font-size:13px;padding:.45rem .6rem;border-radius:8px;line-height:1.3}
.cs-post .ph em{position:absolute;top:.5rem;right:.5rem;font-style:normal;font-size:10px;font-weight:800;background:#fff;color:#0c213c;border-radius:6px;padding:.1rem .4rem}
.cs-post p{margin:0;padding:.6rem .7rem .2rem;font-size:12.5px;line-height:1.45;color:#18232b;white-space:pre-line}
.cs-post .cta{margin:.4rem .7rem .7rem;text-align:center;font-size:12px;font-weight:800;border-radius:8px;padding:.35rem;color:#fff}
.cs-pipe{display:grid;gap:.55rem}
.cs-row{display:grid;grid-template-columns:150px 1fr;align-items:center;gap:.8rem;font-size:13px}
.cs-row .nm{font-weight:800;display:flex;align-items:center;gap:.4rem}.cs-row .nm i{width:10px;height:10px;border-radius:50%}
.cs-stages{display:grid;grid-template-columns:repeat(5,1fr);gap:4px}
.cs-st{position:relative;height:30px;border-radius:7px;background:#eef2f4;overflow:hidden;font-size:10.5px;font-weight:700;color:#64748b;display:grid;place-items:center;text-align:center;line-height:1.1;padding:0 .2rem}
.cs-st::before{content:"";position:absolute;inset:0;width:0;background:var(--c);animation:cs-fill .5s ease forwards;animation-delay:inherit}
.cs-st span{position:relative;z-index:1;opacity:.75;animation:cs-txt .2s ease forwards;animation-delay:inherit}
@keyframes cs-fill{to{width:100%}}
@keyframes cs-txt{to{color:#fff;opacity:1}}
.cs-live{font-size:11px;font-weight:800;color:#047857}
@media(max-width:640px){.cs-row{grid-template-columns:1fr}.cs-st{font-size:9px}}
</style>"""


def _seed(*parts) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def _price(row: dict) -> str:
    low = row.get("price_min")
    if low is None or pd.isna(low):
        return "Price on request"
    return f"From ₹{low / 1e7:.2f} Cr" if low >= 1e7 else f"From ₹{low / 1e5:.0f} L"


def draft_posts(row: dict, platforms: list[str], goal: str, tone: str) -> dict[str, str]:
    """Template captions per platform, written from the project's own facts."""
    name, area = str(row["project_name"]), str(row.get("locality_slug") or "").replace("-", " ").title()
    builder = str(row.get("builder_name") or "")
    price, cta = _price(row), GOALS[goal]
    status = str(row.get("construction_status") or "").replace("_", " ")
    rera = str(row.get("rera_number") or "").strip()
    rera_line = f"RERA: {rera}" if rera and "demo" not in rera.casefold() else "RERA number on request"
    opener = {"Warm and family-first": f"A home your family will grow into, in {area}.",
              "Premium": f"{name}. Considered design in the heart of {area}.",
              "Straight to the facts": f"{name}, {area}. {status.capitalize()}."}[tone]
    tag = "#" + "".join(w.capitalize() for w in name.split()[:3] if w.isalnum())
    area_tag = "#" + area.replace(" ", "") + "Homes"
    posts = {}
    for platform in platforms:
        if platform == "X":
            text = f"{opener} {price}. {cta} on PropClue. {tag}"
        elif platform == "LinkedIn":
            text = (f"{opener}\n\n{builder} presents {name}: {status} homes in {area}, {price.lower()}.\n\n"
                    f"{cta} and see verified area data on PropClue.\n{rera_line}")
        elif platform == "YouTube Shorts":
            text = f"{name} in 30 seconds: {opener} {price}. {cta}."
        elif platform == "WhatsApp channel":
            text = f"New on PropClue: {name}, {area}.\n{price}. {status.capitalize()}.\n{cta}: reply VISIT.\n{rera_line}"
        else:
            text = (f"{opener}\n\n{price} · {status.capitalize()}\n{cta} today.\n\n"
                    f"{tag} {area_tag} #PropClue\n{rera_line}")
        posts[platform] = text[:PLATFORMS[platform]["limit"]]
    return posts


def _post_card(platform: str, text: str, photo: str, headline: str, cta: str, handle: str, delay: float) -> str:
    colour = PLATFORMS[platform]["colour"]
    return (f"<article class='cs-post' style='animation-delay:{delay:.2f}s'>"
            f"<header><b style='background:{colour}'>{html.escape(platform[0])}</b><div>{html.escape(handle)}"
            f"<small>{html.escape(platform)} · {html.escape(PLATFORMS[platform]['format'])}</small></div></header>"
            f"<div class='ph' style=\"background-image:url('{html.escape(photo, quote=True)}')\"><em>Sponsored</em>"
            f"<span>{html.escape(headline)}</span></div>"
            f"<p>{html.escape(text)}</p><div class='cta' style='background:{colour}'>{html.escape(cta)}</div></article>")


def _pipeline(platforms: list[str]) -> str:
    rows = []
    for p_index, platform in enumerate(platforms):
        colour = PLATFORMS[platform]["colour"]
        cells = "".join(f"<div class='cs-st' style='--c:{colour};animation-delay:{0.35 + p_index * 0.25 + s * 0.55:.2f}s'>"
                        f"<span>{html.escape(stage)}</span></div>" for s, stage in enumerate(STAGES))
        rows.append(f"<div class='cs-row'><div class='nm'><i style='background:{colour}'></i>{html.escape(platform)}</div>"
                    f"<div class='cs-stages'>{cells}</div></div>")
    return "<div class='cs-pipe'>" + "".join(rows) + "</div>"


def _results(platforms: list[str], budget: int, days: int, seed: int) -> pd.DataFrame:
    rows = []
    for platform in platforms:
        rng = _seed(seed, platform)
        reach = int(budget * days * (18 + rng % 22) / 100)
        clicks = int(reach * (0.8 + (rng >> 8) % 25 / 10) / 100)
        leads = max(1, int(clicks * (2 + (rng >> 16) % 6) / 100))
        rows.append({"Platform": platform, "People reached": reach, "Clicks": clicks, "Enquiries": leads,
                     "Cost per enquiry (₹)": round(budget * days / len(platforms) / leads)})
    return pd.DataFrame(rows)


# ---------- Simulation clock ----------

SAMPLE_DAY_SECONDS = 3600  # Sample campaigns run on a slower clock, so they stay mid-run through a demo.


def _is_sample(c: SocialCampaign) -> bool:
    return '"_sample": true' in (c.posts_json or "")


def _day(c: SocialCampaign) -> int:
    return SAMPLE_DAY_SECONDS if _is_sample(c) else DEMO_DAY_SECONDS


def _platforms(c: SocialCampaign) -> list[str]:
    return [p for p in json.loads(c.platforms_json or "[]") if p in PLATFORMS]


def _elapsed(c: SocialCampaign, now: datetime | None = None) -> float:
    """Seconds the campaign has been live."""
    running = (now or datetime.utcnow()) - c.resumed_at if c.status == "Live" and c.resumed_at else timedelta(0)
    return min(c.live_seconds + running.total_seconds(), c.days * _day(c))


def _progress(c: SocialCampaign, now: datetime | None = None) -> float:
    return _elapsed(c, now) / (c.days * _day(c)) if c.days else 0.0


def _totals(c: SocialCampaign) -> pd.DataFrame:
    return _results(_platforms(c), c.budget_per_day, c.days, _seed(c.id, c.listing_id, c.created_at.isoformat()))


def _curve(p: float, seed: int) -> float:
    """Share of the final result reached at progress p: steady from the start, busiest mid-run, a little lumpy."""
    base = 0.55 * p + 0.45 * p * p * (3 - 2 * p)
    wobble = 0.03 * ((seed % 7) / 7 - 0.5) * (1 - abs(2 * p - 1))
    return max(0.0, min(1.0, base + wobble))


def live_numbers(c: SocialCampaign, now: datetime | None = None) -> pd.DataFrame:
    totals = _totals(c)
    p = _progress(c, now)
    out = totals.copy()
    for i, row in totals.iterrows():
        share = _curve(p, _seed(c.id, row["Platform"]))
        for col in ("People reached", "Clicks", "Enquiries"):
            out.at[i, col] = int(row[col] * share)
    spent = c.budget_per_day * c.days * p / max(1, len(totals))
    out["Spent (₹)"] = int(spent)
    out["Cost per enquiry (₹)"] = [int(spent / e) if e else None for e in out["Enquiries"]]
    return out


def _enquiry_times(c: SocialCampaign) -> list[tuple[float, str]]:
    """When (seconds after launch) each enquiry lands, and on which platform."""
    totals = _totals(c)
    duration = c.days * _day(c)
    events = []
    for _, row in totals.iterrows():
        n, seed = int(row["Enquiries"]), _seed(c.id, row["Platform"])
        for k in range(n):
            # Invert the smoothstep curve numerically so enquiry k lands when the curve reaches (k + 1) / n.
            target, lo, hi = (k + 1) / n, 0.0, 1.0
            for _ in range(18):
                mid = (lo + hi) / 2
                lo, hi = (mid, hi) if _curve(mid, seed) < target else (lo, mid)
            events.append((hi * duration, row["Platform"]))
    return sorted(events)


# ---------- Sample campaigns ----------

_SAMPLES = [  # (status, goal, tone, platforms, budget per day, days, share of the run already done)
    ("Live", "Site visits", "Warm and family-first", ["Instagram", "Facebook", "WhatsApp channel"], 8000, 30, 0.42),
    ("Live", "Launch buzz", "Premium", ["Instagram", "YouTube Shorts", "LinkedIn"], 12000, 21, 0.18),
    ("Paused", "Enquiries", "Straight to the facts", ["Facebook", "X"], 5000, 14, 0.55),
    ("Completed", "Site visits", "Warm and family-first", ["Instagram", "Facebook", "LinkedIn", "WhatsApp channel"], 6000, 20, 1.0),
    ("Draft", "Enquiries", "Premium", ["Instagram", "Facebook"], 4000, 10, 0.0),
]


def ensure_sample_campaigns(db, builder: Builder, listings: pd.DataFrame, photos_by_listing: dict) -> None:
    """Give a builder a few campaigns at different stages, once, so the board has something to show."""
    existing = db.scalars(select(SocialCampaign).where(SocialCampaign.builder_id == builder.id)).all()
    if any(_is_sample(c) for c in existing):
        return
    own, _ = _own_projects(listings, builder)
    rows = own.to_dict("records")
    if not rows:
        return
    now = datetime.utcnow()
    for i, (status, goal, tone, platforms, budget, days, done) in enumerate(_SAMPLES):
        row = rows[i % len(rows)]
        photos = project_photos(int(row["id"]), photos_by_listing.get(int(row["id"]), []))[0]
        posts = draft_posts(row, platforms, goal, tone)
        posts["_sample"] = True
        duration = days * SAMPLE_DAY_SECONDS
        c = SocialCampaign(builder_id=builder.id, listing_id=int(row["id"]), project_name=str(row["project_name"]),
                           goal=goal, tone=tone, platforms_json=json.dumps(platforms), posts_json=json.dumps(posts),
                           photos_json=json.dumps({p: photos[(i + k) % len(photos)]["thumb"] for k, p in enumerate(platforms)} if photos else {}),
                           budget_per_day=budget, days=days, status=status, created_at=now - timedelta(seconds=duration * done + 3600),
                           live_seconds=0 if status == "Live" else int(duration * done),
                           resumed_at=now - timedelta(seconds=duration * done) if status == "Live" else None)
        db.add(c)
    db.commit()


# ---------- Setup pop-up ----------

def _own_projects(listings: pd.DataFrame, builder: Builder) -> tuple[pd.DataFrame, str]:
    key = enq.builder_key(builder.name)
    own = listings[listings["builder_name"].map(enq.builder_key) == key] if not listings.empty else listings
    if own.empty:
        return listings, "None of the catalogue's projects are listed under your company, so for this demo you can pick any project."
    return own, ""


@st.dialog("New campaign", width="large", icon=":material/campaign:")
def _setup_dialog(db, user: User, builder: Builder, listings: pd.DataFrame, photos_by_listing: dict) -> None:
    own, note = _own_projects(listings, builder)
    options = {int(r["id"]): f"{r['project_name']} · {str(r.get('locality_slug') or '').replace('-', ' ').title()}"
               for r in own.to_dict("records")}
    if note:
        st.caption(note)
    st.markdown("**1. Set it up**")
    a, b = st.columns(2)
    listing_id = a.selectbox("Project", list(options), format_func=options.get, key="cs-project")
    goal = b.segmented_control("Goal", list(GOALS), default="Site visits", key="cs-goal", required=True)
    platforms = st.pills("Platforms", list(PLATFORMS), selection_mode="multi",
                         default=["Instagram", "Facebook", "WhatsApp channel"], key="cs-platforms")
    c, d, e = st.columns(3)
    tone = c.selectbox("Tone", TONES, key="cs-tone")
    budget = d.number_input("Budget per day (₹)", min_value=500, max_value=200000, value=5000, step=500, key="cs-budget")
    days = e.slider("Runs for (days)", 3, 30, 14, key="cs-days")
    if st.button("Create content", icon=":material/auto_awesome:", key="cs-create", disabled=not platforms):
        row = own[own["id"].astype(int) == listing_id].iloc[0].to_dict()
        st.session_state["cs-draft"] = {"listing_id": listing_id, "platforms": list(platforms), "goal": goal, "tone": tone,
                                        "budget": int(budget), "days": int(days),
                                        "posts": draft_posts(row, list(platforms), goal, tone)}
    draft = st.session_state.get("cs-draft")
    if not draft or draft["listing_id"] not in options:
        st.caption("Create content to see the posts before anything goes out.")
        return
    row = own[own["id"].astype(int) == draft["listing_id"]].iloc[0].to_dict()
    photos, representative = project_photos(int(row["id"]), photos_by_listing.get(int(row["id"]), []))
    st.markdown("**2. Content studio**")
    tasks = ["Read the project's facts: price, stage, area and RERA", f"Picked {min(len(photos), 6)} photos for the creatives",
             f"Wrote captions in a {draft['tone'].lower()} tone", "Sized each creative for its platform",
             "Added the call to action: " + GOALS[draft["goal"]]]
    st.html(CSS + "<div class='cs-studio'>" + "".join(f"<div class='cs-task' style='animation-delay:{i * 0.3:.2f}s'><i>✓</i>"
            f"{html.escape(t)}</div>" for i, t in enumerate(tasks)) + "</div>")
    chosen_photos = {}
    tabs = st.tabs(draft["platforms"])
    for slot, (tab, platform) in enumerate(zip(tabs, draft["platforms"])):
        with tab:
            left, right = st.columns([3, 2])
            draft["posts"][platform] = left.text_area("Caption", draft["posts"][platform], height=170,
                                                     max_chars=PLATFORMS[platform]["limit"], key=f"cs-cap-{platform}")
            choices = list(range(min(len(photos), 8)))
            pick = right.selectbox("Photo", choices, index=slot % len(choices), key=f"cs-photo-{platform}",
                                   format_func=lambda i: f"{i + 1}. {photos[i]['label']}")
            chosen_photos[platform] = photos[pick]["thumb"]
    headline = f"{row['project_name']} · {_price(row)}"
    handle = str(row.get("builder_name") or builder.name)
    st.html("<div class='cs-grid'>" + "".join(_post_card(p, draft["posts"][p], chosen_photos[p], headline, GOALS[draft["goal"]],
                                                         handle, 1.5 + i * 0.2) for i, p in enumerate(draft["platforms"])) + "</div>")
    if representative:
        st.caption("Previews use representative photos until PropClue's own project photos are reachable.")
    total = draft["budget"] * draft["days"]
    st.caption(f"{len(draft['platforms'])} platforms · ₹{draft['budget']:,} a day for {draft['days']} days · ₹{total:,} in all")
    left, right = st.columns(2)
    save = left.button("Save as draft", icon=":material/draft:", key="cs-save", width="stretch")
    launch = right.button("Launch now", icon=":material/rocket_launch:", type="primary", key="cs-launch", width="stretch")
    if save or launch:
        campaign = SocialCampaign(builder_id=builder.id, listing_id=int(row["id"]), project_name=str(row["project_name"]),
                                  goal=draft["goal"], tone=draft["tone"], platforms_json=json.dumps(draft["platforms"]),
                                  posts_json=json.dumps(draft["posts"]), photos_json=json.dumps(chosen_photos),
                                  budget_per_day=draft["budget"], days=draft["days"],
                                  status="Live" if launch else "Draft", resumed_at=datetime.utcnow() if launch else None)
        db.add(campaign)
        db.add(AuditLog(actor_id=user.id, action="social_campaign_" + ("launched" if launch else "drafted"),
                        detail=campaign.project_name))
        if launch:
            enq.notify(db, user.id, f"Campaign live: {campaign.project_name}",
                       f"{campaign.goal} on {len(draft['platforms'])} platforms for {campaign.days} days.", "builder-campaigns")
        db.commit()
        st.session_state.pop("cs-draft", None)
        st.session_state["cs-just-launched"] = campaign.id if launch else None
        st.rerun()


@st.dialog("Campaign details", width="large", icon=":material/insights:")
def _details_dialog(db, campaign_id: int) -> None:
    c = db.get(SocialCampaign, campaign_id)
    if c is None:
        st.info("This campaign no longer exists.")
        return
    platforms = _platforms(c)
    st.markdown(f"### {c.project_name}")
    st.caption(f"{c.goal} · {c.tone} · ₹{c.budget_per_day:,} a day for {c.days} days · {c.status}")
    if c.status != "Draft":
        st.html(CSS + _pipeline(platforms))

    @st.fragment(run_every=REFRESH_SECONDS if c.status == "Live" else None)
    def numbers() -> None:
        fresh = db.get(SocialCampaign, campaign_id)
        db.refresh(fresh)
        st.dataframe(live_numbers(fresh), hide_index=True, width="stretch",
                     column_config={"People reached": st.column_config.NumberColumn(format="localized"),
                                    "Spent (₹)": st.column_config.NumberColumn(format="localized")})
        st.caption(f"Day {min(c.days, int(_elapsed(fresh) // _day(fresh)) + 1)} of {c.days} on the demo clock "
                   f"({'sample campaign: a day passes every hour' if _is_sample(fresh) else 'a campaign day passes every minute'}). Projected figures; nothing is posted.")
    numbers()
    posts, photos = json.loads(c.posts_json or "{}"), json.loads(c.photos_json or "{}")
    if posts:
        st.markdown("**Posts**")
        st.html("<div class='cs-grid'>" + "".join(_post_card(p, posts.get(p, ""), photos.get(p, ""), c.project_name, GOALS.get(c.goal, ""),
                                                             "", 0.1 * i) for i, p in enumerate(platforms)) + "</div>")


# ---------- Dashboard ----------

DASH_CSS = """<style>
.cd-kpis{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:.75rem;margin:.2rem 0 1rem}
.cd-kpi{position:relative;background:#fff;border:1px solid #e8edf1;border-radius:16px;padding:.85rem 1rem;box-shadow:0 6px 16px rgba(12,33,60,.05);overflow:hidden}
.cd-kpi small{display:block;font-size:11px;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:#64748b}
.cd-kpi b{display:block;font-size:1.55rem;font-weight:800;letter-spacing:-.02em;color:#0c213c;margin-top:.15rem;animation:cd-tick .5s ease}
.cd-kpi em{font-style:normal;font-size:11.5px;font-weight:700;color:#059669}
.cd-kpi::after{content:"";position:absolute;right:-30px;top:-30px;width:90px;height:90px;border-radius:50%;background:var(--k,#e7f7f0);opacity:.6}
@keyframes cd-tick{from{opacity:.4;transform:translateY(5px)}to{opacity:1;transform:none}}
.cd-live{display:inline-flex;align-items:center;gap:.35rem;font-size:11px;font-weight:800;color:#dc2626}
.cd-live i{width:8px;height:8px;border-radius:50%;background:#dc2626;animation:cd-pulse 1.4s ease-in-out infinite}
@keyframes cd-pulse{0%{box-shadow:0 0 0 0 rgba(220,38,38,.5)}70%{box-shadow:0 0 0 8px rgba(220,38,38,0)}100%{box-shadow:0 0 0 0 rgba(220,38,38,0)}}
.cd-col{display:flex;justify-content:space-between;align-items:center;padding:.55rem .8rem;border-radius:12px;font-weight:800;font-size:.85rem;margin-bottom:.5rem}
.cd-col span{background:#fff;border-radius:99px;padding:.05rem .55rem;font-size:.75rem;box-shadow:0 1px 2px rgba(0,0,0,.06)}
[class*="st-key-cd-card-"]{position:relative;background:#fff;border:1px solid #e8edf1!important;border-radius:16px;padding:.8rem .85rem!important;gap:.45rem!important;
  box-shadow:0 6px 16px rgba(12,33,60,.06);overflow:hidden;transition:transform .18s ease,box-shadow .18s ease}
[class*="st-key-cd-card-"]:hover{transform:translateY(-2px);box-shadow:0 14px 28px rgba(12,33,60,.10)}
[class*="st-key-cd-card-"]::before{content:"";position:absolute;left:0;right:0;top:0;height:4px;background:var(--cc,#cbd5e1)}
[class*="st-key-cd-card-"][class*="-fresh"]{animation:enq-arrive .7s cubic-bezier(.2,.9,.3,1.25) both}
@keyframes enq-arrive{0%{opacity:0;transform:translateY(-14px) scale(.95)}60%{opacity:1;transform:translateY(3px) scale(1.02)}100%{transform:none}}
.cd-name{font-weight:800;color:#0c213c;line-height:1.25}
.cd-sub{font-size:12px;color:#64748b}
.cd-plat{display:flex;gap:4px;flex-wrap:wrap}.cd-plat b{width:22px;height:22px;border-radius:50%;display:grid;place-items:center;color:#fff;font-size:10px}
.cd-bar{height:6px;border-radius:99px;background:#eef2f4;overflow:hidden}.cd-bar i{display:block;height:100%;border-radius:99px;background:var(--cc);transition:width .9s ease}
.cd-stats{display:grid;grid-template-columns:repeat(3,1fr);gap:.3rem;text-align:center}
.cd-stats div{background:#f8fafc;border-radius:10px;padding:.35rem .2rem}.cd-stats b{display:block;font-size:1rem;color:#0c213c;animation:cd-tick .5s ease}
.cd-stats small{font-size:10.5px;color:#64748b}
.cd-spark{display:flex;align-items:flex-end;gap:2px;height:30px}.cd-spark i{flex:1;background:var(--cc);opacity:.35;border-radius:2px 2px 0 0}.cd-spark i:last-child{opacity:1}
.cd-feed{background:#0c213c;border-radius:16px;padding:.8rem .9rem;color:#e2e8f0;max-height:520px;overflow:hidden}
.cd-feed h4{margin:0 0 .5rem;font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:#7dd3c0}
.cd-ev{display:flex;gap:.55rem;align-items:flex-start;padding:.45rem 0;border-bottom:1px solid rgba(255,255,255,.08);font-size:12.5px;line-height:1.35}
.cd-ev:first-of-type{animation:cd-new .8s ease}
@keyframes cd-new{from{background:rgba(125,211,192,.25)}to{background:transparent}}
.cd-ev b{flex-shrink:0;width:22px;height:22px;border-radius:50%;display:grid;place-items:center;color:#fff;font-size:10px}
.cd-ev small{display:block;color:#94a3b8;font-size:11px}
.cd-empty{border:1.5px dashed #dbe3e8;border-radius:14px;padding:1.1rem .6rem;text-align:center;font-size:12px;color:#94a3b8}
@media(max-width:900px){.cd-kpis{grid-template-columns:repeat(2,minmax(0,1fr))}}
</style>"""
COLUMNS = [("Draft", "#64748b", "#f1f5f9"), ("Live", "#dc2626", "#fef2f2"), ("Paused", "#d97706", "#fffbeb"),
           ("Completed", "#047857", "#ecfdf5")]


def _money(value: float) -> str:
    return f"₹{value / 1e5:.1f} L" if value >= 1e5 else f"₹{value:,.0f}"


def _card(db, c: SocialCampaign, now: datetime) -> None:
    platforms = _platforms(c)
    colour = PLATFORMS[platforms[0]]["colour"] if platforms else "#94a3b8"
    numbers = live_numbers(c, now)
    p = _progress(c, now)
    day = min(c.days, int(_elapsed(c, now) // _day(c)) + (1 if c.status != "Draft" else 0))
    spark = []
    for k in range(12):
        frac = p * (k + 1) / 12
        prev = p * k / 12
        spark.append(max(0.0, _curve(frac, c.id) - _curve(prev, c.id)))
    peak = max(spark) or 1
    badges = "".join(f"<b style='background:{PLATFORMS[x]['colour']}' title='{html.escape(x)}'>{html.escape(x[0])}</b>"
                     for x in platforms)
    fresh = st.session_state.get("cs-just-launched") == c.id
    with st.container(key=f"cd-card-{c.id}-{'fresh' if fresh else 'still'}"):
        st.html(f"<style>.st-key-cd-card-{c.id}-fresh,.st-key-cd-card-{c.id}-still{{--cc:{colour}}}</style>"
                f"<div class='cd-plat'>{badges}</div>"
                f"<div class='cd-name'>{html.escape(c.project_name)}</div>"
                f"<div class='cd-sub'>{html.escape(c.goal)} · ₹{c.budget_per_day:,} a day · "
                f"{'Day ' + str(day) + ' of ' + str(c.days) if c.status != 'Draft' else str(c.days) + ' days planned'}</div>"
                f"<div class='cd-bar'><i style='width:{p * 100:.1f}%'></i></div>"
                + (f"<div class='cd-stats'><div><b>{int(numbers['People reached'].sum()):,}</b><small>Reached</small></div>"
                   f"<div><b>{int(numbers['Clicks'].sum()):,}</b><small>Clicks</small></div>"
                   f"<div><b>{int(numbers['Enquiries'].sum()):,}</b><small>Enquiries</small></div></div>"
                   f"<div class='cd-spark'>{''.join(f'<i style=height:{max(8, v / peak * 100):.0f}%></i>' for v in spark)}</div>"
                   if c.status != "Draft" else "<div class='cd-sub'>Not launched yet.</div>"))
        with st.container(horizontal=True, gap="small"):
            if c.status == "Draft" and st.button("Launch", icon=":material/rocket_launch:", type="primary", key=f"cd-go-{c.id}"):
                c.status, c.resumed_at = "Live", datetime.utcnow()
                db.commit()
                st.session_state["cs-just-launched"] = c.id
                st.rerun()
            if c.status == "Live" and st.button("Pause", icon=":material/pause:", key=f"cd-pause-{c.id}"):
                c.live_seconds, c.status, c.resumed_at = int(_elapsed(c)), "Paused", None
                db.commit()
                st.rerun()
            if c.status == "Paused" and st.button("Resume", icon=":material/play_arrow:", type="primary", key=f"cd-resume-{c.id}"):
                c.status, c.resumed_at = "Live", datetime.utcnow()
                db.commit()
                st.rerun()
            if c.status in {"Live", "Paused"} and st.button("End", icon=":material/stop:", key=f"cd-end-{c.id}"):
                c.live_seconds, c.status, c.resumed_at = int(_elapsed(c)), "Completed", None
                db.commit()
                st.rerun()
            if st.button("Details", icon=":material/insights:", key=f"cd-open-{c.id}", type="tertiary"):
                _details_dialog(db, c.id)


def render_campaign_studio(db, user: User, listings: pd.DataFrame, photos_by_listing: dict, page_title) -> None:
    builder = db.get(Builder, user.builder_id) if user.builder_id else None
    with st.container(horizontal=True, vertical_alignment="bottom"):
        page_title("Campaigns", "Plan social media campaigns for your projects and watch the enquiries come in. "
                   "This is a simulation: nothing is posted and no money is spent.")
        st.space("stretch")
        new = st.button("New campaign", icon=":material/add:", type="primary", key="cd-new", disabled=builder is None)
    st.html(CSS + DASH_CSS)
    if builder is None:
        st.info("Your account isn't linked to a builder company yet.")
        return
    try:
        ensure_sample_campaigns(db, builder, listings, photos_by_listing)
    except Exception:
        db.rollback()
    if new:
        st.session_state.pop("cs-draft", None)
        _setup_dialog(db, user, builder, listings, photos_by_listing)

    @st.fragment(run_every=REFRESH_SECONDS)
    def dashboard() -> None:
        now = datetime.utcnow()
        campaigns = db.scalars(select(SocialCampaign).where(SocialCampaign.builder_id == builder.id)
                               .order_by(SocialCampaign.created_at.desc())).all()
        for c in campaigns:  # Live campaigns whose time is up finish on their own.
            db.refresh(c)
            if c.status == "Live" and _progress(c, now) >= 1:
                c.live_seconds, c.status, c.resumed_at = c.days * _day(c), "Completed", None
                db.commit()
        launched = [c for c in campaigns if c.status != "Draft"]
        frames = [live_numbers(c, now) for c in launched]
        reach = sum(int(f["People reached"].sum()) for f in frames)
        enquiries = sum(int(f["Enquiries"].sum()) for f in frames)
        spent = sum(int(f["Spent (₹)"].sum()) for f in frames)
        minute_ago = sum(int(live_numbers(c, now - timedelta(seconds=60))["Enquiries"].sum()) for c in launched)
        live = sum(c.status == "Live" for c in campaigns)
        st.html("<div class='cd-kpis'>"
                f"<div class='cd-kpi' style='--k:#fee2e2'><small>Live now</small><b>{live}</b>"
                f"{'<span class=cd-live><i></i>Updating every few seconds</span>' if live else '<em>Launch one to see it move</em>'}</div>"
                f"<div class='cd-kpi' style='--k:#e0e7ff'><small>People reached</small><b>{reach:,}</b></div>"
                f"<div class='cd-kpi' style='--k:#dcfce7'><small>Enquiries</small><b>{enquiries:,}</b>"
                f"<em>{'+' + str(enquiries - minute_ago) + ' in the last minute' if enquiries > minute_ago else ''}</em></div>"
                f"<div class='cd-kpi' style='--k:#fef3c7'><small>Spent so far</small><b>{_money(spent)}</b></div>"
                f"<div class='cd-kpi' style='--k:#e0f2fe'><small>Cost per enquiry</small><b>{_money(spent / enquiries) if enquiries else 'None yet'}</b></div>"
                "</div>")
        board, feed = st.columns([3, 1], gap="medium")
        with board:
            cols = st.columns(len(COLUMNS), gap="small")
            for col, (status, fg, bg) in zip(cols, COLUMNS):
                with col:
                    in_col = [c for c in campaigns if c.status == status]
                    st.html(f"<div class='cd-col' style='color:{fg};background:{bg}'>{status}<span>{len(in_col)}</span></div>")
                    if not in_col:
                        st.html("<div class='cd-empty'>" + ("Use New campaign to start one" if status == "Draft" else "Nothing here") + "</div>")
                    for c in in_col:
                        _card(db, c, now)
        with feed:
            events = []
            for c in launched:
                elapsed = _elapsed(c, now)
                for t, platform in _enquiry_times(c):
                    if t <= elapsed:
                        events.append((t, c, platform))
            events.sort(key=lambda e: -(e[1].created_at.timestamp() + e[0]))
            items = "".join(
                f"<div class='cd-ev'><b style='background:{PLATFORMS[pl]['colour']}'>{html.escape(pl[0])}</b><div>New enquiry via {html.escape(pl)}"
                f"<small>{html.escape(c.project_name)} · day {int(t // _day(c)) + 1}</small></div></div>"
                for t, c, pl in events[:9])
            st.html("<div class='cd-feed'><h4>Live activity</h4>" + (items or "<div class='cd-sub' style='color:#94a3b8'>Enquiries show up here as campaigns run.</div>") + "</div>")
        st.caption("Demo clock: one campaign day passes every minute. Reach, clicks and enquiries are projections from a simple model. "
                   "Nothing is posted and no money is spent.")
    dashboard()

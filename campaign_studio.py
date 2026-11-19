"""The builder's Campaigns page: a simulation of making social media content for a project and
pushing it through each platform's pipeline. Nothing is posted anywhere.
"""
from __future__ import annotations

import hashlib
import html
from datetime import datetime

import pandas as pd
import streamlit as st
from sqlalchemy import select

import enquiries as enq
from database import AuditLog, Builder, Campaign, User
from gallery import project_photos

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


def render_campaign_studio(db, user: User, listings: pd.DataFrame, photos_by_listing: dict, page_title) -> None:
    builder = db.get(Builder, user.builder_id) if user.builder_id else None
    page_title("Campaigns", "Turn a project into social media posts and watch them go out to each platform. "
               "This is a simulation: nothing is posted and no money is spent.")
    st.html(CSS)
    if builder is None:
        st.info("Your account isn't linked to a builder company yet.")
        return
    key = enq.builder_key(builder.name)
    own = listings[listings["builder_name"].map(enq.builder_key) == key] if not listings.empty else listings
    note = ""
    if own.empty:
        own = listings
        note = "None of the catalogue's projects are listed under your company, so for this demo you can pick any project."
    options = {int(r["id"]): f"{r['project_name']} · {str(r.get('locality_slug') or '').replace('-', ' ').title()}"
               for r in own.to_dict("records")}
    if not options:
        st.info("There are no projects to promote yet.")
        return

    with st.container(border=True, key="cs-setup"):
        st.markdown("**1. Set up the campaign**")
        if note:
            st.caption(note)
        a, b = st.columns(2)
        listing_id = a.selectbox("Project", list(options), format_func=options.get, key="cs-project")
        goal = b.segmented_control("Goal", list(GOALS), default="Site visits", key="cs-goal", required=True)
        platforms = st.pills("Platforms", list(PLATFORMS), selection_mode="multi",
                             default=["Instagram", "Facebook", "WhatsApp channel"], key="cs-platforms")
        c, d, e = st.columns(3)
        tone = c.selectbox("Tone", TONES, key="cs-tone")
        budget = d.number_input("Budget per day (₹)", min_value=500, max_value=200000, value=5000, step=500, key="cs-budget")
        days = e.slider("Runs for (days)", 3, 30, 14, key="cs-days")
        if st.button("Create content", type="primary", icon=":material/auto_awesome:", key="cs-create", disabled=not platforms):
            row = own[own["id"].astype(int) == listing_id].iloc[0].to_dict()
            st.session_state["cs-draft"] = {"listing_id": listing_id, "platforms": list(platforms), "goal": goal,
                                            "tone": tone, "budget": int(budget), "days": int(days),
                                            "posts": draft_posts(row, list(platforms), goal, tone),
                                            "made": datetime.utcnow().isoformat()}
            st.session_state.pop("cs-launched", None)

    draft = st.session_state.get("cs-draft")
    if not draft or draft["listing_id"] not in options:
        st.caption("Pick a project and platforms, then create content. You'll see the posts before anything goes out.")
        _history(db, builder)
        return
    row = own[own["id"].astype(int) == draft["listing_id"]].iloc[0].to_dict()
    photos, representative = project_photos(int(row["id"]), photos_by_listing.get(int(row["id"]), []))

    with st.container(border=True, key="cs-content"):
        st.markdown("**2. Content studio**")
        tasks = ["Read the project's facts: price, stage, area and RERA", f"Picked {min(len(photos), 6)} photos for the creatives",
                 f"Wrote captions in a {draft['tone'].lower()} tone", "Sized each creative for its platform",
                 "Added the call to action: " + GOALS[draft["goal"]]]
        st.html("<div class='cs-studio'>" + "".join(f"<div class='cs-task' style='animation-delay:{i * 0.35:.2f}s'><i>✓</i>"
                f"{html.escape(t)}</div>" for i, t in enumerate(tasks)) + "</div>")
        tabs = st.tabs(draft["platforms"])
        for slot, (tab, platform) in enumerate(zip(tabs, draft["platforms"])):
            with tab:
                left, right = st.columns([3, 2])
                draft["posts"][platform] = left.text_area("Caption", draft["posts"][platform], height=180,
                                                         max_chars=PLATFORMS[platform]["limit"], key=f"cs-cap-{platform}")
                choices = list(range(min(len(photos), 8)))
                pick = right.selectbox("Photo", choices, index=slot % len(choices), key=f"cs-photo-{platform}",
                                       format_func=lambda i: f"{i + 1}. {photos[i]['label']}")
                draft.setdefault("photo", {})[platform] = pick
        handle = str(row.get("builder_name") or builder.name)
        headline = f"{row['project_name']} · {_price(row)}"
        cards = [_post_card(p, draft["posts"][p], photos[draft.get('photo', {}).get(p, i % len(photos))]["thumb"], headline,
                            GOALS[draft["goal"]], handle, 1.8 + i * 0.25) for i, p in enumerate(draft["platforms"])]
        st.markdown("**Previews**")
        st.html("<div class='cs-grid'>" + "".join(cards) + "</div>")
        if representative:
            st.caption("Previews use representative photos until PropClue's own project photos are reachable.")

    with st.container(border=True, key="cs-launch"):
        st.markdown("**3. Publish**")
        total = draft["budget"] * draft["days"]
        st.caption(f"{len(draft['platforms'])} platforms · ₹{draft['budget']:,} a day for {draft['days']} days · ₹{total:,} in all")
        if st.button("Launch campaign", type="primary", icon=":material/rocket_launch:", key="cs-go"):
            seed = _seed(draft["listing_id"], draft["made"])
            results = _results(draft["platforms"], draft["budget"], draft["days"], seed)
            campaign = Campaign(builder_id=builder.id, name=f"{row['project_name']} · {draft['goal']}"[:140],
                                segment=("Social · " + ", ".join(draft["platforms"]))[:120],
                                audience_size=int(results["People reached"].sum()),
                                eligible_count=int(results["Enquiries"].sum()),
                                simulated_clicks=int(results["Clicks"].sum()), status="Simulated")
            db.add(campaign)
            db.add(AuditLog(actor_id=user.id, action="social_campaign_simulated", detail=campaign.name))
            enq.notify(db, user.id, f"Campaign live: {campaign.name}",
                       f"Simulated on {len(draft['platforms'])} platforms. About {campaign.eligible_count} enquiries expected.",
                       "builder-campaigns")
            db.commit()
            st.session_state["cs-launched"] = {"seed": seed, "at": datetime.utcnow().isoformat()}
        launched = st.session_state.get("cs-launched")
        if launched:
            st.html(_pipeline(draft["platforms"]))
            results = _results(draft["platforms"], draft["budget"], draft["days"], launched["seed"])
            st.html(f"<div class='cs-live' style='opacity:0;animation:cs-in .4s ease forwards;animation-delay:"
                    f"{0.35 + len(draft['platforms']) * 0.25 + 5 * 0.55:.2f}s'>Live on every platform. "
                    "Projected results for the whole run:</div>")
            st.dataframe(results, hide_index=True, width="stretch")
            st.caption("Projected figures from a simple model, for the demo only. Real results depend on the creative, "
                       "audience and season. Nothing was posted.")
    _history(db, builder)


def _history(db, builder: Builder) -> None:
    rows = db.scalars(select(Campaign).where(Campaign.builder_id == builder.id, Campaign.segment.like("Social%"))
                      .order_by(Campaign.created_at.desc()).limit(10)).all()
    if rows:
        st.markdown("**Past campaigns**")
        st.dataframe(pd.DataFrame([{"Campaign": c.name, "Platforms": c.segment.replace("Social · ", ""),
                                    "Reach": c.audience_size, "Clicks": c.simulated_clicks, "Enquiries": c.eligible_count,
                                    "Status": c.status, "Created": c.created_at.strftime("%d %b %Y")} for c in rows]),
                     hide_index=True, width="stretch")

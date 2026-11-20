"""The builder's Enquiries page: buyer requests on a board, moved along a simulated sales workflow."""
from __future__ import annotations

import html
import random
from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st
from sqlalchemy import select

import enquiries as enq
from database import Builder, User

COLUMNS = [
    ("New", {"New", "Requested"}, "#c2410c", "#fff7ed"),
    ("Working", {"Contacted", "Details shared", "Visit offered", "Visit done", "Negotiation"}, "#1d4ed8", "#eff6ff"),
    ("Visit booked", {"Confirmed"}, "#7c3aed", "#f5f3ff"),
    ("Won", {"Booked"}, "#047857", "#ecfdf5"),
    ("Lost", {enq.CLOSED}, "#64748b", "#f1f5f9"),
]
COLUMN_OF = {status: (title, fg) for title, statuses, fg, _ in COLUMNS for status in statuses}
MOVED_WITHIN = timedelta(seconds=8)
CLOSE_REASONS = ["Budget doesn't match", "Bought elsewhere", "Not reachable", "Duplicate request", "Other"]
REPLY_WITHIN = timedelta(minutes=30)

CSS = """<style>
[class*="st-key-enq-card-"]{position:relative;background:#fff;border:1px solid #e8edf1!important;border-radius:16px;padding:.8rem .85rem .7rem!important;gap:.45rem!important;
  box-shadow:0 1px 2px rgba(12,33,60,.04),0 6px 16px rgba(12,33,60,.05);transition:transform .18s ease,box-shadow .18s ease;overflow:hidden}
[class*="st-key-enq-card-"]::before{content:"";position:absolute;left:0;top:0;bottom:0;width:4px;background:var(--enq-c,#cbd5e1)}
[class*="st-key-enq-card-"]:hover{transform:translateY(-2px);box-shadow:0 2px 4px rgba(12,33,60,.05),0 14px 28px rgba(12,33,60,.10)}
[class*="st-key-enq-card-"][class*="-moved"]{animation:enq-arrive .7s cubic-bezier(.2,.9,.3,1.25) both}
[class*="st-key-enq-card-"][class*="-moved"]::after{content:"";position:absolute;inset:0;border-radius:16px;pointer-events:none;animation:enq-glow 1.8s ease-out both}
@keyframes enq-arrive{0%{opacity:0;transform:translateX(-26px) scale(.94)}60%{opacity:1;transform:translateX(4px) scale(1.02)}100%{transform:none}}
@keyframes enq-glow{0%{box-shadow:inset 0 0 0 2px var(--enq-c),0 0 0 6px color-mix(in srgb,var(--enq-c) 25%,transparent)}100%{box-shadow:inset 0 0 0 0 transparent,0 0 0 0 transparent}}
.enq-col{display:flex;align-items:center;justify-content:space-between;padding:.55rem .8rem;border-radius:12px;font-weight:800;font-size:.85rem;margin-bottom:.5rem;border:1px solid rgba(0,0,0,.04)}
.enq-col span{font-size:.75rem;font-weight:800;background:#fff;border-radius:99px;padding:.05rem .55rem;box-shadow:0 1px 2px rgba(0,0,0,.06)}
.enq-empty{border:1.5px dashed #dbe3e8;border-radius:14px;padding:1.1rem .6rem;text-align:center;font-size:12px;color:#94a3b8}
.enq-top{display:flex;justify-content:space-between;align-items:center;gap:.5rem}
.enq-kind{font-size:10px;font-weight:800;letter-spacing:.06em;text-transform:uppercase;padding:.18rem .5rem;border-radius:99px}
.enq-kind.visit{background:#f5f3ff;color:#6d28d9}.enq-kind.enquiry{background:#eff6ff;color:#1d4ed8}
.enq-age{font-size:11px;color:#94a3b8}
.enq-due{font-size:10px;font-weight:800;color:#b91c1c;background:#fef2f2;border-radius:99px;padding:.12rem .45rem;animation:enq-blink 1.6s ease-in-out infinite}
@keyframes enq-blink{50%{opacity:.45}}
.enq-who{display:flex;align-items:center;gap:.55rem;margin-top:.1rem}
.enq-av{flex-shrink:0;width:34px;height:34px;border-radius:50%;display:grid;place-items:center;font-size:12px;font-weight:800;color:#fff;background:var(--enq-c)}
.enq-name{font-weight:800;color:#0c213c;line-height:1.2}
.enq-proj{font-size:12px;color:#64748b}
.enq-meta{font-size:12px;color:#334155;line-height:1.5;overflow-wrap:anywhere}
.enq-visit{font-size:12px;font-weight:700;color:#5b21b6;background:#f5f3ff;border-radius:8px;padding:.3rem .5rem}
.enq-msg{font-size:12px;color:#475569;background:#f8fafc;border-radius:8px;padding:.35rem .5rem;font-style:italic}
.enq-steps{display:flex;gap:3px;margin-top:.1rem}.enq-steps i{flex:1;height:4px;border-radius:2px;background:#e5eaee;transition:background .4s}
.enq-steps i.on{background:var(--enq-c)}
.enq-status{font-size:11.5px;font-weight:800;color:var(--enq-c)}
.enq-tl{font-size:12px;color:#4b5a63;border-left:2px solid #d9e6e0;padding:.1rem 0 .1rem .6rem;margin:.15rem 0}
.enq-tl b{color:#18232b}
</style>"""


def _initials(name: str) -> str:
    parts = [p for p in name.replace("(sample)", "").split() if p]
    return "".join(p[0] for p in parts[:2]).upper() or "?"


def _card(db, item: enq.CatalogEnquiry) -> None:
    flow = enq.FLOWS[item.kind]
    statuses = [s.status for s in flow]
    status = {"Visit offered": "Details shared"}.get(item.status, item.status)
    reached = statuses.index(status) + 1 if status in statuses else len(statuses)
    overdue = item.status == flow[0].status and datetime.utcnow() - item.created_at > REPLY_WITHIN
    moved = datetime.utcnow() - item.updated_at < MOVED_WITHIN and len(enq.events(db, item.id)) > 1
    colour = COLUMN_OF.get(item.status, ("", "#94a3b8"))[1]
    visit = (f"<div class='enq-visit'>Visit · {html.escape(enq.when_text(item))} · {item.visitors} "
             f"{'person' if item.visitors == 1 else 'people'}</div>") if item.visit_date else ""
    message = f"<div class='enq-msg'>“{html.escape(item.message[:160])}”</div>" if item.message else ""
    with st.container(key=f"enq-card-{item.id}-{'moved' if moved else 'still'}"):
        st.html(
            f"<style>.st-key-enq-card-{item.id}-moved,.st-key-enq-card-{item.id}-still{{--enq-c:{colour}}}</style>"
            f"<div class='enq-top'><span class='enq-kind {item.kind}'>{enq.ACTIVE_LABEL[item.kind]}</span>"
            f"{'<span class=enq-due>Reply due</span>' if overdue else ''}<span class='enq-age'>{enq.age_text(item.created_at)}</span></div>"
            f"<div class='enq-who'><div class='enq-av'>{html.escape(_initials(item.contact_name))}</div><div>"
            f"<div class='enq-name'>{html.escape(item.contact_name)}</div>"
            f"<div class='enq-proj'>{html.escape(item.project_name)} · {html.escape(item.locality)}</div></div></div>"
            f"<div class='enq-meta'>{html.escape(item.phone)} · {html.escape(item.email)}</div>{visit}{message}"
            f"<div class='enq-steps'>{''.join('<i class=on></i>' if i < reached else '<i></i>' for i in range(len(statuses)))}</div>"
            f"<div class='enq-status'>{html.escape(item.status if item.status != enq.CLOSED else 'Lost')}</div>")
        step = enq.next_step(item) if item.status != enq.CLOSED else None
        with st.container(horizontal=True, gap="small"):
            if step and step.status == "Confirmed" and item.kind == "enquiry":
                with st.popover(step.action, icon=":material/event_available:", type="primary", width="stretch"):
                    day = st.date_input("Visit date", value=enq.earliest_visit_date() + timedelta(days=1),
                                        min_value=enq.earliest_visit_date(), format="DD/MM/YYYY", key=f"enq-day-{item.id}")
                    slot = st.selectbox("Time", enq.SLOTS, key=f"enq-slot-{item.id}")
                    if st.button("Book and tell the buyer", key=f"enq-book-{item.id}", type="primary", width="stretch"):
                        enq.advance(db, item, visit_date=day, visit_slot=slot)
                        st.rerun()
            elif step and st.button(step.action, key=f"enq-next-{item.id}", type="primary", width="stretch"):
                enq.advance(db, item)
                st.toast(f"{item.contact_name} has been told: {step.buyer_title.format(builder=item.builder_name, project=item.project_name)}.",
                         icon=":material/notifications_active:")
                st.rerun()
            if item.status not in {enq.CLOSED, "Booked"}:
                with st.popover("Lost", icon=":material/close:", width="content"):
                    reason = st.selectbox("Why is it lost?", CLOSE_REASONS, key=f"enq-reason-{item.id}")
                    if st.button("Move to Lost", key=f"enq-close-{item.id}", type="primary"):
                        enq.close(db, item, reason)
                        st.rerun()
        if item.status not in {enq.CLOSED}:
            _care(db, item)
        with st.expander("Timeline", icon=":material/timeline:"):
            for event in enq.events(db, item.id):
                who = "Buyer" if event.actor == "buyer" else "Your team"
                st.html(f"<div class='enq-tl'><b>{html.escape(event.status_after if event.status_after != enq.CLOSED else 'Lost')}</b> · {who} · "
                        f"{enq.age_text(event.created_at)}<br>{html.escape(event.note)}</div>")


def _care(db, item: enq.CatalogEnquiry) -> None:
    """Things the team can do for the buyer, right from the card."""
    with st.popover("Customer care", icon=":material/support_agent:", width="stretch"):
        st.markdown(f"**For {item.contact_name}**")
        docs = st.multiselect("Information docket", enq.DOCKET_ITEMS, default=enq.DOCKET_ITEMS[:4], key=f"care-docs-{item.id}")
        if st.button("Send docket", icon=":material/folder_shared:", key=f"care-docket-{item.id}", width="stretch"):
            enq.send_docket(db, item, docs)
            st.toast("Docket sent. The buyer has been notified.", icon=":material/folder_shared:")
            st.rerun()
        if item.kind == "visit":
            st.divider()
            pickup = st.text_input("Cab pickup from", placeholder="Buyer's address or area", key=f"care-pickup-{item.id}")
            cab = st.selectbox("Cab", list(enq.CAB_TYPES), index=1 if item.visitors <= 4 else 2, key=f"care-cab-{item.id}",
                               format_func=lambda c: f"{c} · {enq.CAB_TYPES[c]}")
            st.caption(f"Pickup at {enq.pickup_time(item)}, 45 minutes before the visit.")
            if st.button("Book cab", icon=":material/local_taxi:", key=f"care-cabgo-{item.id}", width="stretch"):
                trip = enq.book_cab(db, item, pickup, cab)
                st.toast(f"{trip['cab']} {trip['plate']} booked with {trip['driver']} for {trip['time']}.", icon=":material/local_taxi:")
                st.rerun()
            if st.button("Send visit reminder", icon=":material/alarm:", key=f"care-remind-{item.id}", width="stretch"):
                enq.send_reminder(db, item)
                st.toast("Reminder sent.", icon=":material/alarm:")
                st.rerun()
        st.divider()
        if st.button("Share site location", icon=":material/location_on:", key=f"care-loc-{item.id}", width="stretch"):
            enq.share_location(db, item)
            st.toast("Directions sent.", icon=":material/location_on:")
            st.rerun()
        partner = st.selectbox("Home loan partner", enq.LOAN_PARTNERS, key=f"care-bank-{item.id}")
        if st.button("Connect a loan advisor", icon=":material/account_balance:", key=f"care-loan-{item.id}", width="stretch"):
            enq.connect_loan(db, item, partner)
            st.toast(f"{partner} will call the buyer.", icon=":material/account_balance:")
            st.rerun()


def _add_sample(db, builder: Builder, listings: pd.DataFrame) -> str | None:
    """Create a request from a sample buyer, so the workflow can be tried without a second account."""
    key = enq.builder_key(builder.name)
    own = listings[listings["builder_name"].map(enq.builder_key) == key] if not listings.empty else listings
    if own.empty:
        return "None of the catalogue's projects are listed under your company, so there's nothing to request."
    rng = random.Random()
    listing = own.sample(1, random_state=rng.randint(0, 10_000)).iloc[0].to_dict()
    listing["Locality"] = str(listing.get("locality_slug") or "").replace("-", " ").title()
    buyer = db.scalar(select(User).where(User.role == "buyer", User.email.like("%@propclue.test")).limit(1)) \
        or db.scalar(select(User).where(User.role == "buyer").limit(1))
    if buyer is None:
        return "There are no buyer accounts to send a sample from."
    first = rng.choice(["Ananya", "Rahul", "Priya", "Karthik", "Meera", "Arjun", "Divya", "Sanjay"])
    last = rng.choice(["Rao", "Sharma", "Iyer", "Reddy", "Nair", "Gupta", "Menon", "Kulkarni"])
    kind = rng.choice(["visit", "enquiry"])
    enq.submit(db, buyer, listing, kind, name=f"{first} {last} (sample)", phone=f"9{rng.randint(100000000, 999999999)}",
               email=f"{first.lower()}.{last.lower()}@example.com",
               message=rng.choice(["Looking for a 3 BHK on a higher floor. Is east facing available?",
                                   "What is the all-inclusive price for a 2 BHK, and when is possession?",
                                   "Can you share the payment plan and approved banks?", ""]),
               visit_date=date.today() + timedelta(days=rng.randint(1, 6)), visit_slot=rng.choice(enq.SLOTS),
               visitors=rng.randint(1, 4))
    return None


def render_builder_enquiries(db, user: User, listings: pd.DataFrame, page_title) -> None:
    builder = db.get(Builder, user.builder_id) if user.builder_id else None
    page_title("Enquiries and site visits", f"Requests from buyers for {builder.name if builder else 'your'} projects. "
               "Move each one along and the buyer gets a notification at every step.")
    st.html(CSS)
    if builder is None:
        st.info("Your account isn't linked to a builder company yet.")
        return
    try:
        ensure_sample_requests(db, builder, listings)
    except Exception:
        db.rollback()
    items = enq.builder_requests(db, builder)
    with st.container(horizontal=True, vertical_alignment="center"):
        kind = st.segmented_control("Show", ["All", "Site visits", "Enquiries"], default="All", key="enq-filter",
                                    label_visibility="collapsed", width="content") or "All"
        st.space("stretch")
        if st.button("Add a sample request", icon=":material/science:", key="enq-sample",
                     help="Creates a request from a sample buyer for one of your projects, to try the workflow."):
            problem = _add_sample(db, builder, listings)
            if problem:
                st.warning(problem)
            else:
                st.rerun()
    shown = [i for i in items if kind == "All" or (kind == "Site visits") == (i.kind == "visit")]
    upcoming = [i for i in items if i.status == "Confirmed" and i.visit_date and i.visit_date >= date.today()]
    metrics = st.columns(5)
    metrics[0].metric("Waiting for a reply", sum(i.status in {"New", "Requested"} for i in items), border=True)
    metrics[1].metric("Visits coming up", len(upcoming), border=True)
    metrics[2].metric("In progress", sum(i.status in COLUMNS[1][1] for i in items), border=True)
    metrics[3].metric("Won", sum(i.status == "Booked" for i in items), border=True)
    decided = sum(i.status in {"Booked", enq.CLOSED} for i in items)
    metrics[4].metric("Win rate", f"{sum(i.status == 'Booked' for i in items) / decided:.0%}" if decided else "No decisions yet", border=True)
    if not items:
        st.info("No requests yet. When buyers send an enquiry or ask for a site visit on your projects, they show up here. "
                "Use **Add a sample request** to try the workflow now.", icon=":material/inbox:")
        return
    columns = st.columns(len(COLUMNS), gap="small")
    for column, (title, statuses, fg, bg) in zip(columns, COLUMNS):
        in_column = [i for i in shown if i.status in statuses]
        with column:
            st.html(f"<div class='enq-col' style='color:{fg};background:{bg}'>{title}<span>{len(in_column)}</span></div>")
            if not in_column:
                st.html("<div class='enq-empty'>Nothing here</div>")
            for item in sorted(in_column, key=lambda i: i.updated_at, reverse=True):
                _card(db, item)
    st.caption("This is a simulation of the sales workflow. Buyers get in-app notifications only; no SMS, email or call is sent.")


def ensure_portfolio(db, builder: Builder, listings: pd.DataFrame, localities: pd.DataFrame, city_label) -> int:
    """Give the builder a portfolio made of its own catalogue projects, so it matches what buyers see.

    `city_label(city_slug)` returns the market name the app uses for that city. Returns how many projects were added.
    """
    import json

    from database import Locality, Project

    key = enq.builder_key(builder.name)
    own = listings[listings["builder_name"].map(enq.builder_key) == key] if not listings.empty else listings
    places = {str(r["slug"]): r for r in localities.to_dict("records")}
    added = 0
    for row in own.to_dict("records"):
        name = str(row["project_name"])
        if db.scalar(select(Project).where(Project.builder_id == builder.id, Project.name == name)) is not None:
            continue
        city = city_label(str(row.get("city_slug") or ""))
        place = places.get(str(row.get("locality_match_slug") or ""))
        area_name = str(place["name"]) if place else str(row.get("locality_slug") or "").replace("-", " ").title() or city
        lat = float(place["latitude"]) if place and pd.notna(place.get("latitude")) else None
        lon = float(place["longitude"]) if place and pd.notna(place.get("longitude")) else None
        if lat is None or lon is None:
            continue
        details = row.get("demo_details")
        if isinstance(details, str):
            try:
                details = json.loads(details)
            except ValueError:
                details = None
        details = details if isinstance(details, dict) else {}
        price = row.get("price_min") if pd.notna(row.get("price_min")) else row.get("price_max")
        price = int(price) if price is not None and pd.notna(price) else 15_000_000
        sizes = [int(n) for n in str(details.get("carpet_area_sqft") or "").replace(",", "").split() if n.isdigit()]
        area_sqft = sizes[0] if sizes else 1200
        locality = db.scalar(select(Locality).where(Locality.name == area_name, Locality.city == city))
        if locality is None:
            locality = Locality(city=city, scope="Locality", name=area_name, latitude=lat, longitude=lon,
                                base_rate=round(price / area_sqft), locality_score=7, rental_yield=3.2, flood_score=3,
                                provenance="PropClue catalogue area")
            db.add(locality)
            db.flush()
        configs = details.get("configurations") or ["2 BHK", "3 BHK"]
        status = str(row.get("construction_status") or "under_construction").replace("_", " ").capitalize()
        floors = "".join(ch for ch in str(details.get("floors") or "") if ch.isdigit())
        possession = row.get("possession_date")
        db.add(Project(builder_id=builder.id, locality_id=locality.id, name=name, city=city,
                       property_type=str(row.get("project_type") or "Apartment").replace("_", " ").capitalize(),
                       configuration=", ".join(configs)[:30], area_sqft=area_sqft, asking_price=price,
                       transaction_price=int(price * 0.97), monthly_rent=int(price * 0.0024),
                       latitude=lat, longitude=lon, tower_count=int(details.get("towers") or 3),
                       floors=int(floors[-2:]) if floors else 20, launch_year=2025,
                       possession=str(possession) if possession is not None and pd.notna(possession) else "To be announced",
                       status=status, amenities_json=json.dumps(details.get("amenities") or []),
                       legal_status="From the PropClue catalogue"))
        added += 1
    if added:
        db.commit()
    return added


SUMMARY_CSS = """<style>
.ps-head{display:flex;align-items:center;gap:.6rem;flex-wrap:wrap}
.ps-head h1{margin:0;font-size:1.6rem;font-weight:800;letter-spacing:-.02em;color:#0c213c}
.ps-chip{font-size:11.5px;font-weight:700;padding:.2rem .6rem;border-radius:99px;background:#eef6f2;color:#0f7a5c}
.ps-chip.city{background:#eef2ff;color:#4338ca}
.ps-sub{margin:.25rem 0 0;color:#64748b;font-size:13.5px}
.ps-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:.8rem;margin:.6rem 0 .4rem}
.ps-tile{position:relative;background:#fff;border:1px solid #e8edf1;border-radius:18px;padding:.9rem 1rem;box-shadow:0 6px 18px rgba(12,33,60,.05);
  overflow:hidden;animation:ps-in .5s ease both}
.ps-tile.wide{grid-column:span 2}
.ps-tile::before{content:"";position:absolute;left:0;top:0;bottom:0;width:4px;background:var(--a)}
@keyframes ps-in{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
.ps-label{display:flex;align-items:center;justify-content:space-between;font-size:11px;font-weight:800;letter-spacing:.07em;text-transform:uppercase;color:#64748b}
.ps-label span{font-size:10px;font-weight:700;letter-spacing:0;text-transform:none;color:#94a3b8}
.ps-big{font-size:2rem;font-weight:800;letter-spacing:-.03em;color:#0c213c;line-height:1.1;margin-top:.25rem}
.ps-big small{font-size:.85rem;font-weight:700;margin-left:.35rem}
.ps-up{color:#059669}.ps-down{color:#dc2626}.ps-flat{color:#64748b}
.ps-note{font-size:12px;color:#64748b;margin-top:.15rem}
.ps-bars{display:flex;align-items:flex-end;gap:4px;height:64px;margin-top:.6rem}
.ps-bars i{flex:1;border-radius:4px 4px 1px 1px;background:linear-gradient(180deg,var(--a),color-mix(in srgb,var(--a) 45%,#fff));transform-origin:bottom;animation:ps-grow .7s cubic-bezier(.2,.9,.3,1.1) both}
@keyframes ps-grow{from{transform:scaleY(0)}to{transform:scaleY(1)}}
.ps-windows{display:flex;gap:.35rem;flex-wrap:wrap;margin-top:.55rem}
.ps-windows b{font-size:11.5px;font-weight:700;color:#334155;background:#f1f5f9;border-radius:8px;padding:.2rem .5rem}
.ps-windows b em{font-style:normal;color:#64748b;font-weight:600;margin-right:.25rem}
.ps-ring{display:flex;align-items:center;gap:.9rem;margin-top:.45rem}
.ps-donut{flex-shrink:0;width:84px;height:84px;border-radius:50%;display:grid;place-items:center;
  background:conic-gradient(var(--a) calc(var(--p)*1%),#eef2f4 0);animation:ps-in .6s ease both}
.ps-donut b{width:62px;height:62px;border-radius:50%;background:#fff;display:grid;place-items:center;font-size:1.05rem;font-weight:800;color:#0c213c}
.ps-list{display:grid;gap:.3rem;font-size:12px;color:#334155;min-width:0;flex:1}
.ps-list div{display:grid;grid-template-columns:1fr auto;gap:.4rem;align-items:center}
.ps-list span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ps-mini{height:5px;border-radius:99px;background:#eef2f4;overflow:hidden;grid-column:1/-1}.ps-mini i{display:block;height:100%;background:var(--a);border-radius:99px}
.ps-pills{display:flex;gap:.35rem;flex-wrap:wrap;margin-top:.5rem}
.ps-pills b{font-size:11.5px;font-weight:700;padding:.18rem .5rem;border-radius:99px;background:color-mix(in srgb,var(--a) 12%,#fff);color:color-mix(in srgb,var(--a) 85%,#000)}
.ps-alert{display:inline-block;margin-top:.35rem;font-size:11px;font-weight:800;color:#b91c1c;background:#fef2f2;border-radius:99px;padding:.12rem .5rem}
.ps-foot{font-size:11.5px;color:#94a3b8}
@media(max-width:900px){.ps-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.ps-tile.wide{grid-column:span 2}}
</style>"""


def _trend(now: int, before: int) -> str:
    if before == 0 and now == 0:
        return "<small class='ps-flat'>no change</small>"
    if before == 0:
        return "<small class='ps-up'>new this month</small>"
    if before < 10:  # A percentage on a handful of bookings overstates the swing.
        cls = "ps-up" if now > before else "ps-down" if now < before else "ps-flat"
        words = f"up from {before}" if now > before else f"down from {before}" if now < before else "same as"
        return f"<small class='{cls}'>{words} the 30 days before</small>"
    change = (now - before) / before
    cls = "ps-up" if change > 0.02 else "ps-down" if change < -0.02 else "ps-flat"
    arrow = "▲" if change > 0.02 else "▼" if change < -0.02 else "●"
    return f"<small class='{cls}'>{arrow} {abs(change):.0%} vs previous 30 days</small>"


def render_portfolio_header(builder_name: str, city: str, project_count: int) -> None:
    st.html(SUMMARY_CSS + f"<div class='ps-head'><h1>Portfolio</h1><span class='ps-chip'>{html.escape(builder_name)}</span>"
            f"<span class='ps-chip city'>{html.escape(city)}</span></div>"
            f"<p class='ps-sub'>{project_count} {'project' if project_count == 1 else 'projects'} in this market. "
            "Track progress, follow-ups and buyer interest in one place.</p>")


def render_portfolio_summary(*, booking_dates: list[date], completion: list[tuple[str, int]], engaged: int, followups: int,
                             inventory: int, stages: dict[str, int], requests: list, live_campaigns: int,
                             campaign_enquiries: int) -> None:
    today = date.today()
    in_window = lambda days, offset=0: sum(offset <= (today - d).days < offset + days for d in booking_dates)  # noqa: E731
    last30, prev30 = in_window(30), in_window(30, 30)
    weeks = [in_window(7, 7 * w) for w in range(12, -1, -1)]
    peak = max(weeks) or 1
    bars = "".join(f"<i style='height:{max(6, n / peak * 100):.0f}%;animation-delay:{i * 0.04:.2f}s' title='{n} bookings'></i>"
                   for i, n in enumerate(weeks))
    windows = "".join(f"<b><em>{label}</em>{in_window(days)}</b>" for label, days in
                      [("Today", 1), ("7 days", 7), ("60 days", 60), ("90 days", 90)])
    average = round(sum(p for _, p in completion) / len(completion)) if completion else 0
    rows = "".join(f"<div><span>{html.escape(name)}</span><b>{pct}%</b><div class='ps-mini'><i style='width:{pct}%'></i></div></div>"
                   for name, pct in sorted(completion, key=lambda x: -x[1])[:3])
    open_requests = [r for r in requests if r.status in {"New", "Requested"}]
    upcoming = [r for r in requests if r.status == "Confirmed" and r.visit_date and r.visit_date >= today]
    won = sum(r.status == "Booked" for r in requests)
    stage_pills = "".join(f"<b>{html.escape(s)} · {n}</b>" for s, n in stages.items())
    tile = lambda accent, body, cls="", delay=0.0: (  # noqa: E731
        f"<div class='ps-tile {cls}' style='--a:{accent};animation-delay:{delay:.2f}s'>{body}</div>")
    st.html("<div class='ps-grid'>"
            + tile("#0d9488", f"<div class='ps-label'>Bookings, last 30 days <span>13 weeks</span></div>"
                   f"<div class='ps-big'>{last30}{_trend(last30, prev30)}</div><div class='ps-bars'>{bars}</div>"
                   f"<div class='ps-windows'>{windows}</div>", "wide")
            + tile("#6366f1", f"<div class='ps-label'>Construction progress</div><div class='ps-ring'>"
                   f"<div class='ps-donut' style='--p:{average}'><b>{average}%</b></div><div class='ps-list'>{rows}</div></div>", delay=0.05)
            + tile("#ea580c", f"<div class='ps-label'>Buyer requests <span>from Enquiries</span></div>"
                   f"<div class='ps-big'>{len(open_requests)}</div><div class='ps-note'>waiting for a reply</div>"
                   f"<div class='ps-pills'><b>{len(upcoming)} {'visit' if len(upcoming) == 1 else 'visits'} coming up</b><b>{won} won</b></div>", delay=0.1)
            + tile("#2563eb", f"<div class='ps-label'>Engaged leads <span>30 days</span></div><div class='ps-big'>{engaged}</div>"
                   f"<div class='ps-note'>with activity this month</div>", delay=0.15)
            + tile("#dc2626", f"<div class='ps-label'>Follow-ups due</div><div class='ps-big'>{followups}</div>"
                   + ("<span class='ps-alert'>Needs attention</span>" if followups else "<div class='ps-note'>All caught up</div>"), delay=0.2)
            + tile("#7c3aed", f"<div class='ps-label'>Units available <span>estimate</span></div><div class='ps-big'>{inventory:,}</div>"
                   f"<div class='ps-pills'>{stage_pills}</div>", delay=0.25)
            + tile("#db2777", f"<div class='ps-label'>Live campaigns <span>from Campaigns</span></div><div class='ps-big'>{live_campaigns}</div>"
                   f"<div class='ps-note'>{campaign_enquiries:,} enquiries from campaigns so far</div>", delay=0.3)
            + "</div>")
    st.html("<div class='ps-foot'>Bookings, units, leads and progress are sample figures for this demo. "
            "Buyer requests and campaigns come from your Enquiries and Campaigns pages.</div>")


# (kind, status reached, hours ago it came in, name, message, people)
_SAMPLE_REQUESTS = [
    ("visit", "Requested", 2, "Karthik Menon", "We'd like to see a 3 BHK show flat and the clubhouse.", 3),
    ("enquiry", "New", 0.2, "Meera Sharma", "Can you share the payment plan and approved banks?", 1),
    ("enquiry", "Details shared", 20, "Rahul Iyer", "What is the all-inclusive price for a 2 BHK, and when is possession?", 1),
    ("visit", "Confirmed", 30, "Ananya Rao", "Coming with my parents. Is there parking at the site office?", 4),
    ("enquiry", "Confirmed", 52, "Sanjay Kulkarni", "Looking for a higher floor, east facing.", 2),
    ("visit", "Negotiation", 96, "Divya Nair", "Interested in the corner unit we saw.", 2),
    ("visit", "Booked", 170, "Arjun Reddy", "", 2),
    ("enquiry", enq.CLOSED, 140, "Priya Gupta", "Is there anything under ₹1.2 Cr?", 1),
]


def ensure_sample_requests(db, builder: Builder, listings: pd.DataFrame) -> None:
    """Give a builder's board requests at every stage, once. Buyers aren't notified about these."""
    key = enq.builder_key(builder.name)
    if db.scalar(select(enq.CatalogEnquiry.id).where(enq.CatalogEnquiry.builder_key == key,
                                                    enq.CatalogEnquiry.contact_name.like("%(sample)%")).limit(1)):
        return
    own = listings[listings["builder_name"].map(enq.builder_key) == key] if not listings.empty else listings
    buyer = db.scalar(select(User).where(User.role == "buyer", ~User.email.like("demo.%")).order_by(User.id).limit(1))
    if own.empty or buyer is None:
        return
    rows = own.to_dict("records")
    now = datetime.utcnow()
    for i, (kind, reached, hours, name, message, people) in enumerate(_SAMPLE_REQUESTS):
        row = rows[i % len(rows)]
        first, last = name.lower().split()
        start = now - timedelta(hours=hours)
        flow = enq.FLOWS[kind]
        steps = [s for s in flow[1:]]
        target = [s.status for s in flow].index(reached) if reached != enq.CLOSED else 2
        visit_day = (start + timedelta(days=2)).date() if kind == "visit" or target >= 3 else None
        item = enq.CatalogEnquiry(
            buyer_id=buyer.id, listing_id=int(row["id"]), project_name=str(row["project_name"]),
            builder_name=str(row.get("builder_name") or builder.name), builder_key=key,
            locality=str(row.get("locality_slug") or "").replace("-", " ").title(), kind=kind,
            contact_name=f"{name} (sample)", phone=f"98{(i * 7919) % 100000000:08d}", email=f"{first}.{last}@example.com",
            message=message, visit_date=visit_day, visit_slot=enq.SLOTS[i % 3] if visit_day else "", visitors=people,
            status=reached, created_at=start, updated_at=start)
        db.add(item)
        db.flush()
        db.add(enq.EnquiryEvent(enquiry_id=item.id, actor="buyer", status_after=flow[0].status, created_at=start,
                                note="Site visit requested" if kind == "visit" else "Enquiry sent"))
        moment = start
        for step in steps[:target]:
            moment += timedelta(hours=max(0.3, hours / (target + 2)))
            db.add(enq.EnquiryEvent(enquiry_id=item.id, actor="builder", status_after=step.status, note=step.action, created_at=moment))
        if target >= 1 and kind == "visit":
            db.add(enq.EnquiryEvent(enquiry_id=item.id, actor="builder", status_after=item.status, created_at=moment,
                                    note="Information docket sent: Brochure, Floor plans, Price sheet, Payment plan"))
        if reached == "Confirmed" and kind == "visit":
            db.add(enq.EnquiryEvent(enquiry_id=item.id, actor="builder", status_after=item.status, created_at=moment,
                                    note=f"Cab booked: Sedan KA 05 MN {2200 + i}, pickup {enq.pickup_time(item)}"))
        if reached == enq.CLOSED:
            db.add(enq.EnquiryEvent(enquiry_id=item.id, actor="builder", status_after=enq.CLOSED, created_at=moment,
                                    note="Budget doesn't match"))
        item.updated_at = moment
    db.commit()

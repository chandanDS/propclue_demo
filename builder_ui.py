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
    ("New", {"New", "Requested"}, "#b45309", "#fff7ed"),
    ("Working", {"Contacted", "Details shared", "Visit offered", "Visit done", "Negotiation"}, "#1d4ed8", "#eff6ff"),
    ("Visit booked", {"Confirmed"}, "#6d28d9", "#f5f3ff"),
    ("Won or closed", {"Booked", enq.CLOSED}, "#047857", "#ecfdf5"),
]
CLOSE_REASONS = ["Budget doesn't match", "Bought elsewhere", "Not reachable", "Duplicate request", "Other"]
REPLY_WITHIN = timedelta(minutes=30)

CSS = """<style>
[class*="st-key-enq-card-"]{background:#fff;border:1px solid #e6eaee!important;border-radius:14px;padding:.75rem .85rem!important;gap:.4rem!important;box-shadow:0 1px 3px rgba(12,33,60,.05)}
.enq-col{display:flex;align-items:center;justify-content:space-between;padding:.45rem .7rem;border-radius:10px;font-weight:800;font-size:.85rem;margin-bottom:.4rem}
.enq-col span{font-size:.75rem;font-weight:800;background:#fff;border-radius:99px;padding:.05rem .5rem}
.enq-top{display:flex;justify-content:space-between;align-items:center;gap:.5rem}
.enq-kind{font-size:10.5px;font-weight:800;letter-spacing:.05em;text-transform:uppercase;padding:.15rem .45rem;border-radius:6px}
.enq-kind.visit{background:#f5f3ff;color:#6d28d9}.enq-kind.enquiry{background:#eff6ff;color:#1d4ed8}
.enq-age{font-size:11.5px;color:#8a949b}
.enq-due{font-size:10.5px;font-weight:800;color:#b91c1c;background:#fef2f2;border-radius:6px;padding:.1rem .4rem}
.enq-name{font-weight:800;color:#0c213c;margin-top:.15rem}
.enq-proj{font-size:12.5px;color:#4b5a63}
.enq-meta{font-size:12.5px;color:#334155;line-height:1.5}
.enq-msg{font-size:12.5px;color:#4b5a63;background:#f8fafb;border-radius:8px;padding:.35rem .5rem;font-style:italic}
.enq-steps{display:flex;gap:3px;margin-top:.15rem}.enq-steps i{flex:1;height:4px;border-radius:2px;background:#e5eaee}.enq-steps i.on{background:#1D9E75}
.enq-status{font-size:12px;font-weight:700;color:#0f7a5c}
.enq-tl{font-size:12px;color:#4b5a63;border-left:2px solid #d9e6e0;padding:.1rem 0 .1rem .6rem;margin:.15rem 0}
.enq-tl b{color:#18232b}
</style>"""


def _card(db, item: enq.CatalogEnquiry) -> None:
    flow = enq.FLOWS[item.kind]
    statuses = [s.status for s in flow]
    reached = statuses.index(item.status) + 1 if item.status in statuses else len(statuses)
    overdue = item.status == flow[0].status and datetime.utcnow() - item.created_at > REPLY_WITHIN
    visit = (f"<div class='enq-meta'>Visit: <b>{html.escape(enq.when_text(item))}</b> · {item.visitors} "
             f"{'person' if item.visitors == 1 else 'people'}</div>") if item.kind == "visit" else ""
    message = f"<div class='enq-msg'>“{html.escape(item.message[:180])}”</div>" if item.message else ""
    with st.container(key=f"enq-card-{item.id}"):
        st.html(
            f"<div class='enq-top'><span class='enq-kind {item.kind}'>{enq.ACTIVE_LABEL[item.kind]}</span>"
            f"{'<span class=enq-due>Reply due</span>' if overdue else ''}<span class='enq-age'>{enq.age_text(item.created_at)}</span></div>"
            f"<div class='enq-name'>{html.escape(item.contact_name)}</div>"
            f"<div class='enq-proj'>{html.escape(item.project_name)} · {html.escape(item.locality)}</div>"
            f"<div class='enq-meta'>{html.escape(item.phone)} · {html.escape(item.email)}</div>{visit}{message}"
            f"<div class='enq-steps'>{''.join('<i class=on></i>' if i < reached else '<i></i>' for i in range(len(statuses)))}</div>"
            f"<div class='enq-status'>{html.escape(item.status)}</div>")
        step = enq.next_step(item) if item.status != enq.CLOSED else None
        with st.container(horizontal=True, gap="small"):
            if step and st.button(step.action, key=f"enq-next-{item.id}", type="primary", width="stretch"):
                enq.advance(db, item)
                st.toast(f"{item.contact_name} has been told: {step.buyer_title.format(builder=item.builder_name, project=item.project_name)}.",
                         icon=":material/notifications_active:")
                st.rerun()
            if item.status not in {enq.CLOSED, "Booked"}:
                with st.popover("Close", icon=":material/close:", width="content"):
                    reason = st.selectbox("Why are you closing it?", CLOSE_REASONS, key=f"enq-reason-{item.id}")
                    if st.button("Close request", key=f"enq-close-{item.id}", type="primary"):
                        enq.close(db, item, reason)
                        st.rerun()
        if item.status != enq.CLOSED:
            _care(db, item)
        with st.expander("Timeline", icon=":material/timeline:"):
            for event in enq.events(db, item.id):
                who = "Buyer" if event.actor == "buyer" else "Your team"
                st.html(f"<div class='enq-tl'><b>{html.escape(event.status_after)}</b> · {who} · "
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
    upcoming = [i for i in items if i.kind == "visit" and i.status == "Confirmed" and i.visit_date and i.visit_date >= date.today()]
    metrics = st.columns(4)
    metrics[0].metric("Waiting for a reply", sum(i.status in {"New", "Requested"} for i in items), border=True)
    metrics[1].metric("Visits booked", len(upcoming), border=True)
    metrics[2].metric("In progress", sum(i.status in COLUMNS[1][1] for i in items), border=True)
    metrics[3].metric("Booked", sum(i.status == "Booked" for i in items), border=True)
    if not items:
        st.info("No requests yet. When buyers send an enquiry or ask for a site visit on your projects, they show up here. "
                "Use **Add a sample request** to try the workflow now.", icon=":material/inbox:")
        return
    columns = st.columns(len(COLUMNS), gap="small")
    for column, (title, statuses, fg, bg) in zip(columns, COLUMNS):
        in_column = [i for i in shown if i.status in statuses]
        with column:
            st.html(f"<div class='enq-col' style='color:{fg};background:{bg}'>{title}<span>{len(in_column)}</span></div>")
            for item in in_column:
                _card(db, item)
    st.caption("This is a simulation of the sales workflow. Buyers get in-app notifications only; no SMS, email or call is sent.")

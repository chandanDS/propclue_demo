"""Where a builder keeps the projects buyers see: details, units and prices, photos, floor plans, 3D,
documents, and whether each one is live.

Not connected to the buyer side yet: Search and the project pop-up still read the PropClue catalogue.
Saved details and the Active switch are stored; uploaded files are previewed but not kept.
"""
from __future__ import annotations

import html
import json
from datetime import datetime

import pandas as pd
import streamlit as st
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

import enquiries as enq
from database import Base, Builder
from gallery import project_photos

STAGES = ["New launch", "Under construction", "Ready to move", "Completed"]
TYPES = ["Apartment", "Villa", "Plot", "Row house", "Commercial"]
AMENITIES = ["Swimming pool", "Gym", "Clubhouse", "Children's play area", "Jogging track", "Landscaped gardens",
             "Indoor games", "Co-working lounge", "EV charging", "Power backup", "24x7 security", "Rainwater harvesting",
             "Party hall", "Sports courts", "Pet park", "Senior citizen zone"]
BANKS = ["SBI", "HDFC Bank", "ICICI Bank", "Axis Bank", "Kotak Mahindra Bank", "LIC Housing Finance", "Bank of Baroda", "PNB Housing"]
DOCUMENTS = ["RERA certificate", "Building plan approval", "Commencement certificate", "Environmental clearance",
             "Title deed", "Occupancy certificate", "Payment plan", "Specifications"]
PHOTO_TYPES = ["jpg", "jpeg", "png", "webp"]
MODEL_TYPES = ["glb", "gltf", "fbx", "obj", "usdz"]


class PortfolioListing(Base):
    __tablename__ = "portfolio_listings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    builder_id: Mapped[int] = mapped_column(ForeignKey("builders.id"), index=True)
    listing_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # the catalogue project it describes
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="Draft")  # Active, Inactive, Draft
    data_json: Mapped[str] = mapped_column(Text, default="{}")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


CSS = """<style>
.pe-head{display:flex;align-items:end;justify-content:space-between;gap:1rem;margin-top:1.4rem}
.pe-head h2{margin:0;font-size:1.35rem;font-weight:800;color:#0c213c;letter-spacing:-.02em}
.pe-head p{margin:.2rem 0 0;color:#64748b;font-size:13.5px}
[class*="st-key-pe-card-"]{background:#fff;border:1px solid #e8edf1!important;border-radius:16px;padding:0 .85rem .75rem!important;gap:.4rem!important;overflow:hidden;
  box-shadow:0 6px 16px rgba(12,33,60,.06);transition:transform .18s ease,box-shadow .18s ease}
[class*="st-key-pe-card-"]:hover{transform:translateY(-2px);box-shadow:0 14px 28px rgba(12,33,60,.10)}
.pe-ph{position:relative;height:130px;margin:0 -.85rem .2rem;background:#e9eef2 center/cover no-repeat}
.pe-ph span{position:absolute;left:.6rem;top:.6rem;font-size:10.5px;font-weight:800;padding:.18rem .5rem;border-radius:99px}
.pe-ph span.Active{background:#ecfdf5;color:#047857}.pe-ph span.Inactive{background:#f1f5f9;color:#475569}.pe-ph span.Draft{background:#fff7ed;color:#c2410c}
.pe-ph em{position:absolute;right:.6rem;bottom:.6rem;font-style:normal;font-size:10.5px;font-weight:700;color:#fff;background:rgba(12,33,60,.75);padding:.15rem .45rem;border-radius:6px}
.pe-name{font-weight:800;color:#0c213c;padding-top:.15rem}
.pe-sub{font-size:12px;color:#64748b}
.pe-meter{display:flex;align-items:center;gap:.5rem;font-size:11.5px;font-weight:700;color:#334155}
.pe-meter div{flex:1;height:6px;border-radius:99px;background:#eef2f4;overflow:hidden}.pe-meter i{display:block;height:100%;border-radius:99px}
.pe-miss{font-size:11.5px;color:#b45309}
.pe-act{display:flex;gap:.3rem;flex-wrap:wrap}
.pe-act b{font-size:11px;font-weight:700;padding:.15rem .5rem;border-radius:99px}
.pe-act .r{background:#fff7ed;color:#c2410c}.pe-act .v{background:#f5f3ff;color:#6d28d9}.pe-act .c{background:#fdf2f8;color:#be185d}
.pe-act .q{background:#f1f5f9;color:#64748b}
.pe-steps{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:.5rem;margin:.2rem 0 .6rem}
.pe-step{border:1px solid #e8edf1;border-radius:12px;padding:.5rem .6rem;font-size:12px;color:#334155;background:#fff}
.pe-step b{display:block;font-size:11px;letter-spacing:.06em;text-transform:uppercase;color:#64748b}
.pe-step.ok b{color:#047857}.pe-step.todo b{color:#c2410c}
</style>"""


def _details(row: dict) -> dict:
    details = row.get("demo_details")
    if isinstance(details, str):
        try:
            details = json.loads(details)
        except ValueError:
            details = None
    return details if isinstance(details, dict) else {}


def _prefill(row: dict) -> dict:
    """Start from what the catalogue already knows, so the builder edits instead of retyping."""
    d = _details(row)
    configs = d.get("configurations") or ["2 BHK", "3 BHK"]
    sizes = [int(x) for x in str(d.get("carpet_area_sqft") or "").replace(",", "").split() if x.isdigit()]
    low = row.get("price_min") if pd.notna(row.get("price_min")) else None
    high = row.get("price_max") if pd.notna(row.get("price_max")) else None
    units = []
    for i, config in enumerate(configs):
        share = i / max(1, len(configs) - 1) if len(configs) > 1 else 0
        units.append({"Configuration": config,
                      "Carpet area (sq ft)": int(sizes[0] + (sizes[-1] - sizes[0]) * share) if sizes else None,
                      "Price from (₹ L)": round((low + ((high or low) - low) * share) / 1e5) if low else None,
                      "Units available": None})
    possession = row.get("possession_date")
    status = str(row.get("construction_status") or "").replace("_", " ").capitalize()
    rera = str(row.get("rera_number") or "")
    return {
        "city": str(row.get("city_slug") or ""), "latitude": None, "longitude": None,
        "name": str(row.get("project_name") or ""), "type": str(row.get("project_type") or "apartment").replace("_", " ").capitalize(),
        "stage": status if status in STAGES else "Under construction",
        "rera": "" if "DEMO" in rera.upper() else rera,
        "possession": str(possession) if possession is not None and pd.notna(possession) else "",
        "address": str(row.get("address") or ""), "locality": str(row.get("locality_slug") or "").replace("-", " ").title(),
        "land_acres": d.get("total_land_acres"), "towers": d.get("towers"), "floors": str(d.get("floors") or ""),
        "units_total": int(row["units"]) if pd.notna(row.get("units")) else None,
        "description": "", "units": units,
        "amenities": [a for a in (d.get("amenities") or []) if isinstance(a, str)],
        "banks": [b for b in (d.get("approved_banks") or []) if isinstance(b, str)],
        "maintenance": str(d.get("maintenance_per_sqft") or ""),
        "photos": [], "floor_plans": [], "model_3d": [], "brochure": [], "documents": {}, "video_url": "", "tour_url": "",
        "show_price": True, "take_visits": True, "take_enquiries": True, "featured": False,
    }


def ensure_listings(db, builder: Builder, listings: pd.DataFrame) -> None:
    own, _ = enq.own_listings(listings, builder)
    if own is None:
        return
    known = set(db.scalars(select(PortfolioListing.listing_id).where(PortfolioListing.builder_id == builder.id)).all())
    added = False
    for row in own.to_dict("records"):
        if int(row["id"]) not in known:
            db.add(PortfolioListing(builder_id=builder.id, listing_id=int(row["id"]), name=str(row["project_name"]),
                                    status="Active", data_json=json.dumps(_prefill(row), default=str)))
            added = True
    if added:
        db.commit()


def completeness(data: dict, photo_count: int) -> tuple[int, list[str]]:
    checks = [("Basics", bool(data.get("name") and data.get("stage") and data.get("locality"))),
              ("RERA number", bool(data.get("rera"))), ("Units and prices", bool(data.get("units"))),
              ("Amenities", len(data.get("amenities") or []) >= 3), ("Photos", photo_count >= 6),
              ("Floor plans", bool(data.get("floor_plans"))), ("3D model", bool(data.get("model_3d"))),
              ("Brochure", bool(data.get("brochure"))), ("RERA certificate", "RERA certificate" in (data.get("documents") or {}))]
    done = sum(ok for _, ok in checks)
    return round(100 * done / len(checks)), [name for name, ok in checks if not ok]


def _names(files) -> list[str]:
    return [f.name for f in (files or [])]


@st.dialog("Project details", width="large", icon=":material/edit_note:")
def _editor(db, item_id: int | None, builder_id: int, photos_by_listing: dict) -> None:
    item = db.get(PortfolioListing, item_id) if item_id else None
    data = json.loads(item.data_json) if item else _prefill({})
    current_photos = project_photos(item.listing_id, photos_by_listing.get(item.listing_id, []))[0] if item and item.listing_id else []
    k = f"pe-{item_id or 'new'}"
    st.caption("Everything here is what buyers will see on the project page: details, photos, floor plans and the 3D view.")
    tabs = st.tabs(["Basics", "Units and prices", "Amenities", "Photos", "Floor plans and 3D", "Documents", "What buyers see"])
    with tabs[0]:
        a, b = st.columns(2)
        data["name"] = a.text_input("Project name", data.get("name", ""), key=f"{k}-name")
        data["type"] = b.selectbox("Type", TYPES, index=TYPES.index(data.get("type")) if data.get("type") in TYPES else 0, key=f"{k}-type")
        a, b, c = st.columns(3)
        data["stage"] = a.selectbox("Stage", STAGES, index=STAGES.index(data.get("stage")) if data.get("stage") in STAGES else 1, key=f"{k}-stage")
        data["possession"] = b.text_input("Possession", data.get("possession", ""), placeholder="For example: Dec 2027", key=f"{k}-poss")
        data["rera"] = c.text_input("RERA number", data.get("rera", ""), key=f"{k}-rera")
        a, b = st.columns(2)
        data["locality"] = a.text_input("Area", data.get("locality", ""), key=f"{k}-loc")
        data["address"] = b.text_input("Site address", data.get("address", ""), key=f"{k}-addr")
        a, b, c, d = st.columns(4)
        data["land_acres"] = a.number_input("Land (acres)", 0.0, 1000.0, float(data.get("land_acres") or 0), 0.5, key=f"{k}-land")
        data["towers"] = b.number_input("Towers", 0, 100, int(data.get("towers") or 0), key=f"{k}-towers")
        data["floors"] = c.text_input("Floors", data.get("floors", ""), placeholder="G + 22", key=f"{k}-floors")
        data["units_total"] = d.number_input("Total units", 0, 20000, int(data.get("units_total") or 0), key=f"{k}-units")
        data["description"] = st.text_area("About the project", data.get("description", ""), height=100, max_chars=2000,
                                           placeholder="What makes it a good home: the layout, the views, the neighbourhood.", key=f"{k}-desc")
    with tabs[1]:
        st.caption("One row per unit type. Add or remove rows as needed.")
        units = st.data_editor(pd.DataFrame(data.get("units") or [], columns=["Configuration", "Carpet area (sq ft)", "Price from (₹ L)", "Units available"]),
                               num_rows="dynamic", width="stretch", key=f"{k}-unitsed", hide_index=True,
                               column_config={"Configuration": st.column_config.SelectboxColumn(options=["1 BHK", "2 BHK", "2.5 BHK", "3 BHK", "3.5 BHK", "4 BHK", "5 BHK", "Villa", "Plot"])})
        data["units"] = json.loads(units.to_json(orient="records"))
        data["maintenance"] = st.text_input("Maintenance per sq ft each month", data.get("maintenance", ""), placeholder="₹4", key=f"{k}-maint")
    with tabs[2]:
        data["amenities"] = st.pills("Amenities", sorted(set(AMENITIES) | set(data.get("amenities") or [])), selection_mode="multi",
                                     default=data.get("amenities") or [], key=f"{k}-amen")
        data["banks"] = st.pills("Banks that have approved the project", sorted(set(BANKS) | set(data.get("banks") or [])),
                                 selection_mode="multi", default=data.get("banks") or [], key=f"{k}-banks")
    with tabs[3]:
        if current_photos:
            st.caption(f"{len(current_photos)} photos are on the project page now.")
            cols = st.columns(6)
            for i, photo in enumerate(current_photos[:12]):
                cols[i % 6].image(photo["thumb"], caption=photo["label"], width="stretch")
        new_photos = st.file_uploader("Add photos", type=PHOTO_TYPES, accept_multiple_files=True, key=f"{k}-photos",
                                      help="Exterior, show flat, amenities and views. At least 10 photos works best.")
        if new_photos:
            cols = st.columns(6)
            for i, f in enumerate(new_photos):
                cols[i % 6].image(f, caption=f.name, width="stretch")
        data["photos"] = sorted(set(data.get("photos") or []) | set(_names(new_photos)))
    with tabs[4]:
        a, b = st.columns(2)
        plans = a.file_uploader("Floor plans", type=PHOTO_TYPES + ["pdf"], accept_multiple_files=True, key=f"{k}-plans",
                                help="One per unit type. Images or PDF.")
        model = b.file_uploader("3D model", type=MODEL_TYPES, accept_multiple_files=True, key=f"{k}-model",
                                help="A .glb or .gltf file shows in the project's 3D view. FBX, OBJ and USDZ also work.")
        data["floor_plans"] = sorted(set(data.get("floor_plans") or []) | set(_names(plans)))
        data["model_3d"] = sorted(set(data.get("model_3d") or []) | set(_names(model)))
        if data["floor_plans"] or data["model_3d"]:
            st.caption("Added: " + ", ".join(data["floor_plans"] + data["model_3d"]))
        a, b = st.columns(2)
        data["video_url"] = a.text_input("Walkthrough video link", data.get("video_url", ""), placeholder="YouTube or Vimeo link", key=f"{k}-video")
        data["tour_url"] = b.text_input("Virtual tour link", data.get("tour_url", ""), placeholder="Matterport or similar", key=f"{k}-tour")
    with tabs[5]:
        brochure = st.file_uploader("Brochure", type=["pdf"], key=f"{k}-brochure")
        if brochure:
            data["brochure"] = [brochure.name]
        documents = dict(data.get("documents") or {})
        for doc in DOCUMENTS:
            left, right = st.columns([2, 3])
            left.markdown(f"**{doc}**" + (f"  \n:green[Added: {html.escape(documents[doc])}]" if doc in documents else ""))
            up = right.file_uploader(doc, type=["pdf"] + PHOTO_TYPES, key=f"{k}-doc-{doc}", label_visibility="collapsed")
            if up:
                documents[doc] = up.name
        data["documents"] = documents
    with tabs[6]:
        status = st.segmented_control("Status", ["Active", "Inactive"], default=item.status if item and item.status in {"Active", "Inactive"} else "Inactive",
                                      key=f"{k}-status", required=True)
        st.caption("Active projects show in Search, on the map and in Compare. Inactive ones are hidden from buyers but kept here.")
        a, b = st.columns(2)
        data["show_price"] = a.toggle("Show prices", data.get("show_price", True), key=f"{k}-showprice")
        data["take_visits"] = b.toggle("Take site visit requests", data.get("take_visits", True), key=f"{k}-visits")
        data["take_enquiries"] = a.toggle("Take enquiries", data.get("take_enquiries", True), key=f"{k}-enq")
        data["featured"] = b.toggle("Feature this project", data.get("featured", False), key=f"{k}-feat")
    score, missing = completeness(data, len(current_photos) + len(data.get("photos") or []))
    st.progress(score / 100, text=f"{score}% complete" + (f" · still to add: {', '.join(missing).lower()}" if missing else ""))
    st.caption("This demo saves the details and status. Uploaded files are previewed but not stored yet.")
    left, right = st.columns(2)
    if left.button("Cancel", key=f"{k}-cancel", width="stretch"):
        st.rerun()
    if right.button("Save", type="primary", icon=":material/save:", key=f"{k}-save", width="stretch", disabled=not data.get("name")):
        if item is None:
            item = PortfolioListing(builder_id=builder_id, name=data["name"])
            db.add(item)
        item.name, item.status = data["name"], status or "Inactive"
        item.data_json, item.updated_at = json.dumps(data, default=str), datetime.utcnow()
        db.commit()
        st.toast(f"{item.name} saved.", icon=":material/check_circle:")
        st.rerun()


def _activity(db, builder: Builder) -> dict[str, dict]:
    """Per project: open buyer requests, visits booked and campaign enquiries so far."""
    from campaign_studio import SocialCampaign, live_numbers

    out: dict[str, dict] = {}
    for r in enq.builder_requests(db, builder):
        row = out.setdefault(r.project_name.casefold(), {"requests": 0, "visits": 0, "campaign": 0})
        row["requests"] += r.status in {"New", "Requested"}
        row["visits"] += r.status == "Confirmed"
    for c in db.scalars(select(SocialCampaign).where(SocialCampaign.builder_id == builder.id)).all():
        if c.status != "Draft":
            row = out.setdefault(c.project_name.casefold(), {"requests": 0, "visits": 0, "campaign": 0})
            row["campaign"] += int(live_numbers(c)["Enquiries"].sum())
    return out


def _activity_row(a: dict) -> str:
    chips = []
    if a.get("requests"):
        chips.append(f"<b class='r'>{a['requests']} waiting for a reply</b>")
    if a.get("visits"):
        chips.append(f"<b class='v'>{a['visits']} {'visit' if a['visits'] == 1 else 'visits'} booked</b>")
    if a.get("campaign"):
        chips.append(f"<b class='c'>{a['campaign']} campaign enquiries</b>")
    return "<div class='pe-act'>" + ("".join(chips) or "<b class='q'>No buyer activity yet</b>") + "</div>"


def render_portfolio_editor(db, builder: Builder, listings: pd.DataFrame, photos_by_listing: dict) -> None:
    ensure_listings(db, builder, listings)
    st.html(CSS)
    items = db.scalars(select(PortfolioListing).where(PortfolioListing.builder_id == builder.id)
                       .order_by(PortfolioListing.status, PortfolioListing.name)).all()
    with st.container(horizontal=True, vertical_alignment="bottom"):
        st.html("<div class='pe-head'><div><h2>Your listings</h2><p>What buyers see for each project: details, prices, photos, "
                "floor plans and the 3D view. Switch a project off to hide it from buyers.</p></div></div>")
        st.space("stretch")
        if st.button("Add a project", icon=":material/add:", type="primary", key="pe-add"):
            _editor(db, None, builder.id, photos_by_listing)
    activity = _activity(db, builder)
    active = sum(i.status == "Active" for i in items)
    st.caption(f"{active} of {len(items)} projects are live for buyers."
               + (" " + enq.STAND_IN_NOTE if enq.own_listings(listings, builder)[1] else ""))
    if not items:
        st.info("No projects yet. Use Add a project to create your first listing.")
        return
    cols = st.columns(3, gap="medium")
    for index, item in enumerate(items):
        data = json.loads(item.data_json or "{}")
        photos = project_photos(item.listing_id, photos_by_listing.get(item.listing_id, []))[0] if item.listing_id else []
        score, missing = completeness(data, len(photos) + len(data.get("photos") or []))
        colour = "#059669" if score >= 80 else "#d97706" if score >= 50 else "#dc2626"
        cover = photos[0]["thumb"] if photos else ""
        with cols[index % 3]:
            with st.container(key=f"pe-card-{item.id}"):
                st.html(f"<div class='pe-ph' style=\"background-image:url('{html.escape(cover, quote=True)}')\">"
                        f"<span class='{item.status}'>{item.status}</span><em>{len(photos) + len(data.get('photos') or [])} photos</em></div>"
                        f"<div class='pe-name'>{html.escape(item.name)}</div>"
                        f"<div class='pe-sub'>{html.escape(data.get('locality') or 'Area not set')} · {html.escape(data.get('stage') or '')}"
                        f" · {len(data.get('units') or [])} unit types</div>"
                        f"<div class='pe-meter'><div><i style='width:{score}%;background:{colour}'></i></div>{score}%</div>"
                        + (f"<div class='pe-miss'>To add: {html.escape(', '.join(missing[:3]).lower())}{'…' if len(missing) > 3 else ''}</div>" if missing else "")
                        + _activity_row(activity.get(item.name.casefold(), {})))
                with st.container(horizontal=True, vertical_alignment="center"):
                    live = st.toggle("Live for buyers", value=item.status == "Active", key=f"pe-live-{item.id}")
                    if live != (item.status == "Active"):
                        item.status, item.updated_at = ("Active" if live else "Inactive"), datetime.utcnow()
                        db.commit()
                        st.rerun()
                    st.space("stretch")
                    if st.button("Edit details", icon=":material/edit:", key=f"pe-edit-{item.id}"):
                        _editor(db, item.id, builder.id, photos_by_listing)

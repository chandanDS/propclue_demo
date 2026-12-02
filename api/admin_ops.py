"""Admin routes: platform counts, audit log, data coverage, pipeline status (read-only), markets,
and the demo data reset. Ported from app.py show_admin, show_coverage and show_market.
"""
from __future__ import annotations

import os

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import auth
import database
import enquiries as enq
from database import AuditLog, DataSource, Event, Lead, Project, User

from .builder_common import catalog, city_labels, iso
from .deps import COOKIE, db, role

router = APIRouter()
ADMIN = role("admin")
RESET_WORD = "RESET"


@router.get("/admin/platform")
def platform(user: User = Depends(ADMIN), session: Session = Depends(db)) -> dict:
    roles = session.execute(select(User.role, func.count(User.id)).group_by(User.role)).all()
    audits = session.scalars(select(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(50)).all()
    actors = {u.id: u.name for u in session.scalars(select(User).where(User.id.in_({a.actor_id for a in audits if a.actor_id})))}
    from app_config import demo_mode
    return {
        "demo_mode": demo_mode(),
        "counts": {"buyers": session.scalar(select(func.count(User.id)).where(User.role == "buyer")) or 0,
                   "projects": session.scalar(select(func.count(Project.id))) or 0,
                   "events": session.scalar(select(func.count(Event.id))) or 0,
                   "leads": session.scalar(select(func.count(Lead.id))) or 0,
                   "requests": session.scalar(select(func.count(enq.CatalogEnquiry.id))) or 0},
        "roles": [{"role": r, "accounts": n} for r, n in sorted(roles)],
        "audit": [{"id": a.id, "action": a.action, "detail": a.detail, "actor": actors.get(a.actor_id, "System"),
                   "at": iso(a.created_at)} for a in audits],
        "database": "local SQLite file" if database.DB_URL.startswith("sqlite") else "configured database",
        "reset_word": RESET_WORD,
        "reset_deletes": ["Every account, password and sign-in session, including yours",
                          "Buyer requests, enquiries, notifications and their timelines",
                          "Favourites, saved areas, saved searches, comparisons and buyer profiles",
                          "Builder listings, social campaigns, leads, lead history and inventory updates",
                          "Consent records and this audit log"],
    }


class ResetBody(BaseModel):
    confirm: str


@router.post("/admin/reset-demo")
def reset_demo(body: ResetBody, request: Request, response: Response, user: User = Depends(ADMIN),
               session: Session = Depends(db)) -> dict:
    """Drop every app table and seed the synthetic demo again. The pipeline and catalogue data
    are separate databases and are not touched."""
    from app_config import demo_mode
    if not demo_mode():
        raise HTTPException(403, "Demo reset is disabled outside explicit demo mode.")
    if user.role != "admin":
        raise HTTPException(403, "Only admins can reset the demo data.")
    if body.confirm.strip() != RESET_WORD:
        raise HTTPException(400, f"Type {RESET_WORD} to confirm the reset.")
    database.reset_demo_data(session)
    session.expire_all()
    enq.ensure_demo_builder(session)
    password = os.environ.get("PROPCLUE_DEMO_PASSWORD", "")
    if password:
        auth.ensure_demo_credentials(session, password, os.environ.get("PROPCLUE_DEMO_ACCOUNTS", ""))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True, "message": "Demo data is reset. Sign in again to continue."}


@router.get("/admin/data-sources")
def data_sources(user: User = Depends(ADMIN), session: Session = Depends(db)) -> dict:
    rows = session.scalars(select(DataSource).order_by(DataSource.priority, DataSource.dataset)).all()
    items = [{"dataset": x.dataset, "category": x.category, "source": x.source_name, "type": x.source_type,
              "coverage": x.coverage, "licensing": x.licensing_status, "verification": x.verification_status,
              "priority": x.priority, "substitute": x.demo_substitute} for x in rows]
    return {"items": items, "tracked": len(items),
            "synthetic": sum(i["type"].lower() == "synthetic" for i in items), "connected": _connected_sources()}


def _connected_sources() -> list[dict]:
    """Outside sources the pipelines load today: active, with data, and not PropClue's own."""
    try:
        from pipelines import status
        from pipelines.sources import ALL
        doc = status.export(ALL, runs_per_source=0, jobs=0)
    except Exception:  # the pipeline database is down: say nothing rather than guess
        return []
    return [{"name": x["name"], "licence": x["licence"], "facts": x["current_facts"]} for x in doc["sources"]
            if x["status"] == "active" and x["current_facts"] and not x["licence"].startswith("Ours")]


@router.get("/admin/pipelines")
def pipelines_status(user: User = Depends(ADMIN)) -> dict:
    """The pipeline dashboard document, read-only. Empty when the pipeline database is down."""
    try:
        from pipelines import ondemand, status
        from pipelines.sources import ALL
        doc = status.export(ALL + [ondemand.CONTEXT], runs_per_source=3, jobs=10)
    except Exception as exc:
        return {"available": False, "reason": f"The pipeline database isn't reachable ({type(exc).__name__})."}
    return {"available": True, "generated_at": doc["generated_at"], "job_counts": doc["job_counts"],
            "sources": [{"id": s["id"], "name": s["name"], "owner": s["owner"], "licence": s["licence"],
                         "status": s["status"], "freshness": s["freshness"], "current_facts": s["current_facts"],
                         "last_run": (s["runs"][0] if s["runs"] else None)} for s in doc["sources"]],
            "schema": [{"entity": e["entity"], "label": e["label"], "count": e["count"],
                        "filled": round(sum(f["pct"] for f in e["fields"]) / len(e["fields"])) if e["fields"] else 0}
                       for e in doc["schema"]]}


# ---------- Markets ----------

def _float(value) -> float | None:
    try:
        v = float(value)
        return None if v != v else v
    except (TypeError, ValueError):
        return None


@router.get("/admin/markets")
def markets(market: str = Query("", max_length=60), area: str = Query("", max_length=180),
            user: User = Depends(ADMIN)) -> dict:
    localities, listings, ok = catalog()
    if not ok:
        raise HTTPException(503, "The PropClue catalogue isn't reachable right now. Try again in a minute.")
    labels = city_labels(localities, listings)
    slugs = sorted(labels, key=lambda s: labels[s].casefold())
    market = market if market in labels else ("bangalore" if "bangalore" in labels else (slugs[0] if slugs else ""))
    areas = localities[localities["city_slug"] == market].sort_values("name")
    projects = listings[listings["city_slug"] == market]
    active = projects["locality_match_slug"].dropna().value_counts().to_dict() if not projects.empty else {}
    supply = []
    for row in areas.to_dict("records"):
        supply.append({"slug": str(row["slug"]), "name": str(row["name"]), "active_listings": int(active.get(row["slug"], 0)),
                       "score": _float(row.get("composite_score")), "connectivity": _float(row.get("connectivity_score")),
                       "lifestyle": _float(row.get("lifestyle_score")), "realestate": _float(row.get("realestate_score")),
                       "tier": str(row.get("data_tier") or "")})
    prices = []
    for slug, group in projects.groupby("locality_match_slug") if not projects.empty else []:
        values = pd.concat([group["price_min"], group["price_max"]]).dropna()
        if not values.empty:
            prices.append({"slug": slug, "name": next((s["name"] for s in supply if s["slug"] == slug), slug),
                           "projects": len(group), "low": float(values.min()), "high": float(values.max())})
    prices.sort(key=lambda p: -p["high"])
    focus = None
    pick = area if area in set(areas["slug"]) else (max(supply, key=lambda s: s["active_listings"])["slug"] if supply else "")
    if pick:
        row = areas[areas["slug"] == pick].iloc[0].to_dict()
        try:
            from source_data import load_area_dna
            doc = load_area_dna(pick, str(row.get("mongodb_id") or "")) or {}
        except Exception:
            doc = {}
        real = doc.get("real_estate") if isinstance(doc.get("real_estate"), dict) else {}
        conn = doc.get("connectivity") if isinstance(doc.get("connectivity"), dict) else {}
        gaps = doc.get("gap_analysis") if isinstance(doc.get("gap_analysis"), dict) else {}
        meta = doc.get("meta") if isinstance(doc.get("meta"), dict) else {}
        rows = projects[projects["locality_match_slug"] == pick]
        focus = {
            "slug": pick, "name": str(row["name"]), "has_document": bool(doc),
            "quality": meta.get("data_quality") or "Not specified", "updated": str(meta.get("last_updated") or "") or None,
            "price_psf": _float(real.get("avg_sale_psf_apartment")), "trend_6m": _float(real.get("price_trend_pct_6m")),
            "rental_yield": _float(real.get("rental_yield")), "metro": conn.get("nearest_metro_station"),
            "metro_km": _float(conn.get("nearest_metro_distance_km")),
            "builder_note": gaps.get("builder_recommendation"), "buyer_note": gaps.get("b2c_recommendation"),
            "listings": [{"id": int(r["id"]), "project": str(r["project_name"]), "builder": str(r["builder_name"] or ""),
                          "type": str(r["project_type"] or ""), "low": _float(r["price_min"]), "high": _float(r["price_max"]),
                          "status": str(r["construction_status"] or ""), "updated": str(r["updated_at"])[:10]}
                         for r in rows.to_dict("records")],
        }
    return {"markets": [{"slug": s, "label": labels[s]} for s in slugs], "market": market,
            "counts": {"areas": len(supply), "listings": int(len(projects)),
                       "matched": int(sum(active.values())), "builders": int(projects["builder_name"].nunique()) if not projects.empty else 0},
            "supply": sorted(supply, key=lambda s: (-s["active_listings"], s["name"])), "prices": prices, "focus": focus}

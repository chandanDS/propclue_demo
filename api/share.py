"""Link previews (T58). WhatsApp, LinkedIn and other link-preview bots don't run JavaScript, so
nginx sends them here instead of the app. We return the app's own index.html with the title and
description filled in for the place, project or comparison in the link.

    /map?at=locality:bangalore-hsr-layout   ->  "HSR Layout, Bangalore · PropClue"
    /projects/12                             ->  the project, its builder and price range
    /compare?areas=a,b                       ->  "Compare A and B"
"""
from __future__ import annotations

import html
import os
import re
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from . import geo

router = APIRouter(prefix="/api")

SITE = "https://demo.propclue.com"
DEFAULT_TITLE = "PropClue: know the neighbourhood before you buy the home"
DEFAULT_TEXT = "Schools, hospitals, metro, prices and homes for any ward, locality or project in India's big cities."
LEVEL = {"state": "State", "district": "District", "corporation": "City corporation", "ward": "Ward"}
SHELL = ("<!doctype html><html lang=\"en\"><head><meta charset=\"UTF-8\" /><title>PropClue</title>"
         "<meta property=\"og:title\" content=\"\" /><meta property=\"og:description\" content=\"\" />"
         "<meta name=\"description\" content=\"\" /></head><body></body></html>")


def _index() -> str:
    """The deployed app's index.html: PROPCLUE_WEB_ROOT, nginx's root on the VM, or a local build."""
    roots = [os.environ.get("PROPCLUE_WEB_ROOT"), "/var/www/propclue-demo",
             Path(__file__).resolve().parent.parent / "web" / "dist"]
    for root in roots:
        if root:
            try:
                return (Path(root) / "index.html").read_text()
            except OSError:
                continue
    return SHELL


def _rupees(value) -> str | None:
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    if n >= 1e7:
        return f"₹{n / 1e7:.2f} Cr".replace(".00 ", " ")
    if n >= 1e5:
        return f"₹{n / 1e5:.0f} L"
    return f"₹{n:,.0f}"


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def describe(path: str, query: dict[str, str]) -> tuple[str, str]:
    """Title and description for a shared link. Falls back to the site's own."""
    try:
        if path.startswith("projects/"):
            from . import buyer_data
            item = buyer_data.listing(int(path.split("/")[1]))
            if item:
                low, high = _rupees(item.get("price_min")), _rupees(item.get("price_max"))
                price = f"{low} to {high}" if low and high and low != high else (low or high)
                parts = [p for p in (f"By {item['builder']}" if item.get("builder") else None,
                                     f"{item.get('locality')}, {item.get('city')}" if item.get("locality") else item.get("city"),
                                     price, ", ".join(item.get("configurations") or []) or None) if p]
                return item["name"], ". ".join(parts) + ". See what's nearby on PropClue."
        if path == "compare":
            slugs = [s for s in (query.get("areas") or "").split(",") if s][:4]
            names = [str((geo.locality(s) or {}).get("name") or "") for s in slugs]
            names = [n for n in names if n]
            if names:
                return f"Compare {_and(names)}", "Prices, rent, schools, hospitals, metro and scores side by side on PropClue."
        if path == "map" and ":" in (query.get("at") or ""):
            kind, ident = query["at"].split(":", 1)
            if kind == "locality":
                d = geo.locality(ident)
                if d:
                    city = next((f["value"] for f in d.get("fields", []) if f["key"] == "city" and f["value"]), None)
                    title = f"{d['name']}, {city}" if city else d["name"]
                    return title, f"Prices, schools, hospitals, metro and homes in and around {d['name']}, on the PropClue map."
            if kind == "place":
                d = geo.place(ident)
                if d:
                    level = LEVEL.get(str(d.get("level")), "Area")
                    return d["name"], f"{level}. Localities, projects, metro and what's nearby, on the PropClue map."
            if kind == "project":
                d = geo.project(ident)
                if d:
                    return d["name"], "The project, its builder and what's nearby, on the PropClue map."
    except Exception:  # a preview must never fail; the default is always fine
        pass
    return DEFAULT_TITLE, DEFAULT_TEXT


def _set_meta(page: str, attr: str, key: str, value: str) -> str:
    tag = f'<meta {attr}="{key}" content="{html.escape(value, quote=True)}" />'
    pattern = re.compile(rf'<meta {attr}="{re.escape(key)}" content="[^"]*"\s*/?>')
    return pattern.sub(lambda _m: tag, page, count=1) if pattern.search(page) else page.replace("</head>", f"    {tag}\n  </head>", 1)


@router.get("/share-preview/{path:path}", response_class=HTMLResponse, include_in_schema=False)
def preview(path: str, request: Request) -> HTMLResponse:
    path = path.strip("/")
    title, text = describe(path, dict(request.query_params))
    full = title if title == DEFAULT_TITLE else f"{title} · PropClue"
    page = _index()
    page = re.sub(r"<title>[^<]*</title>", lambda _m: f"<title>{html.escape(full)}</title>", page, count=1)
    page = _set_meta(page, "property", "og:title", full)
    page = _set_meta(page, "property", "og:description", text)
    page = _set_meta(page, "name", "description", text)
    query = str(request.url.query)
    page = _set_meta(page, "property", "og:url", f"{SITE}/{path}" + (f"?{query}" if query else ""))
    return HTMLResponse(page, headers={"Cache-Control": "public, max-age=600"})

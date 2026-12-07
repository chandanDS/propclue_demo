"""PropClue API for the map-first React app.

    .venv/bin/uvicorn api.main:app --port 8700 --reload

Read endpoints for the map live under /api. The React app in web/ calls them through the Vite
proxy in development and through nginx in production. See docs/map-first-app.md.
"""
from __future__ import annotations

import contextvars
import gzip
import hashlib
import os
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, Response
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import accounts, builder, buyer, geo, my_data, share, listing_review, email_routes, assistant_routes, care_routes
from .deps import CSRF_HEADER

app = FastAPI(title="PropClue API", version="0.1.0", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)
_origins = [o for o in os.environ.get("PROPCLUE_API_ORIGINS", "http://localhost:5173").split(",") if o]
app.add_middleware(CORSMiddleware, allow_origins=_origins, allow_credentials=True,
                   allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["Content-Type", "X-PropClue"])


# Big layers (district and ward boundaries run to megabytes) are serialised, hashed and
# gzipped once per cached result, not once per request. Keyed by the result object, which the
# geo caches hand back unchanged until they rebuild.
_ENCODED: dict[int, tuple[Any, bytes, str, bytes | None]] = {}
_ACCEPTS_GZIP: contextvars.ContextVar[bool] = contextvars.ContextVar("accepts_gzip", default=False)
_ENCODE_ONCE_FROM = 64 * 1024


def _encoded(value) -> tuple[bytes, str, bytes | None]:
    hit = _ENCODED.get(id(value))
    if hit and hit[0] is value:
        return hit[1], hit[2], hit[3]
    body = geo.dumps(value).encode()
    tag = '"' + hashlib.blake2b(body, digest_size=12).hexdigest() + '"'
    packed = gzip.compress(body, compresslevel=6) if len(body) >= _ENCODE_ONCE_FROM else None
    if len(body) >= _ENCODE_ONCE_FROM:
        if len(_ENCODED) > 64:
            _ENCODED.clear()
        _ENCODED[id(value)] = (value, body, tag, packed)
    return body, tag, packed


def _json(value, max_age: int = 300) -> Response:
    """JSON with an ETag. Browsers revalidate every time and get a quick 304 when the data is
    unchanged, so a pipeline run shows up at once instead of after a cache expires.
    `max_age` is kept for call sites; revalidation makes it unnecessary today."""
    body, tag, packed = _encoded(value)
    headers = {"Cache-Control": "no-cache", "ETag": tag, "Vary": "Accept-Encoding"}
    if packed is not None and _ACCEPTS_GZIP.get():
        return Response(packed, media_type="application/json", headers={**headers, "Content-Encoding": "gzip"})
    return Response(body, media_type="application/json", headers=headers)


@app.exception_handler(accounts.auth.RateLimitExceeded)
async def _auth_throttled(_request, exc):
    return JSONResponse({"error": str(exc)}, status_code=429, headers={"Retry-After": "60", "Cache-Control": "no-store"})


@app.middleware("http")
async def _private_responses(request: Request, call_next):
    from auth_security import t14_enabled
    if not t14_enabled():
        client = request.client.host if request.client else ""
        if client not in {"127.0.0.1", "::1"} or request.url.hostname not in {"localhost", "127.0.0.1", "::1"}:
            return JSONResponse({"error": "The deferred T14 build is available on localhost only."}, status_code=403)
    response = await call_next(request)
    if request.url.path.startswith(("/api/auth/", "/api/me", "/api/builder", "/api/admin", "/api/partner")) or request.cookies.get("pc_session"):
        if "no-store" not in response.headers.get("Cache-Control", "").lower():
            response.headers["Cache-Control"] = "no-store"
    return response


@app.middleware("http")
async def _note_encoding(request: Request, call_next):
    _ACCEPTS_GZIP.set("gzip" in request.headers.get("accept-encoding", ""))
    return await call_next(request)


@app.middleware("http")
async def _csrf(request: Request, call_next):
    # RFC 8058 one-click unsubscribe uses an unguessable, opt-out-only token.
    # Mail providers cannot send our custom CSRF header. GET never unsubscribes.
    import re
    if request.method == "POST" and re.fullmatch(r"/api/email/unsubscribe/[A-Za-z0-9_-]{43}", request.url.path):
        return await call_next(request)
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.url.path.startswith("/api/") \
            and request.headers.get(CSRF_HEADER) != "1":
        return JSONResponse({"error": "This request is missing its PropClue header. Reload the page and try again."},
                            status_code=403)
    return await call_next(request)


@app.middleware("http")
async def _not_modified(request: Request, call_next):
    response = await call_next(request)
    tag = response.headers.get("etag")
    if tag and request.method == "GET" and request.headers.get("if-none-match") == tag:
        return Response(status_code=304, headers={"ETag": tag, "Cache-Control": "no-cache"})
    return response


def _missing(what: str) -> HTTPException:
    return HTTPException(404, f"We couldn't find that {what}. It may have been renamed or removed.")


@app.exception_handler(HTTPException)
@app.exception_handler(StarletteHTTPException)
async def _error(_request, exc: StarletteHTTPException):
    detail = exc.detail
    if exc.status_code == 404 and detail == "Not Found":
        detail = "There's nothing at this address. Check the link and try again."
    return JSONResponse({"error": detail}, status_code=exc.status_code)


@app.on_event("startup")
def _warm() -> None:
    """Build the map's cached layers in the background, so the first visitor after a restart
    doesn't wait for them."""
    from auth_security import signing_secret, t14_enabled
    if t14_enabled():
        signing_secret()  # Validate production authentication before any database work.
    import threading
    from .deps import ensure_tables
    ensure_tables()

    def run():
        for call in (lambda: geo.places("state"), lambda: geo.places("district"), lambda: geo.places("corporation"),
                     lambda: geo.places("ward"), geo.localities, geo.locality_areas, geo.projects, geo.metro,
                     geo.metro_lines, geo.coverage, lambda: geo.search("ba")):
            try:
                call()
            except Exception:  # a missing table must not stop the API starting
                pass
    threading.Thread(target=run, name="warm-caches", daemon=True).start()


app.include_router(accounts.router)
app.include_router(my_data.router)
app.include_router(share.router)
app.include_router(email_routes.router)
app.include_router(care_routes.router)
app.include_router(assistant_routes.router)
app.include_router(buyer.router)
app.include_router(builder.router)


@app.exception_handler(422)
async def _invalid(_request, exc):
    first = (getattr(exc, "errors", lambda: [])() or [{}])[0]
    field = ".".join(str(x) for x in first.get("loc", [])[1:]) or "request"
    return JSONResponse({"error": f"Check the {field} field: {first.get('msg', 'it is not valid')}."}, status_code=422)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/coverage")
def coverage() -> Response:
    return _json(geo.coverage())


@app.get("/api/cities")
def cities() -> Response:
    return _json(geo.cities())


@app.get("/api/methods")
def methods() -> Response:
    return _json(geo.methods(), 3600)


@app.get("/api/places")
def places(level: str = Query("state", pattern="^(country|state|district|corporation|ward)$")) -> Response:
    return _json(geo.places(level), 3600)


@app.get("/api/places/{place_id}")
def place(place_id: str) -> Response:
    item = geo.place(place_id)
    if item is None:
        raise _missing("place")
    return _json(listing_review.map_related(item))


@app.get("/api/localities")
def localities() -> Response:
    return _json(geo.localities(), 900)


@app.get("/api/locality-areas")
def locality_areas() -> Response:
    return _json(geo.locality_areas(), 900)


@app.get("/api/localities/{locality_id}")
def locality(locality_id: str) -> Response:
    item = geo.locality(locality_id)
    if item is None:
        raise _missing("locality")
    return _json(listing_review.map_related(item))


@app.get("/api/projects")
def projects() -> Response:
    return _json(geo.projects())


@app.get("/api/projects/{project_id}")
def project(project_id: str) -> Response:
    item = geo.project(project_id)
    if item is None:
        raise _missing("project")
    return _json(item)


@app.get("/api/metro")
def metro() -> Response:
    return _json(geo.metro(), 3600)


@app.get("/api/metro-lines")
def metro_lines() -> Response:
    return _json(geo.metro_lines())


@app.get("/api/pois")
def pois(bbox: str = Query(..., description="west,south,east,north"),
         categories: str = Query("", description="Comma separated: school, hospital, mall, office, dining, park")) -> Response:
    try:
        west, south, east, north = (float(x) for x in bbox.split(","))
    except ValueError:
        raise HTTPException(400, "bbox needs four numbers: west,south,east,north.")
    if east - west > 1.0 or north - south > 1.0:
        raise HTTPException(400, "Zoom in further to see places nearby. The area is too large.")
    return _json(geo.pois(west, south, east, north, [c for c in categories.split(",") if c]), 600)


@app.get("/api/area-amenities")
def area_amenities(kind: str = Query(..., pattern="^(place|locality)$"), id: str = Query(...),
                   categories: str = Query("", description="Comma separated: school, hospital, metro, mall, office, dining, park")) -> Response:
    found = geo.area_amenities(kind, id, tuple(sorted(c for c in categories.split(",") if c)))
    if found is None:
        raise _missing("area")
    return _json(found, 600)


@app.get("/api/nearest")
def nearest(lat: float = Query(..., ge=-90, le=90), lon: float = Query(..., ge=-180, le=180)) -> Response:
    return _json(geo.nearest(lat, lon))



@app.get("/api/search")
def search(q: str = Query("", max_length=80)) -> Response:
    return _json(geo.search(q), 60)

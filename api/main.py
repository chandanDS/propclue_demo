"""PropClue API for the map-first React app.

    .venv/bin/uvicorn api.main:app --port 8700 --reload

Read endpoints for the map live under /api. The React app in web/ calls them through the Vite
proxy in development and through nginx in production. See docs/map-first-app.md.
"""
from __future__ import annotations

import os

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

from . import geo

app = FastAPI(title="PropClue API", version="0.1.0", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.add_middleware(GZipMiddleware, minimum_size=1024)
_origins = [o for o in os.environ.get("PROPCLUE_API_ORIGINS", "http://localhost:5173").split(",") if o]
app.add_middleware(CORSMiddleware, allow_origins=_origins, allow_credentials=True,
                   allow_methods=["GET", "POST", "DELETE"], allow_headers=["Content-Type"])


def _json(value, max_age: int = 300) -> Response:
    return Response(geo.dumps(value), media_type="application/json",
                    headers={"Cache-Control": f"public, max-age={max_age}"})


def _missing(what: str) -> HTTPException:
    return HTTPException(404, f"We couldn't find that {what}. It may have been renamed or removed.")


@app.exception_handler(HTTPException)
async def _error(_request, exc: HTTPException):
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/methods")
def methods() -> Response:
    return _json(geo.methods(), 3600)


@app.get("/api/places")
def places(level: str = Query("state", pattern="^(country|state|district)$")) -> Response:
    return _json(geo.places(level), 3600)


@app.get("/api/places/{place_id}")
def place(place_id: str) -> Response:
    item = geo.place(place_id)
    if item is None:
        raise _missing("place")
    return _json(item)


@app.get("/api/localities")
def localities() -> Response:
    return _json(geo.localities(), 900)


@app.get("/api/localities/{locality_id}")
def locality(locality_id: str) -> Response:
    item = geo.locality(locality_id)
    if item is None:
        raise _missing("locality")
    return _json(item)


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


@app.get("/api/pois")
def pois(bbox: str = Query(..., description="west,south,east,north"),
         categories: str = Query("", description="Comma separated: school, hospital, mall, office, dining")) -> Response:
    try:
        west, south, east, north = (float(x) for x in bbox.split(","))
    except ValueError:
        raise HTTPException(400, "bbox needs four numbers: west,south,east,north.")
    if east - west > 1.0 or north - south > 1.0:
        raise HTTPException(400, "Zoom in further to see places nearby. The area is too large.")
    return _json(geo.pois(west, south, east, north, [c for c in categories.split(",") if c]), 600)


@app.get("/api/search")
def search(q: str = Query("", max_length=80)) -> Response:
    return _json(geo.search(q), 60)

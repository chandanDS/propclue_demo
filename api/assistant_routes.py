"""Shared grounded QA endpoint for the map and the general buyer assistant."""
import math
import threading
import time
from collections import deque

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from . import grounded_assistant as qa

router = APIRouter(prefix="/api")
_limits, _lock = {}, threading.Lock()


class Workplace(BaseModel):
    lat: float = Field(ge=-90, le=90, allow_inf_nan=False)
    lon: float = Field(ge=-180, le=180, allow_inf_nan=False)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=1200)
    city: str = Field("", max_length=80)
    scope: str = Field("", max_length=120)
    bbox: list[float] | None = Field(None, min_length=4, max_length=4)
    workplace: Workplace | None = None
    listing_id: int | None = None

    @field_validator("question")
    @classmethod
    def nonempty(cls, value):
        if not value.strip():
            raise ValueError("Enter a question.")
        return value.strip()

    @field_validator("bbox")
    @classmethod
    def valid_bbox(cls, value):
        if value is not None and (any(not math.isfinite(v) for v in value) or not
                (-180 <= value[0] <= value[2] <= 180 and -90 <= value[1] <= value[3] <= 90)):
            raise ValueError("Use a valid west, south, east, north map bounding box.")
        return value


def throttle(request):
    # Use uvicorn's trusted proxy/client address, never arbitrary forwarded headers.
    key, now = request.client.host if request.client else "unknown", time.monotonic()
    with _lock:
        for old in list(_limits):
            if not _limits[old] or now - _limits[old][-1] >= 60:
                del _limits[old]
        if len(_limits) >= 4096 and key not in _limits:
            raise HTTPException(429, "Ask PropClue is busy. Try again shortly.")
        window = _limits.setdefault(key, deque())
        while window and now - window[0] >= 60:
            window.popleft()
        if len(window) >= 12:
            raise HTTPException(429, "Please wait a minute before asking more questions.")
        window.append(now)


@router.post("/ask")
@router.post("/assistant/ask")
def ask(body: Question, request: Request):
    throttle(request)
    return qa.answer(body.question, city=body.city, bbox=body.bbox,
        workplace=body.workplace.model_dump() if body.workplace else None, listing_id=body.listing_id)

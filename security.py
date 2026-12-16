"""Security primitives: strict request schemas, per-IP rate limiting, security headers."""
from __future__ import annotations

import math
import os
import threading
import time
from collections import defaultdict, deque
from typing import Literal, Optional

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

TimeSlot = Literal["Late Morning", "Midday", "Evening"]
StudyMode = Literal["Quiet Individual", "Group Work", "Laptop / Power Priority", "Fresh Air / Ventilation", "Custom"]
Location = Literal[
    "Cafeteria (Yemekhane)",
    "Empty Classroom (Bos Sinif)",
    "Study Area (Calisma Alani)",
    "Library (Kutuphane)",
    "Library Group Room (Grup Odasi)",
]


class CustomWeights(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    noise: float = Field(ge=0, le=100)
    light: float = Field(ge=0, le=100)
    power: float = Field(ge=0, le=100)
    space: float = Field(ge=0, le=100)
    vent: float = Field(ge=0, le=100)

    @field_validator("*")
    @classmethod
    def finite(cls, v: float) -> float:
        if not math.isfinite(v):
            raise ValueError("must be a finite number")
        return v


class RecommendRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    time_slot: TimeSlot
    study_mode: StudyMode = "Quiet Individual"
    group_size: int = Field(default=1, ge=1, le=100)
    custom_weights: Optional[CustomWeights] = None
    custom_noise_profile: Literal["quiet", "group"] = "quiet"

    @field_validator("custom_weights")
    @classmethod
    def not_all_zero(cls, v: Optional[CustomWeights]) -> Optional[CustomWeights]:
        if v is not None and sum(v.model_dump().values()) <= 0:
            raise ValueError("at least one weight must be greater than zero")
        return v


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    message: str = Field(min_length=1, max_length=500)

    @field_validator("message")
    @classmethod
    def strip_controls(cls, v: str) -> str:
        cleaned = "".join(ch for ch in v if ch.isprintable() or ch in "\n\t").strip()
        if not cleaned:
            raise ValueError("message must contain visible text")
        return cleaned


# ---------------- rate limiter (sliding window, in memory) ----------------
class RateLimiter:
    def __init__(self, limit: int, window_s: float = 60.0):
        self.limit = limit
        self.window = window_s
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, q: deque, now: float) -> None:
        while q and now - q[0] >= self.window:
            q.popleft()

    def hit(self, key: str) -> tuple[bool, int, int]:
        """Register a request. Returns (allowed, remaining, retry_after_s)."""
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            self._prune(q, now)
            if len(q) >= self.limit:
                retry = int(self.window - (now - q[0])) + 1
                return False, 0, retry
            q.append(now)
            return True, self.limit - len(q), 0

    def status(self, key: str) -> dict:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            self._prune(q, now)
            return {"limit_per_minute": self.limit, "used": len(q), "remaining": max(0, self.limit - len(q))}

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


RATE_LIMIT_PER_MIN = int(os.getenv("RATE_LIMIT_PER_MIN", "20"))
limiter = RateLimiter(RATE_LIMIT_PER_MIN)


def client_ip(request: Request) -> str:
    # Only trust X-Forwarded-For behind a known proxy (Render sets TRUST_PROXY=1);
    # otherwise anyone could spoof the header to dodge the limit.
    if os.getenv("TRUST_PROXY") == "1":
        fwd = request.headers.get("x-forwarded-for", "")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


async def rate_limited(request: Request) -> None:
    key = f"{client_ip(request)}"
    allowed, remaining, retry = limiter.hit(key)
    request.state.rate_remaining = remaining
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded: {limiter.limit} requests per minute per IP on /api/chat and /api/recommend. Retry in {retry}s.",
            headers={"Retry-After": str(retry), "X-RateLimit-Limit": str(limiter.limit), "X-RateLimit-Remaining": "0"},
        )


SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "geolocation=(), camera=(), microphone=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}
# Strict CSP for the app itself (no inline JS, no third-party scripts). /docs is exempt
# because FastAPI's Swagger UI loads from a CDN.
CSP = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"

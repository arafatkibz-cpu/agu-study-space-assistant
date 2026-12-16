"""Transparent 0-100 scoring engine (server-side only, no black-box ML).

Each formula is the one agreed in the SGN210 Round 1 brief, so every number shown
in the UI can be re-derived by hand from the `measurements` table.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

MODES: dict[str, dict] = {
    # weights order: noise, light, power, space, vent
    "Quiet Individual": {"weights": (0.35, 0.20, 0.20, 0.15, 0.10), "noise": "quiet"},
    "Group Work": {"weights": (0.30, 0.15, 0.20, 0.25, 0.10), "noise": "group"},
    "Laptop / Power Priority": {"weights": (0.20, 0.20, 0.40, 0.10, 0.10), "noise": "quiet"},
    "Fresh Air / Ventilation": {"weights": (0.20, 0.15, 0.15, 0.10, 0.40), "noise": "quiet"},
}
CUSTOM_MODE = "Custom"
TIME_SLOTS = ("Late Morning", "Midday", "Evening")
CRITERIA = ("noise", "light", "power", "space", "vent")

HITL_LOW_LUX = "Check desk lighting (<100 lux); choose window/lamp desk"
HITL_NOISE = "High noise (>=64 dB); headphones advised"
HITL_SMALL = "Small room (Max 4 seats); verify availability"
HITL_BAGS = "Check for unattended bags on seats"
HITL_NONE = "No critical alerts; verify seat availability on arrival"


def r1(x: float) -> float:
    """Round to 1 decimal, half-up, like the Excel/Google Sheets prototype (82.85 -> 82.9)."""
    return float(Decimal(repr(round(x, 9))).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def clamp(x: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, x))


def noise_quiet(db: float) -> float:
    return max(0.0, min(100.0, (70 - db) / (70 - 38) * 100))


def noise_group(db: float, group_talk_allowed: str) -> float:
    if group_talk_allowed == "No":
        return 20.0
    return max(20.0, min(100.0, (75 - db) / (75 - 50) * 100))


def lighting(lux: float) -> float:
    if lux < 300:
        return max(0.0, lux / 300 * 100)
    if lux <= 600:
        return 100.0
    return max(60.0, 100 - (lux - 600) / 1800 * 40)


def power(sockets: int, chairs: int) -> float:
    return min(100.0, (sockets / chairs) * 100)


def space_availability(area_m2: float, chairs: int, occupancy_pct: float) -> float:
    return 0.5 * min(100.0, (area_m2 / chairs) / 3 * 100) + 0.5 * (1 - occupancy_pct) * 100


def ventilation(rating: int) -> float:
    return rating * 20.0


def hitl_alerts(rec: dict) -> list[str]:
    alerts = []
    if rec["model_light_lux"] < 100:
        alerts.append(HITL_LOW_LUX)
    if rec["model_noise_db"] >= 64:
        alerts.append(HITL_NOISE)
    if rec["total_chairs"] <= 4:
        alerts.append(HITL_SMALL)
    if rec["occupancy_pct"] >= 0.15:
        alerts.append(HITL_BAGS)
    return alerts or [HITL_NONE]


def normalize_weights(raw: dict[str, float]) -> tuple[float, ...]:
    """Validate custom weights: non-negative, finite, not all zero -> sum to 1.0."""
    vals = []
    for k in CRITERIA:
        v = float(raw.get(k, 0))
        if v < 0 or v != v or v in (float("inf"), float("-inf")):
            raise ValueError(f"Weight '{k}' must be a finite, non-negative number")
        vals.append(v)
    total = sum(vals)
    if total <= 0:
        raise ValueError("At least one weight must be greater than zero")
    return tuple(v / total for v in vals)


@dataclass
class Scored:
    record: dict
    sub: dict
    final_score: float
    capacity_status: str
    alerts: list[str]

    def as_dict(self) -> dict:
        r = self.record
        return {
            "record_id": r["record_id"],
            "location": r["location"],
            "time_slot": r["time_slot"],
            "timestamp": r["timestamp"],
            "final_score": r1(self.final_score),
            "capacity_status": self.capacity_status,
            "sub_scores": {k: r1(v) for k, v in self.sub.items()},
            "noise_db": r["model_noise_db"],
            "light_lux": r["model_light_lux"],
            "sockets_per_chair": round(r["power_sockets"] / r["total_chairs"], 2),
            "ventilation_1_5": r["ventilation_1_5"],
            "occupancy_pct": r["occupancy_pct"],
            "total_chairs": r["total_chairs"],
            "group_talk_allowed": r["group_talk_allowed"],
            "hitl_advisory": self.alerts[0],
            "hitl_alerts": self.alerts,
            "field_notes": r["field_notes"],
        }


def score_record(rec: dict, weights: tuple[float, ...], noise_profile: str, group_size: int = 1) -> Scored:
    n = noise_group(rec["model_noise_db"], rec["group_talk_allowed"]) if noise_profile == "group" else noise_quiet(rec["model_noise_db"])
    sub = {
        "noise": n,
        "light": lighting(rec["model_light_lux"]),
        "power": power(rec["power_sockets"], rec["total_chairs"]),
        "space": space_availability(rec["area_m2"], rec["total_chairs"], rec["occupancy_pct"]),
        "vent": ventilation(rec["ventilation_1_5"]),
    }
    final = sum(w * sub[k] for w, k in zip(weights, CRITERIA))
    status = "OK"
    if group_size > rec["total_chairs"]:
        final, status = 0.0, "Too Small"
    return Scored(rec, sub, final, status, hitl_alerts(rec))


def resolve_mode(mode: str, custom_weights: dict | None = None, custom_noise_profile: str = "quiet") -> tuple[tuple[float, ...], str]:
    if mode == CUSTOM_MODE:
        if not custom_weights:
            raise ValueError("Custom mode requires custom_weights")
        return normalize_weights(custom_weights), custom_noise_profile
    cfg = MODES[mode]
    return cfg["weights"], cfg["noise"]


def rank(records: list[dict], weights: tuple[float, ...], noise_profile: str, group_size: int) -> list[dict]:
    scored = [score_record(r, weights, noise_profile, group_size) for r in records]
    # rooms that fail the capacity guard always sink below every eligible room
    scored.sort(key=lambda s: (s.capacity_status != "OK", -s.final_score))
    out = []
    for i, s in enumerate(scored, start=1):
        d = s.as_dict()
        d["rank"] = i
        out.append(d)
    return out


def top_pick(ranked: list[dict]) -> dict | None:
    eligible = [r for r in ranked if r["capacity_status"] == "OK"]
    return eligible[0] if eligible else None

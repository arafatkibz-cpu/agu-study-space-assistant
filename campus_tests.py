"""The 10 campus evaluation scenarios (T01-T10) from the Round 1 prototype.

`run_campus_tests()` scores every scenario against the LIVE SQLite data and the
LIVE scoring engine, so the result is a real regression check, not a hardcoded table.
Expected scores are the values from the Round 1 spreadsheet (tolerance 0.15 pts).
"""
from __future__ import annotations

import database
import scoring

CAF = "Cafeteria (Yemekhane)"

SCENARIOS = [
    ("T01", "Morning individual exam prep (quiet focus)", "Late Morning", "Quiet Individual", 1, "Library (Kutuphane)", 96.1),
    ("T02", "Midday quiet study (lighting vs quietness trade-off)", "Midday", "Quiet Individual", 1, "Library (Kutuphane)", 76.2),
    ("T03", "Evening individual study after sunset", "Evening", "Quiet Individual", 1, "Empty Classroom (Bos Sinif)", 77.4),
    ("T04", "Small 3-person group project meeting at midday", "Midday", "Group Work", 3, "Library Group Room (Grup Odasi)", 77.6),
    ("T05", "Large 6-person group at midday (capacity edge case)", "Midday", "Group Work", 6, "Empty Classroom (Bos Sinif)", 76.7),
    ("T06", "Evening laptop coding marathon (power priority)", "Evening", "Laptop / Power Priority", 1, "Library (Kutuphane)", 78.3),
    ("T07", "Evening group discussion (4 students)", "Evening", "Group Work", 4, "Empty Classroom (Bos Sinif)", 81.5),
    ("T08", "Study Area peak noise & unattended-bag failure case", "Evening", "Quiet Individual", 1, "Empty Classroom (Bos Sinif)", 77.4),
    ("T09", "Sensor audit: morning unreset Leq calibration check", "Late Morning", "Group Work", 2, "Library Group Room (Grup Odasi)", 83.5),
    ("T10", "Cafeteria baseline stress test (noisy & low power)", "Midday", "Laptop / Power Priority", 1, "Library (Kutuphane)", 78.7),
]


def run_campus_tests() -> dict:
    results = []
    for tid, desc, slot, mode, size, expected, expected_score in SCENARIOS:
        weights, noise = scoring.resolve_mode(mode)
        ranked = scoring.rank(database.measurements_for_slot(slot), weights, noise, size)
        top = scoring.top_pick(ranked)
        caf = next(r for r in ranked if r["location"] == CAF)
        excluded = [r["location"] for r in ranked if r["capacity_status"] != "OK"]
        ok = top is not None and top["location"] == expected and abs(top["final_score"] - expected_score) <= 0.15
        results.append({
            "test_id": tid,
            "scenario": desc,
            "time_slot": slot,
            "study_mode": mode,
            "group_size": size,
            "expected_winner": expected,
            "expected_score": expected_score,
            "live_top_pick": top["location"] if top else None,
            "live_top_score": top["final_score"] if top else None,
            "cafeteria_baseline": caf["final_score"],
            "capacity_excluded": excluded,
            "status": "PASS" if ok else "FAIL",
        })
    passed = sum(r["status"] == "PASS" for r in results)
    avg_top = round(sum(r["live_top_score"] or 0 for r in results) / len(results), 1)
    avg_caf = round(sum(r["cafeteria_baseline"] for r in results) / len(results), 1)
    return {
        "passed": passed,
        "total": len(results),
        "avg_top_score": avg_top,
        "avg_cafeteria_baseline": avg_caf,
        "margin_over_baseline": round(avg_top - avg_caf, 1),
        "results": results,
    }

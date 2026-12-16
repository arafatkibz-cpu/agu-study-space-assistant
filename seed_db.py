"""Create the SQLite schema and load the 15 real AGU field measurements.

Run directly (`python seed_db.py`) or let `main.py` call `ensure_database()` on
startup: the database is only created when the file does not exist yet.
Every INSERT uses `?` placeholders (parameterized SQL, no string building).
"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("DB_PATH", BASE_DIR / "agu_spaces.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS measurements (
    record_id          TEXT PRIMARY KEY,
    location           TEXT NOT NULL,
    time_slot          TEXT NOT NULL CHECK (time_slot IN ('Late Morning','Midday','Evening')),
    timestamp          TEXT NOT NULL,
    area_m2            REAL NOT NULL CHECK (area_m2 > 0),
    total_chairs       INTEGER NOT NULL CHECK (total_chairs > 0),
    power_sockets      INTEGER NOT NULL CHECK (power_sockets >= 0),
    group_talk_allowed TEXT NOT NULL CHECK (group_talk_allowed IN ('Yes','No')),
    raw_light          TEXT NOT NULL,
    model_light_lux    REAL NOT NULL CHECK (model_light_lux >= 0),
    light_source       TEXT NOT NULL,
    raw_noise_db       REAL NOT NULL,
    model_noise_db     REAL NOT NULL,
    noise_flag         TEXT NOT NULL,
    ventilation_1_5    INTEGER NOT NULL CHECK (ventilation_1_5 BETWEEN 1 AND 5),
    occupancy_pct      REAL NOT NULL CHECK (occupancy_pct BETWEEN 0 AND 1),
    field_notes        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_measurements_slot ON measurements(time_slot);
"""

CAF = "Cafeteria (Yemekhane)"
CLS = "Empty Classroom (Bos Sinif)"
STA = "Study Area (Calisma Alani)"
LIB = "Library (Kutuphane)"
GRP = "Library Group Room (Grup Odasi)"

# (record_id, location, time_slot, timestamp, area_m2, total_chairs, power_sockets,
#  group_talk_allowed, raw_light, model_light_lux, light_source, raw_noise_db,
#  model_noise_db, noise_flag, ventilation_1_5, occupancy_pct, field_notes)
RECORDS: list[tuple] = [
    ("M01", CAF, "Late Morning", "11:43", 936.0, 460, 66, "Yes", "f/4.0, 1/30s, ISO 50", 2400, "Estimated (Exposure Formula)", 52.0, 52.0, "Clean (Reset OK)", 4, 0.00,
     "Empty hall before lunch rush; strong daylight from upper windows."),
    ("M02", CAF, "Midday", "14:19", 936.0, 460, 66, "Yes", "1166-1624 lux (avg 1344)", 1344, "Android Lux Meter", 66.8, 66.8, "Clean (1-min Avg)", 3, 0.05,
     "Low visual occupancy (~15-20 people); noticeable echo and conversation noise."),
    ("M03", CAF, "Evening", "17:01", 936.0, 460, 66, "Yes", "224-567 lux (avg 416)", 416, "Android Lux Meter", 67.9, 67.9, "Clean (1-min Avg)", 5, 0.02,
     "Main dining hall nearly empty; ceiling LEDs on; high ambient noise."),
    ("M04", CLS, "Late Morning", "11:40", 47.95, 40, 22, "Yes", "3985 K (f/2.0, 1/30s, ISO 50)", 600, "Estimated (Exposure Formula)", 37.0, 37.0, "Clean (Start)", 4, 0.00,
     "Completely empty classroom (0% occupancy); ceiling LEDs on; very quiet."),
    ("M05", CLS, "Midday", "14:13", 47.95, 40, 22, "Yes", "236-373 lux (avg 284)", 284, "Android Lux Meter", 43.9, 43.9, "Clean (1-min Avg)", 2, 0.00,
     "Completely empty classroom; comfortable LED light; air felt warmer/stuffier at midday."),
    ("M06", CLS, "Evening", "17:23", 47.95, 40, 22, "Yes", "321-330 lux (avg 325)", 325, "Android Lux Meter", 44.5, 44.5, "Clean (1-min Avg)", 4, 0.00,
     "Empty classroom; uniform LED light; students visible in neighboring glass-partition room."),
    ("M07", STA, "Late Morning", "11:47", 121.9, 67, 68, "Yes", "4974 K (f/1.0, 1/30s, ISO 50)", 150, "Estimated (Exposure Formula)", 55.0, 55.0, "Unreset (Matches 30s Trend)", 4, 0.15,
     "Dim artificial lighting; ~8-10 students seated; some unattended bags on empty tables."),
    ("M08", STA, "Midday", "14:30", 121.9, 67, 68, "Yes", "79-283 lux (avg 181)", 181, "Android Lux Meter", 64.7, 64.7, "Clean (1-min Avg)", 2, 0.30,
     "Active midday study traffic; multiple unattended bags reserving tables; high noise."),
    ("M09", STA, "Evening", "17:06", 121.9, 67, 68, "Yes", "125-144 lux (avg 137)", 137, "Android Lux Meter", 69.5, 69.5, "Clean (1-min Avg)", 3, 0.15,
     "Unattended jackets/bags remain; highest recorded noise (69.5 dB-A) & dim light."),
    ("M10", LIB, "Late Morning", "11:49", 900.0, 173, 210, "No", "6602 K (f/2.4, 1/30s, ISO 50)", 864, "Estimated (Exposure Formula)", 55.0, 38.0, "Calibrated (Unreset Leq 55->38)", 4, 0.10,
     "Daylight from tall glass facade; quiet (33 dB instant); few students on mezzanine."),
    ("M11", LIB, "Midday", "14:34", 900.0, 173, 210, "No", "44-83 lux (avg 66)", 66, "Android Lux Meter", 42.3, 42.3, "Clean (1-min Avg)", 4, 0.20,
     "Quiet environment; low lux at shadowed interior sensor point (HITL light check needed)."),
    ("M12", LIB, "Evening", "17:10", 900.0, 173, 210, "No", "56-70 lux (avg 61)", 61, "Android Lux Meter", 46.4, 46.4, "Clean (1-min Avg)", 5, 0.10,
     "Dusk outside with indoor lamps on; quiet & airy; low ambient lux at central desk."),
    ("M13", GRP, "Late Morning", "11:54", 7.0, 4, 8, "Yes", "2793 K (f/0.7, 1/30s, ISO 50)", 74, "Estimated (Exposure Formula)", 57.0, 35.0, "Calibrated (Unreset Leq 57->35)", 5, 0.00,
     "Empty enclosed glass room with TV screen & floor socket box; very quiet; max 4 seats."),
    ("M14", GRP, "Midday", "14:37", 7.0, 4, 8, "Yes", "31-47 lux (avg 37)", 37, "Android Lux Meter", 36.2, 36.2, "Clean (1-min Avg)", 3, 0.00,
     "Empty enclosed group room; whisper-quiet (36.2 dB-A) but noticeably dim (37 lux); max 4 seats."),
    ("M15", GRP, "Evening", "17:14", 7.0, 4, 8, "Yes", "48-50 lux (avg 50)", 50, "Android Lux Meter", 36.4, 36.4, "Clean (1-min Avg)", 3, 0.00,
     "Empty enclosed group room; whisper-quiet (36.4 dB-A) and dim (50 lux); max 4 seats."),
]

INSERT_SQL = "INSERT INTO measurements VALUES (" + ",".join(["?"] * 17) + ")"  # fixed placeholder count, no user data


def seed(db_path: Path = DB_PATH) -> None:
    """(Re)create the database file from scratch."""
    db_path = Path(db_path)
    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(db_path)
    try:
        con.executescript(SCHEMA)
        con.executemany(INSERT_SQL, RECORDS)
        con.commit()
    finally:
        con.close()


def ensure_database(db_path: Path = DB_PATH) -> bool:
    """Seed only when the DB file is missing or empty. Returns True if it seeded."""
    db_path = Path(db_path)
    if db_path.exists():
        try:
            con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            (count,) = con.execute("SELECT COUNT(*) FROM measurements").fetchone()
            con.close()
            if count == len(RECORDS):
                return False
        except sqlite3.Error:
            pass
    seed(db_path)
    return True


if __name__ == "__main__":
    seed()
    print(f"Seeded {len(RECORDS)} records into {DB_PATH}")

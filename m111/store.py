"""Local observing sessions. Times in SQLite are always UTC."""

import csv
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

SCHEMA = """
CREATE TABLE sites(
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE CHECK(length(trim(name)) > 0),
    zone TEXT NOT NULL,
    latitude REAL CHECK(latitude BETWEEN -90 AND 90),
    longitude REAL CHECK(longitude BETWEEN -180 AND 180)
);
CREATE TABLE kits(
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE CHECK(length(trim(name)) > 0),
    details TEXT NOT NULL
);
CREATE TABLE sessions(
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL CHECK(length(trim(name)) > 0),
    night TEXT NOT NULL,
    site_id INTEGER NOT NULL REFERENCES sites(id),
    zone TEXT NOT NULL
);
CREATE TABLE observations(
    id INTEGER PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES sessions(id),
    utc TEXT NOT NULL,
    target TEXT NOT NULL CHECK(length(trim(target)) > 0),
    method TEXT NOT NULL CHECK(method IN ('visual','photo','measure')),
    kit_id INTEGER REFERENCES kits(id),
    notes TEXT NOT NULL
);
CREATE INDEX session_time ON observations(session_id, utc);
PRAGMA user_version=1;
"""

SESSION_QUERY = """
SELECT s.*, p.name AS site, p.latitude, p.longitude,
       (SELECT count(*) FROM observations o WHERE o.session_id=s.id) AS total
FROM sessions s JOIN sites p ON p.id=s.site_id
"""


def utc_choices(wall: datetime, zone: str) -> list[datetime]:
    """Zero results for a clock gap, two for a repeated local time."""
    if wall.tzinfo is not None:
        raise ValueError("Expected a local clock reading")
    tz = ZoneInfo(zone)
    instants = set()
    for fold in (0, 1):
        instant = wall.replace(tzinfo=tz, fold=fold).astimezone(UTC)
        if instant.astimezone(tz).replace(tzinfo=None) == wall:
            instants.add(instant)
    return sorted(instants)


def local_time(row):
    return datetime.fromisoformat(row["utc"]).astimezone(ZoneInfo(row["zone"]))


class Store:
    def __init__(self, path: Path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        try:
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                self.db.executescript("BEGIN;" + SCHEMA + "COMMIT;")
            elif version != 1:
                raise sqlite3.DatabaseError(f"Unsupported M111 database version {version}")
        except Exception:
            self.close()
            raise

    def close(self):
        self.db.close()

    def sites(self):
        return list(self.db.execute("SELECT * FROM sites ORDER BY name"))

    def kits(self):
        return list(self.db.execute("SELECT * FROM kits ORDER BY name"))

    def sessions(self):
        return list(self.db.execute(SESSION_QUERY + " ORDER BY s.night DESC, s.id DESC"))

    def session(self, key):
        return self.db.execute(SESSION_QUERY + " WHERE s.id=?", (key,)).fetchone()

    def save_site(self, name, zone, latitude=None, longitude=None, key=None):
        ZoneInfo(zone)
        with self.db:
            cur = self.db.execute("""
                INSERT INTO sites(id, name, zone, latitude, longitude) VALUES(?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET name=excluded.name, zone=excluded.zone,
                  latitude=excluded.latitude, longitude=excluded.longitude
            """, (key, name.strip(), zone, latitude, longitude))
            return key if key is not None else cur.lastrowid

    def save_kit(self, name, details="", key=None):
        with self.db:
            cur = self.db.execute("""
                INSERT INTO kits(id, name, details) VALUES(?,?,?)
                ON CONFLICT(id) DO UPDATE SET name=excluded.name, details=excluded.details
            """, (key, name.strip(), details.strip()))
            return key if key is not None else cur.lastrowid

    def first_session(self, name: str, night: date, site: str, zone: str):
        ZoneInfo(zone)
        with self.db:
            site_id = self.db.execute("INSERT INTO sites(name,zone) VALUES(?,?)",
                                      (site.strip(), zone)).lastrowid
            return self._insert_session(name, night, site_id)

    def new_session(self, name: str, night: date, site_id: int):
        with self.db:
            return self._insert_session(name, night, site_id)

    def _insert_session(self, name, night, site_id):
        # Snapshot the zone so a later change does not shift old observations.
        return self.db.execute("""
            INSERT INTO sessions(name,night,site_id,zone)
            VALUES(?,?,?,(SELECT zone FROM sites WHERE id=?))
        """, (name.strip(), night.isoformat(), site_id, site_id)).lastrowid

    def save_record(self, session_id, instant, target, method, kit_id, notes, key=None):
        if instant.utcoffset() is None:
            raise ValueError("An observation needs an absolute time")
        utc = instant.astimezone(UTC).isoformat(timespec="seconds")
        values = (utc, target.strip(), method, kit_id, notes.strip(), session_id)
        with self.db:
            if key is None:
                return self.db.execute("""
                    INSERT INTO observations(utc,target,method,kit_id,notes,session_id)
                    VALUES(?,?,?,?,?,?)
                """, values).lastrowid
            update = self.db.execute("""
                UPDATE observations SET utc=?, target=?, method=?, kit_id=?, notes=?
                WHERE session_id=? AND id=?
            """, values + (key,))
            if update.rowcount != 1:
                raise LookupError("Observation no longer available in this session")
            return key

    def records(self, session_id, search=""):
        rows = self.db.execute("""
            SELECT o.*, s.name AS session, s.zone, p.name AS site, coalesce(k.name,'') AS kit
            FROM observations o JOIN sessions s ON s.id=o.session_id
            JOIN sites p ON p.id=s.site_id LEFT JOIN kits k ON k.id=o.kit_id
            WHERE o.session_id=? ORDER BY o.utc,o.id
        """, (session_id,))
        # SQLite's default LIKE is only case-insensitive for ASCII.
        term = search.strip().casefold()
        return [r for r in rows if not term or any(
            term in r[field].casefold() for field in ("target", "notes", "kit")
        )]


def csv_text(value):
    # Avoid interpreting a user note as a spreadsheet formula.
    if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\r", "\n", "\t")):
        return "'" + value
    return value


def write_csv(stream, records):
    writer = csv.writer(stream, delimiter=";")
    writer.writerow(["session", "site", "time_local", "timezone", "time_utc",
                     "target", "method", "equipment", "notes"])
    for r in records:
        values = [r["session"], r["site"], local_time(r).isoformat(), r["zone"],
                  r["utc"], r["target"], r["method"], r["kit"], r["notes"]]
        writer.writerow(map(csv_text, values))

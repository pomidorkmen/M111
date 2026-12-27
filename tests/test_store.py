import csv
import io
import sqlite3
import unittest
from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfoNotFoundError

from m111.store import Store, local_time, utc_choices, write_csv


class StoreTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "journal.sqlite3"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)
        self.site = self.store.save_site("Балкон", "Europe/Moscow", 59.9, 30.3)
        self.kit = self.store.save_kit("Ньютон", "150/750")
        self.night = date(2026, 12, 27)
        self.session = self.store.new_session("Орион", self.night, self.site)

    def test_midnight_and_reopen(self):
        for hour in (21, 20):
            self.store.save_record(self.session, datetime(2026, 12, 27, hour, 55, tzinfo=UTC),
                                   "M42", "visual", self.kit, "Трапеция")
        self.store.save_site("Балкон", "UTC", key=self.site)
        self.store.close()
        db = Store(self.path)
        self.addCleanup(db.close)
        rows = db.records(self.session)
        self.assertEqual([local_time(r).strftime("%d %H:%M") for r in rows],
                         ["27 23:55", "28 00:55"])
        self.assertEqual(db.session(self.session)["total"], 2)
        self.assertEqual(rows[1]["kit"], "Ньютон")
        self.assertEqual(rows[1]["notes"], "Трапеция")

    def test_edit_and_search(self):
        now = datetime.now(UTC)
        key = self.store.save_record(self.session, now, "M42", "visual", None, "")
        self.store.save_record(self.session, now, "М45", "photo", self.kit, "Плеяды", key)
        self.assertEqual(len(self.store.records(self.session, "пЛЕяды")), 1)
        self.assertEqual(len(self.store.records(self.session, "ньютон")), 1)
        self.assertEqual(self.store.records(self.session, "M42"), [])
        other = self.store.new_session("B", self.night, self.site)
        with self.assertRaises(LookupError):
            self.store.save_record(other, now, "M1", "photo", None, "", key)
        self.assertEqual(self.store.records(other), [])
        self.assertEqual(self.store.records(self.session)[0]["target"], "М45")

    def test_validation(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.save_site("Юг", "UTC", 91, 0)
        with self.assertRaises(ZoneInfoNotFoundError):
            self.store.save_site("Юг", "X/Invalid")
        with self.assertRaises(ValueError):
            self.store.save_record(self.session, datetime(2026, 2, 1), "M1", "visual", None, "")
        for name, kit in [("   ", None), ("M31", 999)]:
            with self.assertRaises(sqlite3.IntegrityError):
                self.store.save_record(self.session, datetime.now(UTC), name, "visual", kit, "")
        self.assertEqual(self.store.session(self.session)["total"], 0)

    def test_clock_changes(self):
        self.assertEqual(utc_choices(datetime(2026, 3, 29, 2, 30), "Europe/Berlin"), [])
        hours = utc_choices(datetime(2026, 10, 25, 2, 30), "Europe/Berlin")
        self.assertEqual([t.hour for t in hours], [0, 1])

    def test_csv(self):
        self.store.save_record(self.session, datetime.now(UTC), "=A2", "photo",
                               self.kit, 'Ядро; "яркое"\nВторой кадр')
        buffer = io.StringIO()
        write_csv(buffer, self.store.records(self.session))
        buffer.seek(0)
        result = list(csv.DictReader(buffer, delimiter=";"))
        self.assertEqual(result[0]["target"], "'=A2")
        self.assertEqual(result[0]["notes"], 'Ядро; "яркое"\nВторой кадр')
        self.assertTrue(result[0]["time_local"].endswith("+03:00"))
        self.assertTrue(result[0]["time_utc"].endswith("+00:00"))

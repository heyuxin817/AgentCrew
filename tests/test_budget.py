import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent-crew" / "scripts"))
import sqlite3
import unittest
import budget as b


class TestBudget(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:", isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE policy(mode TEXT, allowed INT, used INT)")
        self.db.execute("INSERT INTO policy VALUES('eco', 3, 0)")

    def test_migrate_legacy_and_idempotent(self):
        b.migrate(self.db)
        b.reserve(self.db, "t1", day="2026-12-21")
        b.migrate(self.db)
        b.reserve(self.db, "t2", day="2026-12-21")
        b.reserve(self.db, "t3", day="2026-12-21")
        with self.assertRaises(ValueError):
            b.reserve(self.db, "t4", day="2026-12-21")

    def test_day_rollover_and_no_partial_deduct(self):
        b.migrate(self.db)
        b.configure(self.db, total=3, daily=2, per_task=1)
        b.reserve(self.db, "t1", day="2026-12-21")
        with self.assertRaises(ValueError):
            b.reserve(self.db, "t1", day="2026-12-21")
        b.reserve(self.db, "t2", day="2026-12-21")
        with self.assertRaises(ValueError):
            b.reserve(self.db, "t3", day="2026-12-21")
        b.reserve(self.db, "t3", day="2026-12-22")
        with self.assertRaises(ValueError):
            b.reserve(self.db, "t4", day="2026-12-22")

    def test_per_task_cross_day_accumulation(self):
        b.migrate(self.db)
        b.configure(self.db, total=10, daily=2, per_task=2)
        b.reserve(self.db, "job", day="2026-12-21")
        b.reserve(self.db, "job", day="2026-12-22")
        with self.assertRaises(ValueError):
            b.reserve(self.db, "job", day="2026-12-23")
        b.reserve(self.db, "other", day="2026-12-23")

    def test_limit_over_ten(self):
        b.migrate(self.db)
        b.configure(self.db, total=12, daily=12, per_task=12)
        for _ in range(12):
            b.reserve(self.db, "big", day="2026-12-21")
        with self.assertRaises(ValueError):
            b.reserve(self.db, "big", day="2026-12-21")

    def test_cancel_limit_and_zero_pause(self):
        b.migrate(self.db)
        b.configure(self.db, total=-1, daily=-1, per_task=-1)
        for _ in range(15):
            b.reserve(self.db, "u", day="2026-12-21")
        for key in ("total", "daily", "per_task"):
            b.configure(self.db, **{"total": -1, "daily": -1, "per_task": -1, key: 0})
            with self.assertRaises(ValueError):
                b.reserve(self.db, "u", day="2026-12-21")

    def test_reconfigure_keeps_history(self):
        b.migrate(self.db)
        b.configure(self.db, total=5, daily=5, per_task=5)
        b.reserve(self.db, "a", day="2026-12-21")
        b.reserve(self.db, "a", day="2026-12-21")
        for key, task, day in (
            ("total", "b", "2026-12-21"),
            ("daily", "b", "2026-12-21"),
            ("per_task", "a", "2026-12-22"),
        ):
            b.configure(self.db, **{"total": 5, "daily": 5, "per_task": 5, key: 2})
            with self.assertRaises(ValueError):
                b.reserve(self.db, task, day=day)
        b.reserve(self.db, "b", day="2026-12-22")


if __name__ == "__main__":
    unittest.main()

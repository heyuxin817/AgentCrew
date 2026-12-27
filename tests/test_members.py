import concurrent.futures
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent-crew/scripts"))
import agentcrew as crew
import members
import budget
import options


class Team(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        crew.init(self.home, "standard", 1)
        self.db = crew.connect(self.home)
        self.addCleanup(self.db.close)
        for name, task, model in [
            ("alice", "a", "one"),
            ("bob", "b", "two"),
            ("alice", "c", "one"),
        ]:
            if task != "c":
                members.register(self.db, name, "mock", model)
            crew.add(
                self.db,
                NS(
                    id=task,
                    member=name,
                    pool=None,
                    peer=None,
                    goal="example",
                    contains="",
                    json_object=False,
                    after=[],
                ),
            )

    # Reviewed contributions from the isolated Gemini planner and reviewer.
    def test_role_notes(self):
        members.remember(self.db, "a", "canary secret")
        self.assertIn("canary secret", members.notes(self.db, "alice"))
        self.assertNotIn("canary secret", members.notes(self.db, "bob"))
        for key in ["a", "b", "c"]:
            prompt = crew.prompt_for(self.db, self.home, crew.job(self.db, key), False)
            self.assertEqual("canary secret" in prompt, key != "b")

    def test_last_slot(self):
        budget.reserve(self.db, "agent_a_task")
        with self.assertRaises(ValueError):
            budget.reserve(self.db, "agent_b_task")
        self.assertEqual(budget.snapshot(self.db)["used"], 1)

    def test_two_connections_one_slot(self):
        # WorkBuddy review: race the two connections, not just sequential calls.
        gate = threading.Barrier(2, timeout=5)

        def run(key):
            db = crew.connect(self.home)
            try:
                gate.wait()
                budget.reserve(db, key)
                return True
            except ValueError:
                return False
            finally:
                db.close()

        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(run, ["a", "b"])), 1)
        self.assertEqual(budget.snapshot(self.db)["used"], 1)

    def test_slots(self):
        def claim(k):
            return crew.claim(self.db, NS(only=k, live=None))

        self.assertTrue(claim("a"))
        self.assertIsNone(claim("c"))
        self.assertTrue(claim("b"))
        self.assertEqual(len(members.busy(self.db)), 2)
        slots = [("antigravity", "first", "gemini-a")]
        self.assertTrue(members.conflicts(slots, "antigravity", None))
        self.assertTrue(
            members.conflicts(
                slots, "antigravity", dict(name="other", model="gemini-a")
            )
        )
        self.assertFalse(
            members.conflicts(
                slots, "antigravity", dict(name="other", model="gemini-b")
            )
        )
        self.assertTrue(
            members.conflicts([("workbuddy", "a", "hy3")], "codebuddy", None)
        )

    def test_targeted_send(self):
        crew.control(
            self.db, self.home, NS(command="send", id="a", to="b", text="targeted note")
        )
        for k in "abc":
            self.assertEqual(
                "targeted note"
                in crew.prompt_for(self.db, self.home, crew.job(self.db, k), False),
                k == "b",
            )

    def test_once(self):
        members.register(self.db, "qa", "workbuddy", "hy3")
        crew.add(
            self.db,
            NS(
                id="qa",
                member="qa",
                pool=None,
                peer=None,
                goal="qa",
                contains="",
                json_object=False,
                after=[],
            ),
        )
        self.assertFalse(members.consent(self.db, "qa"))
        members.allow(self.db, "qa")
        members.reserve(self.db, "qa")
        with self.assertRaises(ValueError):
            members.reserve(self.db, "qa")
        with self.assertRaises(sqlite3.IntegrityError):
            members.allow(self.db, "qa")

    def test_unknown_or_low_quota(self):
        import json

        for f in (None, 0.0):
            buckets = [
                dict(id="gemini-" + k, remaining_fraction=f) for k in ("weekly", "5h")
            ]
            raw = json.dumps(
                dict(command=dict(data=dict(groups=[dict(buckets=buckets)])))
            )
            with patch("options.subprocess.run", return_value=NS(stdout=raw)):
                with self.assertRaises(ValueError):
                    options.quota("agy", "gemini-a", home=self.home)
        options.save_agy_guard_policy(self.home, min_5h=10, min_weekly=25)
        for f in (0.09, 0.23):
            buckets = [
                dict(id="gemini-" + k, remaining_fraction=f) for k in ("weekly", "5h")
            ]
            raw = json.dumps(
                dict(command=dict(data=dict(groups=[dict(buckets=buckets)])))
            )
            with patch("options.subprocess.run", return_value=NS(stdout=raw)):
                with self.assertRaises(ValueError):
                    options.quota("agy", "gemini-a", home=self.home)

    def test_pair_cli(self):
        import subprocess
        import json

        self.db.execute("UPDATE jobs SET goal='[slow]' WHERE id IN ('a','b')")
        cmd = [
            sys.executable,
            "-I",
            "-B",
            crew.__file__,
            "--home",
            str(self.home),
            "pair",
            "a",
            "b",
        ]
        r = subprocess.run(cmd, capture_output=True, timeout=35, check=True)
        self.assertTrue(
            all(x["exit_code"] == 0 for x in json.loads(r.stdout)["results"])
        )
        self.assertTrue(all(crew.job(self.db, k)["state"] == "review" for k in "ab"))
        times = dict(
            self.db.execute(
                "SELECT kind,max(ts) FROM events WHERE kind='running' GROUP BY kind"
            )
        )
        self.assertLess(
            times["running"],
            self.db.execute(
                "SELECT min(ts) FROM events WHERE kind='review'"
            ).fetchone()[0],
        )

    def test_agy_session_no_credit_overages(self):
        import json

        cmd = crew.command(
            "antigravity",
            "agy.exe",
            {},
            False,
            NS(model="gemini-4-neon-low", timeout=90),
        )
        self.assertFalse(json.loads(cmd[cmd.index("--settings") + 1])["useG1Credits"])
        self.assertIn("--no-server", cmd)

    def test_withdrawn_free_model_stops_before_launch(self):
        import os

        args = NS(
            live="workbuddy",
            exe="codebuddy.exe",
            confirm_included=True,
            model="hy4flash-free",
            permission="read-only",
            workspace=None,
            difficulty="auto",
            timeout=20,
            idle_timeout=0,
        )
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("options.models", return_value=["hy4.1-flash-paid"]),
        ):
            with self.assertRaisesRegex(ValueError, "no fallback"):
                options.prepare(self.db, self.home, args, {"goal": "QA"}, "workbuddy")

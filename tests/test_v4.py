"""Real subprocess and SQLite integration with a local CLI double, no provider calls."""

import os
import sys
import tempfile
import unittest
import json
import threading
import argparse
import concurrent.futures
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent-crew/scripts"))
import agentcrew as c
import options
import budget

FAKE = """
from pathlib import Path
import json,sys,time,os
prompt=sys.stdin.read()
assert "BREEZEBLUE_API_KEY" not in os.environ
if "slow" in prompt:time.sleep(3)
if "heartbeat" in prompt:
 for i in range(5):
  print(json.dumps({"type":"progress"}),flush=True)
  time.sleep(.36)
if sys.argv[sys.argv.index('--sandbox')+1]=='workspace-write':
 assert "Perform the requested work" in prompt
 Path('example.txt').write_text('local only')
text='plain answer' if 'plain' in prompt else 'notes\\nAGENTCREW: '+json.dumps({'kind':'result','text':'done'})
print(json.dumps({'type':'item.completed','item':{'type':'agent_message','text':text}}))
"""


class V4(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.home = root / "ledger"
        self.project = root / "work"
        self.project.mkdir()
        self.script = root / "fixture.py"
        self.script.write_text(FAKE)
        p = patch.dict(
            os.environ, {"BREEZEBLUE_API_KEY": "fake", "HOME": str(root)}, clear=True
        )
        if os.name == "nt":
            p = patch.dict(
                os.environ,
                dict(
                    USERPROFILE=str(root),
                    SystemRoot=os.environ["SystemRoot"],
                    BREEZEBLUE_API_KEY="fake",
                    TEMP=str(root),
                    TMP=str(root),
                ),
                clear=True,
            )
        p.start()
        self.addCleanup(p.stop)
        z = patch.object(c, "say")
        z.start()
        self.addCleanup(z.stop)
        c.init(self.home, "eco", 40)
        self.db = c.connect(self.home)
        self.addCleanup(self.db.close)

    def runjob(self, goal, mode="workspace", auth="test", idle=0, total=6):
        c.add(
            self.db,
            NS(
                id="test",
                goal=goal,
                contains="",
                json_object=False,
                agent="codex",
                after=[],
                peer=None,
                pool=[],
            ),
        )
        a = NS(
            live="codex",
            only="test",
            command="run",
            workspace=self.project,
            permission=mode,
            authorize=auth,
            timeout=total,
            idle_timeout=idle,
            model=None,
            difficulty="auto",
            confirm_included=True,
            exe=sys.executable,
            claimed=threading.Event(),
        )
        options.prepare(self.db, self.home, a, c.job(self.db, "test"), "codex")
        f = c.command
        with patch.object(
            c,
            "command",
            lambda *args: [sys.executable, "-I", str(self.script), *f(*args)[1:]],
        ):
            with patch.object(c.guard, "codex_quota", return_value="mock"):
                c.worker(self.home, a)
        return c.job(self.db, "test")

    def test_write(self):
        j = self.runjob("edit")
        self.assertEqual(j["state"], "review", j["note"])
        self.assertEqual(c.read_verified(self.home, j), "done")
        self.assertEqual((self.project / "example.txt").read_text(), "local only")

    def test_read(self):
        j = self.runjob("plain", "read-only")
        self.assertEqual(c.read_verified(self.home, j), "plain answer")
        self.assertFalse((self.project / "example.txt").exists())

    def test_auth(self):
        with self.assertRaises(ValueError):
            self.runjob("edit", "authorized", "other")
        self.assertEqual(budget.snapshot(self.db)["used"], 0)

    def test_idle(self):
        self.assertEqual(self.runjob("slow", idle=1)["note"], "Idle timeout")

    def test_heartbeat(self):
        self.assertEqual(
            self.runjob("heartbeat", "authorized", idle=1, total=0)["state"], "review"
        )

    def test_settings(self):
        p = argparse.ArgumentParser()
        options.flags(p, True)
        options.prefs(
            self.db,
            "codex",
            p.parse_args(
                ["--model", "default", "--hard-model", "pro", "--timeout", "4500"]
            ),
        )
        parser = argparse.ArgumentParser()
        options.flags(parser)
        for args, expected in [
            ([], "pro"),
            (["--model", "manual"], "manual"),
            (["--difficulty", "normal"], "default"),
        ]:
            a = parser.parse_args(args)
            a.live = None
            options.prepare(self.db, self.home, a, {"goal": "多 SKU 对比"}, "codex")
            self.assertEqual((a.model, a.timeout), (expected, 4500))
        with self.assertRaises(ValueError):
            options.check("codex", {"model": "a & calc"})

    def test_approval(self):
        p = argparse.ArgumentParser()
        options.flags(p)
        a = p.parse_args([])
        a.live = "codex"
        a.exe = sys.executable
        a.live = "dsh"
        with self.assertRaisesRegex(ValueError, "confirm included"):
            options.prepare(self.db, self.home, a, {"goal": "x"}, "codex")
        a.live = "codex"
        a.confirm_included = True
        with (
            patch.dict(os.environ, {"OPENAI_API_KEY": "test"}),
            self.assertRaisesRegex(ValueError, "Paid API"),
        ):
            options.prepare(self.db, self.home, a, {"goal": "x"}, "codex")

    def test_ag(self):
        a = NS(model="gemini-4-neon-medium", permission="read-only", timeout=4500)
        cmd = c.command("antigravity", "agy.exe", {}, False, a)
        self.assertIn(a.model, cmd)
        self.assertIn("4500s", cmd)
        a.timeout = 0
        self.assertIn("0s", c.command("antigravity", "agy.exe", {}, False, a))
        for k in ["3p", "gemini"]:
            for val in [0.0, 0.8]:
                buckets = [
                    {"id": k + "-" + q, "remaining_fraction": val}
                    for q in ["5h", "weekly"]
                ]
                raw = json.dumps(
                    dict(command=dict(data=dict(groups=[dict(buckets=buckets)])))
                )
                model = "claude-test" if k == "3p" else "gemini-test"
                with patch.object(
                    options.subprocess, "run", return_value=NS(stdout=raw)
                ):
                    if val == 0.8:
                        self.assertIn(k, options.quota("stub", model))
                    else:
                        with self.assertRaises(ValueError):
                            options.quota("stub", model)

    def test_parallel_reservations(self):
        budget.configure(self.db, total=-1, daily=7, per_task=-1)

        def launch(i):
            db = c.connect(self.home)
            try:
                budget.reserve(db, str(i))
                return 1
            except ValueError:
                return 0
            finally:
                db.close()

        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            self.assertEqual(sum(pool.map(launch, range(30))), 7)

    def test_individual(self):
        budget.configure(self.db, per_task=1, task="a", cap=2)
        for task in ["a", "b", "a"]:
            budget.reserve(self.db, task)
        for task in ["a", "b"]:
            with self.assertRaises(ValueError):
                budget.reserve(self.db, task)

    def test_migrate_events(self):
        db = __import__("sqlite3").connect(":memory:", isolation_level=None)
        self.addCleanup(db.close)
        db.executescript("""CREATE TABLE policy(mode,allowed,used);
  INSERT INTO policy VALUES('eco', 8, 2);
  CREATE TABLE events(id,kind,ts,body);
  INSERT INTO events VALUES('a','running',strftime('%s','now'),'codex'),
  ('a','running',strftime('%s','now'),'codebuddy'),
  ('a','running',strftime('%s','now'),'mock');""")
        for _ in range(2):
            budget.migrate(db)
        self.assertEqual(budget.snapshot(db, "a")["task_used"], 2)
        self.assertEqual(budget.snapshot(db)["today"], 2)
        budget.configure(db, daily=2)
        with self.assertRaises(ValueError):
            budget.reserve(db, "another")

    def test_no_automatic_write(self):
        p = argparse.ArgumentParser()
        options.flags(p)
        a = p.parse_args(
            [
                "--permission",
                "authorized",
                "--workspace",
                str(self.project),
                "--authorize",
                "a",
                "--confirm-included",
            ]
        )
        a.command = "auto"
        a.live = "codex"
        a.exe = sys.executable
        with self.assertRaisesRegex(ValueError, "manual"):
            options.prepare(self.db, self.home, a, {"id": "a", "goal": "edit"}, "codex")
        a.command = "run"
        a.workspace = self.home
        with self.assertRaisesRegex(ValueError, "ledger"):
            options.prepare(self.db, self.home, a, {"id": "a", "goal": "edit"}, "codex")

    def test_cli_models(self):
        with patch.object(
            options.subprocess,
            "run",
            return_value=NS(stdout=b"Fetching models...\ngemini-4-neon-medium\tNeon\n"),
        ):
            self.assertEqual(
                options.models("antigravity", "agy.exe"), ["gemini-4-neon-medium"]
            )

    def test_never_disable_both(self):
        with self.assertRaises(ValueError):
            options.check("codex", {"timeout": 0, "idle_timeout": 0})

    def test_peer(self):
        cmd = c.command(
            "codex", "codex", {}, True, NS(permission="authorized", model="sample")
        )
        self.assertIn("read-only", cmd)
        self.assertNotIn("workspace-write", cmd)

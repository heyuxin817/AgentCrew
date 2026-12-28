import json
import subprocess
import sys
import tempfile
import unittest
import sqlite3
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "agent-crew" / "scripts" / "agentcrew.py"
spec = importlib.util.spec_from_file_location("crew", CLI)
crew = importlib.util.module_from_spec(spec)
spec.loader.exec_module(crew)


class Offline(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="模拟 空格 ")
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.cmd = [sys.executable, "-I", str(CLI), "--home", str(self.home)]
        self.call("init", "--mode", "standard")

    def call(self, *args, fail=False):
        p = subprocess.run(
            self.cmd + list(map(str, args)), capture_output=True, timeout=15
        )
        self.assertEqual(p.returncode, 2 if fail else 0, p.stdout + p.stderr)
        return json.loads(p.stdout.splitlines()[-1])

    def show(self, key="a"):
        return self.call("show", key)

    def test_ask_review(self):
        self.call(
            "add",
            "a",
            "[ask]",
            "--peer",
            "mock-peer",
            "--json-object",
            "--contains",
            "3",
        )
        self.call("run")
        ref = self.show()["events"][-1]["seq"]
        self.call("answer", "a", ref - 1, "by ID", fail=True)
        self.call("answer", "a", ref, "by ID")
        self.call("run")
        self.call("review", "a")
        self.call("run")
        j = self.show()
        self.assertEqual(j["reviewed"], 1)
        self.assertEqual(j["state"], "review")
        self.assertEqual(
            self.call("approve", "a", j["hash"], "total checked")["state"], "accepted"
        )

    def test_bad_retry(self):
        self.call("add", "a", "[bad]", "--json-object")
        self.call("run")
        self.assertEqual(self.show()["state"], "failed")
        self.call("reject", "a", "repair JSON")
        self.call("run")
        self.assertEqual(self.show()["state"], "review")
        self.call("reject", "a", "again")
        self.call("run")
        self.call("reject", "a", "again", fail=True)

    def test_empty_exit(self):
        self.call("add", "a", "[empty]")
        self.call("run")
        self.assertEqual(self.show()["state"], "failed")

    def test_repeated_question(self):
        self.call("add", "a", "[repeat]")
        self.call("run")
        self.call("answer", "a", self.show()["events"][-1]["seq"], "yes")
        self.call("run")
        self.assertEqual(self.show()["state"], "failed")

    def test_tamper(self):
        self.call("add", "a", "summary")
        self.call("run")
        j = self.show()
        (self.home / j["artifact"]).write_text("changed")
        self.call("approve", "a", j["hash"], "ok", fail=True)
        self.assertEqual(self.show()["state"], "review")

    def test_dependencies(self):
        self.call("add", "a", "first")
        self.call("add", "b", "second", "--after", "a")
        self.call("run")
        self.assertEqual(self.show("b")["turn"], 0)
        self.call("send", "a", "b", "context from A")
        self.call("approve", "a", self.show()["hash"], "ok")
        self.call("run")
        j = self.show("b")
        self.assertIn(
            "context from A",
            (self.home / j["artifact"])
            .with_name("input.txt")
            .read_text(encoding="utf8"),
        )

    def test_pool(self):
        for k in "ab":
            self.call("add", k, k, "--pool", "mock", "mock-peer")
        self.assertNotEqual(self.show()["agent"], self.show("b")["agent"])
        self.call("run")
        self.assertEqual(self.show("b")["state"], "review")

    def test_no_live(self):
        self.call("add", "a", "never execute", "--agent", "codex")
        self.call("run")
        self.assertEqual(self.show()["turn"], 0)
        db = crew.connect(self.home)
        try:
            import argparse

            a = argparse.Namespace(live="codex", only="a")
            self.assertIsNone(crew.claim(db, a))
            db.execute("update policy set allowed=1")
            self.assertTrue(crew.claim(db, a))
            db.execute("update jobs set state='queued'")
            self.assertIsNone(crew.claim(db, a))
        finally:
            db.close()

    def test_cancel(self):
        self.call("add", "a", "[slow]")
        with subprocess.Popen(self.cmd + ["run"], stdout=subprocess.PIPE) as p:
            line = p.stdout.readline()
            self.assertIn(b"running", line)
            self.call("cancel", "a")
            p.wait(timeout=6)
        self.assertEqual(self.show()["state"], "cancelled")

    def test_timeout(self):
        self.call("add", "a", "[slow]")
        self.call("run", "--timeout", "1")
        self.assertEqual(self.show()["state"], "timeout")

    def test_crash(self):
        self.call("add", "a", "fake")
        with sqlite3.connect(self.home / "crew.sqlite") as db:
            db.execute("update jobs set state='running'")
        db.close()
        self.call("recover", "a", fail=True)
        self.call("recover", "a", "--checked")
        self.call("run")
        self.assertEqual(self.show()["state"], "interrupted")

    def test_formats(self):
        response = '{"kind":"result","text":"ok"}'
        for target, data in [
            (
                "codex",
                {
                    "type": "item.completed",
                    "item": {"type": "agent_message", "text": response},
                },
            ),
            ("codebuddy", {"result": response}),
        ]:
            self.assertEqual(
                crew.parse_result(target, json.dumps(data)), ("result", "ok")
            )
        with self.assertRaises(ValueError):
            crew.parse_result("mock", '{"kind":"result","text":""}')

    def test_codebuddy_events(self):
        ok = {
            "type": "result",
            "subtype": "success",
            "result": json.dumps({"kind": "question", "text": "rule?"}),
        }
        self.assertEqual(
            crew.parse_result("codebuddy", json.dumps([{"type": "init"}, ok])),
            ("question", "rule?"),
        )
        for data in [
            [],
            None,
            [ok, {"type": "assistant"}],
            [dict(ok, is_error=True)],
            [dict(ok, subtype="error")],
        ]:
            with self.assertRaises(ValueError):
                crew.parse_result("codebuddy", json.dumps(data))

    def test_concurrent_claim(self):
        self.call("add", "a", "once")
        with subprocess.Popen(self.cmd + ["run"], stdout=subprocess.DEVNULL) as p:
            self.call("run")
            self.assertEqual(p.wait(timeout=8), 0)
        self.assertEqual(self.show()["turn"], 1)
        self.assertEqual(self.show()["state"], "review")

    def auto(self, answers, expected, limit=3):
        config = self.home / "rules.json"
        config.write_text(
            json.dumps({"answers": answers, "checks": {"total": {"equals": expected}}}),
            encoding="utf8",
        )
        return self.call("auto", "a", "--policy", config, "--limit", limit)

    def test_auto_full(self):
        self.call("add", "a", "[ask]", "--json-object")
        result = self.auto({"Count by ID?": "group on identifier"}, 3)
        self.assertEqual(result, {"launches": 3, "retries": 1, "state": "accepted"})
        j = self.show()
        self.assertTrue(any(e["ref"] for e in j["events"]))
        self.assertEqual(self.call("status")["policy"]["used"], 0)

    def test_auto_unknown_and_limit(self):
        self.call("add", "a", "[ask]")
        self.assertEqual(self.auto({}, 3)["state"], "paused")
        self.assertEqual(self.show()["state"], "waiting")
        self.assertEqual(self.auto({"Count by ID?": "group"}, 3, 1)["state"], "paused")
        self.assertEqual(self.show()["turn"], 2)
        self.assertEqual(self.auto({}, 3)["state"], "accepted")

    def test_auto_no_implicit_live(self):
        self.call("add", "a", "test", "--agent", "codebuddy")
        self.assertIn(
            "error",
            self.call(
                "auto",
                "a",
                "--policy",
                ROOT / "agent-crew/references/example.json",
                fail=True,
            ),
        )
        self.assertEqual(self.show()["turn"], 0)

    def test_auto_retry_limit(self):
        self.call("add", "a", "test")
        self.assertEqual(self.auto({}, 42, 6)["state"], "paused")
        self.assertEqual(self.show()["retries"], 2)

    def test_auto_cost_gate(self):
        event = {"result": json.dumps({"kind": "result", "text": "ok"})}
        for price in (None, True, 0.1):
            with self.assertRaises(ValueError):
                crew.parse_result(
                    "codebuddy", json.dumps(dict(event, total_cost_usd=price)), True
                )
        self.assertEqual(
            crew.parse_result(
                "codebuddy", json.dumps(dict(event, total_cost_usd=0)), True
            ),
            ("result", "ok"),
        )

    def test_auto_nested(self):
        rules = {"status.title": {"max_chars": 5, "contains": ["答复"]}}
        self.assertTrue(crew.supervisor.review({"status": {"title": "待处理"}}, rules))
        self.assertFalse(crew.supervisor.review({"status": {"title": "待答复"}}, rules))
        self.assertTrue(
            crew.supervisor.review({"status": {"title": "等待主管答复"}}, rules)
        )
        self.assertTrue(
            crew.supervisor.review({"total": True}, {"total": {"equals": 1}})
        )

    def test_dsh_command(self):
        from unittest.mock import patch

        with patch.object(crew, "dsh_route", return_value="official"):
            self.assertNotIn("--patch", crew.command("dsh", "dsh.cmd", {}, False))
        with patch.object(crew, "dsh_route", return_value="workbuddy"):
            cmd = crew.command("dsh", "dsh.cmd", {}, False)
        self.assertEqual(cmd[:4], ["dsh.cmd", "--profile", "headless", "--patch"])
        self.assertEqual(Path(cmd[4]).name, "workbuddy.yml")
        self.assertEqual(cmd[5:], ["--permission-mode", "read-only", "-"])
        body = Path(cmd[4]).read_text(encoding="utf8")
        self.assertIn("http://127.0.0.1:7863/v1", body)
        self.assertIn("provider: work", body)
        self.assertNotIn("11434", body)
        self.assertEqual(
            crew.parse_result("dsh", '{"kind":"question","text":"ok?"}'),
            ("question", "ok?"),
        )

    def test_ag_receipt(self):
        raw = json.dumps(
            {
                "status": "SUCCESS",
                "response": json.dumps({"kind": "question", "text": "AUDIENCE"}),
            }
        )
        self.assertEqual(
            crew.parse_result("antigravity", raw), ("question", "AUDIENCE")
        )
        with self.assertRaises(ValueError):
            crew.parse_result("antigravity", raw.replace("SUCCESS", "ERROR"))
        with self.assertRaises(ValueError):
            crew.command("antigravity", "agentapi.bat", {}, False)
        cmd = crew.command("antigravity", "agy.exe", {}, False)
        self.assertIn("--disable-slash-commands", cmd)
        self.assertIn("gemini-4-hydrogen-medium", cmd)
        self.assertIn("600s",cmd)

    def test_dsh_overlay(self):
        from unittest.mock import patch

        cfg = self.home / "local.yml"
        cfg.write_bytes(b"[]")
        with patch.dict(
            "os.environ",
            {"AGENTCREW_DSH_PATCH": str(cfg), "AGENTCREW_DSH_SHA": crew.digest(b"[]")},
        ):
            with self.assertRaises(ValueError):
                crew.command("dsh", "dsh.cmd", {}, False)
            cfg.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                crew.command("dsh", "dsh.cmd", {}, False)

    def test_bad_id(self):
        self.call("add", "../evil", "test", fail=True)
        self.call("add", "a", "test", "--after", "a", fail=True)
        self.call("add", "a", "test")
        self.call("add", "a", "test", fail=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)

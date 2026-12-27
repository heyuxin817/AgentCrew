import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent-crew/scripts"))
import cdp
import monitor
import relay

c = relay.c


class RelayTests(unittest.TestCase):
    def test_quota(self):
        self.assertEqual(relay.pick("codex", lambda t: t == "antigravity"), "antigravity")
        self.assertEqual(relay.pick("antigravity", lambda t: t == "codex"), "codex")
        self.assertIsNone(relay.pick("codex", lambda t: False))
        data = dict(
            primary=dict(windowDurationMins=300, usedPercent=1, resetsAt=4000000000),
            secondary=dict(windowDurationMins=10080, usedPercent=1, resetsAt=4000000000),
        )
        with self.assertRaises(ValueError):
            c.guard.safe_relay(data)
        data["credits"] = dict(hasCredits=True, unlimited=False, balance="1")
        with self.assertRaises(ValueError):
            c.guard.safe_relay(data)

    def test_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            c.init(home, "standard", 2)
            db = c.connect(home)
            c.add(
                db,
                NS(
                    id="safe",
                    agent="codex",
                    goal="Test",
                    after=[],
                    contains="ok",
                    json_object=False,
                    pool=None,
                    peer=None,
                ),
            )

            def restore(_):
                self.assertEqual(
                    json.loads((home / "relay/checkpoint.json").read_text())["status"],
                    "waiting-quota",
                )

            with (
                patch.object(c, "discover", return_value={"antigravity": {"path": "agy"}}),
                patch.object(relay, "ready", side_effect=[False, False, False, True]),
                patch.object(relay, "pick_ag_model", return_value=None),
                patch("relay.time.sleep", side_effect=restore),
                patch("relay.subprocess.run", return_value=NS(returncode=2)) as run,
            ):
                relay.run(home, ["safe"])
                self.assertEqual(run.call_count, 1)
                self.assertEqual(c.job(db, "safe")["agent"], "antigravity")
                self.assertEqual(
                    json.loads((home / "relay/checkpoint.json").read_text())["status"],
                    "manual-check",
                )
            # Also verify `#handoff` channel logged the automatic quota handoff
            handoff_msgs = c.chat.read(db, channel="handoff")
            self.assertTrue(any("自动交接" in m["body"] and "antigravity" in m["body"] for m in handoff_msgs))
            db.close()

    def test_text(self):
        with (
            patch("monitor.reserve_chat"),
            patch.object(c.cdp, "check_bound", return_value=True),
            patch.object(c.cdp, "run_prompt", return_value="OK"),
        ):
            for tool in ["doubao", "muse"]:
                self.assertEqual(
                    monitor._chat_reply_for_member(
                        None, dict(tool=tool, model=tool), "hi", [], {}, allow_web_text=True
                    ),
                    "OK",
                )

    def test_handoff_center_mutex_and_checkpoint_resume(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            home = Path(tmp).resolve()
            c.init(home, "standard", 4)
            db = c.connect(home)
            self.addCleanup(db.close)
            c.add(
                db,
                NS(
                    id="step-a",
                    agent="codex",
                    goal="First",
                    after=[],
                    contains="PASS_A",
                    json_object=False,
                    pool=None,
                    peer=None,
                ),
            )
            fake_handoff = home / "fake_handoff.py"
            fake_handoff.write_text(
                'import json, sys; print(json.dumps({"busy": True, "agent": "Codex"}))',
                encoding="utf-8",
            )
            # Busy by Codex -> Antigravity relay pauses at handoff-busy without modifying job
            relay.run(
                home,
                ["step-a"],
                once=True,
                handoff_id="AgentCrew-0.6",
                self_agent="Antigravity",
                handoff_script=fake_handoff,
            )
            cp = json.loads((home / "relay/checkpoint.json").read_text(encoding="utf-8"))
            self.assertEqual(cp["status"], "handoff-busy")
            self.assertEqual(c.job(db, "step-a")["agent"], "codex")

            # Release lock -> resume from checkpoint without passing task list
            def fake_exec(cmd, **kw):
                if "fake_handoff.py" in " ".join(map(str, cmd)):
                    return NS(returncode=0, stdout=b'{"busy": false, "agent": "Codex"}')
                run_dir = home / "runs" / "step-a" / "1"
                run_dir.mkdir(parents=True, exist_ok=True)
                art = run_dir / "result.txt"
                body = b"PASS_A verified output"
                art.write_bytes(body)
                wdb = c.connect(home)
                c.change(
                    wdb,
                    "step-a",
                    "review",
                    "done",
                    turn=1,
                    artifact=str(art.relative_to(home)),
                    hash=c.digest(body),
                )
                wdb.close()
                return NS(returncode=0, stdout=b"")

            with (
                patch.object(c, "discover", return_value={"antigravity": {"path": "agy"}}),
                patch.object(relay, "ready", side_effect=lambda tools, t, *a: t == "antigravity"),
                patch("relay.subprocess.run", side_effect=fake_exec),
            ):
                relay.run(
                    home,
                    resume=True,
                    once=True,
                    handoff_id="AgentCrew-0.6",
                    self_agent="Antigravity",
                    handoff_script=fake_handoff,
                )
            cp2 = json.loads((home / "relay/checkpoint.json").read_text(encoding="utf-8"))
            self.assertEqual(cp2["status"], "complete")
            self.assertEqual(c.job(db, "step-a")["state"], "accepted")
            db.close()

    def test_dead_pid_and_readonly_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            c.init(home, "standard", 2)
            db = c.connect(home)
            c.add(
                db,
                NS(
                    id="stuck",
                    agent="antigravity",
                    goal="Check",
                    after=[],
                    contains="ok",
                    json_object=False,
                    pool=None,
                    peer=None,
                ),
            )
            c.change(db, "stuck", "running", "antigravity", turn=1, owner=99999999)
            with patch.object(relay, "pid_alive", return_value=False):
                # Without recover_readonly: transitions dead running -> interrupted, stops at manual-check
                j1 = relay.recover_if_safe(db, home, c.job(db, "stuck"), recover_readonly=False)
                self.assertEqual(j1["state"], "interrupted")
                # With recover_readonly: safely requeues within retry cap
                j2 = relay.recover_if_safe(db, home, j1, recover_readonly=True)
                self.assertEqual(j2["state"], "queued")
                self.assertEqual(j2["retries"], 1)
            db.close()

    def test_cdp_stealth_and_window_reuse(self):
        fake_client = MagicMock()
        fake_client.call.return_value = {
            "userAgent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) HeadlessChrome/159.0.8154.113 Safari/537.36"
        }
        cdp._apply_stealth(fake_client, "sess-1")
        methods = [call.args[0] for call in fake_client.call.call_args_list]
        self.assertIn("Emulation.setUserAgentOverride", methods)
        self.assertIn("Page.addScriptToEvaluateOnNewDocument", methods)
        ua_call = next(
            call for call in fake_client.call.call_args_list
            if call.args[0] == "Emulation.setUserAgentOverride"
        )
        params = ua_call.args[1]
        self.assertNotIn("HeadlessChrome", params["userAgent"])
        brands = [b["brand"] for b in params["userAgentMetadata"]["brands"]]
        self.assertIn("Google Chrome", brands)
        self.assertNotIn("HeadlessChrome", brands)


if __name__ == "__main__":
    unittest.main()

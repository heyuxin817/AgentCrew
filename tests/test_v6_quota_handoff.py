import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent-crew/scripts"))
import agentcrew as c
import budget
import guard
import monitor
import options
import relay
import supervisor


def _rl(rem_5h, rem_week=80.0, resets_at=4000000000, has_credits=False, balance="0", unlimited=False):
    return {
        "limitId": "codex",
        "planType": "plus",
        "rateLimitReachedType": None,
        "spendControlReached": False,
        "credits": {
            "hasCredits": has_credits,
            "unlimited": unlimited,
            "balance": balance,
        },
        "primary": {
            "windowDurationMins": 300,
            "usedPercent": round(100.0 - rem_5h, 2),
            "resetsAt": resets_at,
        },
        "secondary": {
            "windowDurationMins": 10080,
            "usedPercent": round(100.0 - rem_week, 2),
            "resetsAt": resets_at,
        },
    }


AG_TREE = [
    (101, "python.exe", r"C:\Python313\python.exe"),
    (102, "powershell.exe", r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"),
    (103, "language_server.exe", r"C:\Users\Example\AppData\Local\Programs\antigravity\resources\bin\language_server.exe"),
    (104, "Antigravity.exe", r"C:\Users\Example\AppData\Local\Programs\antigravity\Antigravity.exe"),
]

CODEX_TREE = [
    (201, "python.exe", r"C:\Python313\python.exe"),
    (202, "codex.exe", r"C:\Users\Example\.codex\bin\codex.exe"),
    (104, "Antigravity.exe", r"C:\Users\Example\AppData\Local\Programs\antigravity\Antigravity.exe"),
]

SHELL_TREE = [
    (301, "python.exe", r"C:\Python313\python.exe"),
    (302, "powershell.exe", r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"),
    (303, "explorer.exe", r"C:\Windows\explorer.exe"),
]


class QuotaAndHandoffOfflineTests(unittest.TestCase):
    def test_5h_boundaries_8_7_6_3_2_1_0_and_non_spoofable_caller(self):
        ag_caller = guard.detect_caller_identity(
            ancestors=AG_TREE, handoff_state={"busy": True, "agent": "Antigravity"}
        )
        cx_caller = guard.detect_caller_identity(ancestors=CODEX_TREE)
        sh_caller = guard.detect_caller_identity(ancestors=SHELL_TREE)
        ag_locked_by_cx = guard.detect_caller_identity(
            ancestors=AG_TREE, handoff_state={"busy": True, "agent": "Codex"}
        )

        self.assertTrue(ag_caller["verified_antigravity"])
        self.assertFalse(cx_caller["verified_antigravity"])
        self.assertEqual(cx_caller["caller"], "codex")
        self.assertFalse(sh_caller["verified_antigravity"])
        self.assertFalse(ag_locked_by_cx["verified_antigravity"])

        # 8% (>7%): Normal development allowed for both Codex and Antigravity
        r8_cx = guard.evaluate_codex_quota(_rl(8), now=1800000000, caller_info=cx_caller)
        r8_ag = guard.evaluate_codex_quota(_rl(8), now=1800000000, caller_info=ag_caller)
        self.assertEqual(r8_cx["tier"], "normal")
        self.assertEqual(r8_ag["tier"], "normal")
        self.assertEqual(guard.classify_codex_limits(_rl(8), now=1800000000)["state_label"], "正常运行")

        # 7%, 6%, 3% (2% < rem <= 7%): Reserved zone
        for pct in (7, 6, 3):
            cls = guard.classify_codex_limits(_rl(pct), now=1800000000)
            self.assertEqual(cls["state_label"], "预留额度")
            # Codex autonomous paused
            with self.assertRaisesRegex(ValueError, "reserved"):
                guard.evaluate_codex_quota(_rl(pct), now=1800000000, caller_info=cx_caller)
            # Plain shell paused even if env vars try to spoof Antigravity
            with patch.dict(os.environ, {"AGENTCREW_CALLER": "antigravity", "AGENTCREW_ALLOW_RESERVED": "1"}):
                with self.assertRaisesRegex(ValueError, "verified Antigravity required"):
                    guard.evaluate_codex_quota(_rl(pct), now=1800000000, caller_info=sh_caller)
            # Handoff locked by Codex -> rejected
            with self.assertRaisesRegex(ValueError, "verified Antigravity required"):
                guard.evaluate_codex_quota(_rl(pct), now=1800000000, caller_info=ag_locked_by_cx)
            # Verified Antigravity small task -> allowed!
            res = guard.evaluate_codex_quota(
                _rl(pct),
                now=1800000000,
                caller_info=ag_caller,
                task={"goal": "small check", "retries": 0},
                timeout_sec=120,
            )
            self.assertEqual(res["tier"], "reserved")

        # Pre-emptive single-task consumption check at 3%: heavy task (est burn 3%) would pierce <=2%
        with self.assertRaisesRegex(ValueError, "preemptive_stop"):
            guard.evaluate_codex_quota(
                _rl(3),
                now=1800000000,
                caller_info=ag_caller,
                task={"goal": "x" * 4000, "retries": 2},
                timeout_sec=500,
            )

        # 2%, 1%, 0% (<=2%): Hard stop for ALL callers (including verified Antigravity, retry, review, rework)
        for pct in (2, 1, 0):
            cls = guard.classify_codex_limits(_rl(pct), now=1800000000)
            self.assertEqual(cls["state_label"], "等待恢复")
            for caller in (cx_caller, sh_caller, ag_caller):
                with self.assertRaisesRegex(ValueError, "hard_stop"):
                    guard.evaluate_codex_quota(
                        _rl(pct),
                        now=1800000000,
                        caller_info=caller,
                        task={"goal": "tiny review", "retries": 1},
                        timeout_sec=60,
                    )

    def test_unknown_expired_and_paid_balance_pause(self):
        ag_caller = {"caller": "antigravity", "verified_antigravity": True}
        # Unknown / missing payload
        self.assertEqual(guard.classify_codex_limits(None)["state_label"], "保护性暂停")
        with self.assertRaises(ValueError):
            guard.evaluate_codex_quota({}, now=1800000000, caller_info=ag_caller)
        # Expired window (resetsAt <= now)
        expired = _rl(85, resets_at=1700000000)
        self.assertEqual(guard.classify_codex_limits(expired, now=1800000000)["state_label"], "保护性暂停")
        with self.assertRaisesRegex(ValueError, "expired"):
            guard.evaluate_codex_quota(expired, now=1800000000, caller_info=ag_caller)
        # Unconfirmed / non-zero paid credits
        paid = _rl(85, has_credits=True, balance="10.00")
        self.assertEqual(guard.classify_codex_limits(paid, now=1800000000)["state_label"], "保护性暂停")
        with self.assertRaisesRegex(ValueError, "paid balance present"):
            guard.evaluate_codex_quota(paid, now=1800000000, caller_info=ag_caller)
        # Weekly <= 15% protection preserved
        low_week = _rl(50, rem_week=15)
        self.assertEqual(guard.classify_codex_limits(low_week, now=1800000000)["state_label"], "等待恢复")
        with self.assertRaisesRegex(ValueError, "weekly_stop"):
            guard.evaluate_codex_quota(low_week, now=1800000000, caller_info=ag_caller)

    def test_hard_stop_blocks_retry_peer_review_rework_and_chat(self):
        # Distinct author/reviewer tools, local fake CLI only. Never attempt a provider call.
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            home = Path(tmp).resolve()
            c.init(home, "standard", 10)
            db = c.connect(home)
            try:
                c.add(db, NS(id="primary", agent="codex", goal="Fix formatting",
                             after=[], contains="FIXED", json_object=False, pool=None, peer="antigravity"))
                fake_cli = home / "fake_codex.py"
                fake_cli.write_text(
                    "import json; print(json.dumps({'type':'item.completed','item':{'type':'agent_message','text':json.dumps({'kind':'result','text':'FIXED'})}}))",
                    encoding="utf-8",
                )
                ag_caller = {"caller": "antigravity", "verified_antigravity": True, "evidence": "simulation"}

                def args(key):
                    a = NS(only=key, live="codex", workspace=None, permission="read-only",
                           authorize=None, timeout=60, idle_timeout=30, model="gpt-5.4",
                           difficulty="normal", confirm_included=True, exe=sys.executable, claimed=threading.Event())
                    options.prepare(db, home, a, c.job(db, key), "codex", c.job(db, key)["state"] == "peer-queued")
                    return a

                def paused(key, remaining, expected_state):
                    old = budget.snapshot(db)["used"]
                    a = args(key)
                    with (
                        patch.object(guard, "detect_caller_identity", return_value=ag_caller),
                        patch.object(guard, "read_codex_rate_limits", return_value=_rl(remaining)),
                        patch.object(c.subprocess, "Popen") as launch,
                    ):
                        c.worker(home, a)
                        launch.assert_not_called()
                    self.assertEqual(c.job(db, key)["state"], expected_state)
                    self.assertFalse(a.claimed.is_set())
                    self.assertEqual(budget.snapshot(db)["used"], old)

                # Prevent any inherited paid API flags from affecting this simulated test process.
                clean = {k: v for k, v in os.environ.items()
                         if not k.startswith("AGENTCREW_") and k not in (
                            "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY",
                            "GOOGLE_GENAI_USE_VERTEXAI", "ANTHROPIC_API_KEY",
                            "CODEBUDDY_API_KEY", "DEEPSEEK_API_KEY")}
                with patch.dict(os.environ, clean, clear=True):
                    paused("primary", 2, "queued")
                    with (
                        patch.object(guard, "detect_caller_identity", return_value=ag_caller),
                        patch.object(guard, "read_codex_rate_limits", return_value=_rl(5)),
                        patch.object(c, "command", lambda *args: [sys.executable, "-I", str(fake_cli)]),
                    ):
                        c.worker(home, args("primary"))
                    self.assertEqual(c.job(db, "primary")["state"], "review")
                    self.assertEqual(budget.snapshot(db)["used"], 1)
                    with budget.atomic(db):
                        c.control(db, home, NS(command="reject", id="primary", text="simulated rework"))
                    paused("primary", 1, "queued")

                    # Separate Antigravity author and Codex reviewer.
                    c.add(db, NS(id="peer", agent="antigravity", goal="Check A",
                                 after=[], contains="FIXED", json_object=False, pool=None, peer="codex"))
                    art = home / "runs" / "peer" / "1" / "result.txt"
                    art.parent.mkdir(parents=True)
                    art.write_text("FIXED", encoding="utf-8")
                    c.change(db, "peer", "review", "simulated author result", turn=1,
                             artifact=str(art.relative_to(home)), hash=c.digest(art.read_bytes()))
                    with budget.atomic(db):
                        c.control(db, home, NS(command="review", id="peer"))
                    paused("peer", 2, "peer-queued")

                    for rem in (6, 2, 1, 0):
                        with (
                            patch.object(guard, "read_codex_rate_limits", return_value=_rl(rem)),
                            patch("monitor.subprocess.run") as launch,
                        ):
                            msg = monitor._chat_reply_for_member(
                                home, {"name":"cx", "tool":"codex", "model":"gpt-5.4"},
                                "test", [], {"codex":{"path":"mock"}},
                            )
                            launch.assert_not_called()
                        self.assertTrue(msg.startswith("Codex"), msg)
            finally:
                db.close()

    def test_weekly_relay_reserve_applies_to_all_five_hour_tiers(self):
        ag_caller = guard.detect_caller_identity(
            ancestors=AG_TREE, handoff_state={"busy": True, "agent": "Antigravity"}
        )
        for pct in (8, 7, 6, 3):
            for week in (20, 18):
                with self.assertRaisesRegex(ValueError, "relay_reserve"):
                    guard.evaluate_codex_quota(_rl(pct, rem_week=week), now=1800000000,
                                               caller_info=ag_caller, relay=True, allow_reserved=True)
        self.assertEqual(guard.evaluate_codex_quota(_rl(7, rem_week=21), now=1800000000,
                                  caller_info=ag_caller, relay=True, allow_reserved=True)["tier"], "reserved")
        with self.assertRaisesRegex(ValueError, "protect 7% reserve"):
            guard.evaluate_codex_quota(_rl(8), now=1800000000,
                                        caller_info={"caller":"codex", "verified_antigravity":False},
                                        timeout_sec=500)

    def test_caller_and_handoff_unknown_fail_closed(self):
        # Kernel-reported executable path must be recognized AND handoff must be active.
        for state in (None, {}, {"busy":False,"agent":"Antigravity"},
                      {"busy":True,"agent":"Codex"}):
            with patch.object(guard, "_read_handoff_holder", return_value=state):
                self.assertFalse(guard.detect_caller_identity(ancestors=AG_TREE, check_handoff=True)["verified_antigravity"])
        name_only = [(101,"python.exe",""), (102,"Antigravity.exe","")]
        self.assertFalse(guard.detect_caller_identity(ancestors=name_only, handoff_state={"busy":True,"agent":"Antigravity"})["verified_antigravity"])
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.py"
            self.assertEqual(relay.handoff_busy("test", handoff_script=missing), "unknown-handoff")
            present = Path(tmp) / "fixture.py"
            present.write_text("# local fixture", encoding="utf-8")
            out = NS(returncode=0, stdout=b'{"busy": true, "agent":"Antigravity"}')
            with patch.object(relay.subprocess, "run", return_value=out):
                self.assertEqual(relay.handoff_busy("test", self_agent="Antigravity", handoff_script=present,
                            caller_info={"caller":"local-cli","verified_antigravity":False}), "Antigravity")
                self.assertIsNone(relay.handoff_busy("test", self_agent="Antigravity", handoff_script=present,
                            caller_info={"caller":"antigravity","verified_antigravity":True}))
            with patch.object(relay.subprocess, "run", side_effect=OSError("unavailable")):
                self.assertEqual(relay.handoff_busy("test", handoff_script=present), "unknown-handoff")

    def test_monitor_missing_and_expired_quota_is_unknown(self):
        for data in ({}, _rl(90, resets_at=100)):
            with patch.object(guard, "read_codex_rate_limits", return_value=data):
                result = monitor._probe_codex_limits("mock")
                self.assertEqual(result["kind"], "unknown")
                self.assertIsNone(result.get("five_hour"))
                self.assertTrue(result["paused"])
        with (
            patch.object(guard, "read_codex_rate_limits", side_effect=ValueError("RPC error")),
            patch.object(monitor, "_QUOTA_CACHE", {"data":{}, "ts":0}),
        ):
            result = monitor.collect_quotas(None, {"codex":{"path":"mock"}})["codex"]
            self.assertEqual(result["kind"], "unknown")
            self.assertIsNone(result.get("five_hour"))
            self.assertTrue(result["paused"])

    def test_bidirectional_handoff_snapshot_recovery_and_loop_guard(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            home = Path(tmp).resolve()
            c.init(home, "standard", 8)
            db = c.connect(home)
            self.addCleanup(db.close)

            # Task 1: codex -> antigravity when Codex is at 6% (<=7% normal pause)
            # Task 2: antigravity -> codex when Antigravity is low & Codex recovers to 82%
            c.add(
                db,
                NS(id="t-cx-to-ag", agent="codex", goal="Step 1", after=[], contains="OK1", json_object=False, pool=None, peer=None),
            )
            c.add(
                db,
                NS(id="t-ag-to-cx", agent="antigravity", goal="Step 2", after=["t-cx-to-ag"], contains="OK2", json_object=False, pool=None, peer=None),
            )

            def fake_subproc(cmd, **kw):
                joined = " ".join(map(str, cmd))
                tid = cmd[cmd.index("--only") + 1]
                live_tool = cmd[cmd.index("--live") + 1]
                run_dir = home / "runs" / tid / "1"
                run_dir.mkdir(parents=True, exist_ok=True)
                art = run_dir / "result.txt"
                body = (f"OK1 by {live_tool}" if tid == "t-cx-to-ag" else f"OK2 by {live_tool}").encode()
                art.write_bytes(body)
                wdb = c.connect(home)
                c.change(wdb, tid, "review", "done", turn=1, artifact=str(art.relative_to(home)), hash=c.digest(body))
                wdb.close()
                return NS(returncode=0, stdout=b"")

            # Phase A: Codex=6% (paused for autonomous relay), Antigravity=available -> hands off to Antigravity & saves snapshot
            with (
                patch.object(c, "discover", return_value={"codex": {"path": "cx"}, "antigravity": {"path": "ag"}}),
                patch.object(guard, "read_codex_rate_limits", return_value=_rl(6)),
                patch.object(c.options, "quota", return_value="AG 5h 60%"),
                patch.object(c.options, "models", return_value=["gemini-4-hydrogen-low"]),
                patch("relay.subprocess.run", side_effect=fake_subproc),
            ):
                relay.run(home, ["t-cx-to-ag"], once=True)

            self.assertEqual(c.job(db, "t-cx-to-ag")["state"], "accepted")
            self.assertEqual(c.job(db, "t-cx-to-ag")["agent"], "antigravity")
            ah = json.loads((home / "relay/auto-handoff.json").read_text(encoding="utf-8"))
            self.assertEqual(ah["latest"]["from_agent"], "codex")
            self.assertEqual(ah["latest"]["to_agent"], "antigravity")
            self.assertTrue((home / "relay/AUTO-HANDOFF.md").is_file())

            # Phase B: Both unavailable first (Codex=1%, Antigravity raises) -> waiting-quota, then Codex recovers to 82% -> Codex takes over t-ag-to-cx!
            codex_states = [_rl(1), _rl(82)]

            def next_codex(_exe, timeout_sec=15):
                return codex_states.pop(0) if len(codex_states) > 1 else codex_states[0]

            with (
                patch.object(c, "discover", return_value={"codex": {"path": "cx"}, "antigravity": {"path": "ag"}}),
                patch.object(guard, "read_codex_rate_limits", side_effect=next_codex),
                patch.object(c.options, "quota", side_effect=ValueError("AG low quota")),
                patch.object(c.options, "models", return_value=["gemini-4-hydrogen-low"]),
                patch("relay.time.sleep", return_value=None) as slp,
                patch("relay.subprocess.run", side_effect=fake_subproc),
            ):
                relay.run(home, ["t-ag-to-cx"], once=False, interval=60)
                self.assertEqual(slp.call_count, 1)

            self.assertEqual(c.job(db, "t-ag-to-cx")["state"], "accepted")
            self.assertEqual(c.job(db, "t-ag-to-cx")["agent"], "codex")

            # Phase C: Ping-pong loop protection (MAX_AUTO_HANDOFFS = 2)
            c.add(
                db,
                NS(id="t-loop", agent="codex", goal="Loop check", after=[], contains="OK", json_object=False, pool=None, peer=None),
            )
            c.log(db, "t-loop", "reassigned", "codex -> antigravity : quota")
            c.log(db, "t-loop", "reassigned", "antigravity -> codex : quota")
            with (
                patch.object(c, "discover", return_value={"codex": {"path": "cx"}, "antigravity": {"path": "ag"}}),
                patch.object(guard, "read_codex_rate_limits", return_value=_rl(4)),
                patch.object(c.options, "quota", return_value="AG 5h 60%"),
                patch("relay.subprocess.run") as never_run,
            ):
                relay.run(home, ["t-loop"], once=True)
                never_run.assert_not_called()
            cp = json.loads((home / "relay/checkpoint.json").read_text(encoding="utf-8"))
            self.assertEqual(cp["status"], "handoff-loop-guard")

            # Phase D: Unified Dashboard snapshot cleanly distinguishes simulation vs live & exposes governance
            c.add(
                db,
                NS(id="t-mock", agent="mock", goal="Mock run", after=[], contains="", json_object=False, pool=None, peer=None),
            )
            # Exercise a successful mock instead of treating a failed worker as proof.
            mock_args = NS(only="t-mock", live=None, exe=None, workspace=None, permission="read-only",
                           authorize=None, timeout=20, idle_timeout=0, model=None, difficulty="normal",
                           confirm_included=False, claimed=threading.Event())
            options.prepare(db, home, mock_args, c.job(db, "t-mock"), "mock")
            c.worker(home, mock_args)
            self.assertEqual(c.job(db, "t-mock")["state"], "review")
            self.assertEqual(c.read_verified(home, c.job(db, "t-mock")), '{"total":3}')
            with (
                patch.object(c, "discover", return_value={"codex": {"path": "cx", "adapter": True}}),
                patch.object(guard, "read_codex_rate_limits", return_value=_rl(6)),
            ):
                monitor._QUOTA_CACHE["ts"] = 0.0
                snap = monitor.snapshot(home, interactive=True)
            self.assertEqual(snap["governance"]["codex_state"], "预留额度")
            self.assertTrue(len(snap["governance"]["auto_handoffs"]) >= 2)
            by_id = {j["id"]: j for j in snap["jobs"]}
            self.assertEqual(by_id["t-mock"]["execution_mode"], "simulation")


if __name__ == "__main__":
    unittest.main()

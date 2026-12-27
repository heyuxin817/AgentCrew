import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent-crew/scripts"))
from monitor import room_availability, collect_quotas


class RoomAvailability(unittest.TestCase):
    def setUp(self):
        self.tools={k:{"adapter":True,"path":"fake"} for k in ("codex","antigravity","workbuddy","doubao","muse")}
        self.catalog={"codex":["gpt-test"],"antigravity":["gemini-low","claude-low"],"workbuddy":["hy4.1-flash","hy4flash-free"]}
        self.quotas={
            "codex":dict(tier="normal",billing_safe=True,five_hour=60,weekly=70),
            "antigravity":dict(model_groups={"gemini":dict(state="low",five_hour=0,weekly=50),
                                              "3p":dict(state="normal",five_hour=90,weekly=70)}),
            "workbuddy":dict(kind="points"),
            "doubao":dict(kind="web_ready"),
            "muse":dict(kind="web_login"),
        }

    def avail(self, tool, model, **kw):
        return room_availability(dict(tool=tool, model=model),self.quotas,self.tools,self.catalog,**kw)

    def test_group_independently_automatic_recovery(self):
        g=self.avail("antigravity","gemini-low")
        self.assertTrue(g["blocked"])
        self.assertEqual(g["state"],"quota")
        self.assertFalse(self.avail("antigravity","claude-low")["blocked"])
        self.quotas["antigravity"]["model_groups"]["gemini"].update(state="unknown")
        self.assertEqual(self.avail("antigravity","gemini-low")["state"],"unknown")
        self.quotas["antigravity"]["model_groups"]["gemini"].update(state="normal",five_hour=100)
        self.assertFalse(self.avail("antigravity","gemini-low")["blocked"])

    def test_paid_and_reserved_distinguished(self):
        for tier,key in (("hard_stop","quota"),("weekly_stop","quota"),("billing_paused","billing"),("reserved","reserve"),("unknown","unknown")):
            self.quotas["codex"]["tier"]=tier
            state=self.avail("codex","gpt-test",included=True)
            self.assertTrue(state["blocked"])
            self.assertEqual(state["state"],key)
        self.quotas["codex"]["tier"]="normal"
        self.quotas["codex"]["billing_safe"]=False
        self.assertTrue(self.avail("codex","gpt-test",included=True)["blocked"])
        self.quotas["codex"]["billing_safe"]=True
        self.assertFalse(self.avail("codex","gpt-test",included=True)["blocked"])
        self.assertEqual(self.avail("codex","gpt-test",gate_blocked=True)["state"],"local")

    def test_unknown_and_web_are_not_zero(self):
        points=self.avail("workbuddy","hy4.1-flash",direct=True,included=True)
        self.assertEqual(points["state"],"points")
        self.assertFalse(points["blocked"])
        self.assertIn("未知",points["reason"])
        self.assertEqual(self.avail("workbuddy","hy4.1-flash",included=True)["state"],"billing")
        self.assertEqual(self.avail("workbuddy","removed",direct=True)["state"],"offline")
        self.assertEqual(self.avail("doubao","doubao-web",gate_blocked=True)["state"],"web")
        self.assertEqual(self.avail("muse","muse-web")["state"],"login")
        self.assertEqual(self.avail("dot","personal-dot")["state"],"on_demand")

    def test_reset_deadline_alone_does_not_create_balance(self):
        # Only a fresh provider probe can change status; test without contacting providers.
        with patch("monitor._QUOTA_CACHE",{"ts":10.0,"data":{"codex":{"tier":"hard_stop","five_hour_reset":1000}}}),patch("monitor.time.monotonic",return_value=15.0),patch("monitor.time.time",return_value=1002),patch("monitor._probe_codex_limits",return_value={"kind":"unknown","tier":"unknown","paused":True}) as probe:
            q=collect_quotas(Path("."),{"codex":{"path":"fake"}})
            probe.assert_called_once_with("fake", home=Path("."))
            self.assertEqual(q["codex"]["tier"],"unknown")

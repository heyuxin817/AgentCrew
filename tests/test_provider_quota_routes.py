import datetime
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent-crew/scripts"))
import agentcrew as c
import monitor
import options


def groups(g5=.05, gw=.7, c5=.8, cw=.8, reset=None):
    items = []
    for k, v in (("gemini-5h",g5), ("gemini-weekly",gw), ("3p-5h",c5), ("3p-weekly",cw)):
        if v is not None:
            b = dict(id=k, remaining_fraction=v)
            if reset is not None:
                b["reset_time"] = reset
            items.append(b)
    return [{"buckets":items}]


class TestProviderQuotaRoutes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        c.init(self.home, "standard", 0)
        self.db = c.connect(self.home)
        self.addCleanup(self.db.close)

    def test_groups_independent_and_actual_thresholds(self):
        # Default policy: no artificial early cutoff (0% / 0%); only exhausted (0%) stops.
        with patch.object(options, "read_agy_usage", return_value=groups(0.0, .7, .8, .8)):
            q = monitor._probe_agy_limits("fake", home=self.home)
            self.assertEqual(q["state_label"], "部分型号可用")
            self.assertFalse(q["paused"])
            self.assertEqual(q["model_groups"]["gemini"]["state"], "low")
            self.assertEqual(q["model_groups"]["3p"]["state"], "normal")
            with self.assertRaises(options.IncludedQuotaError) as x:
                options.quota("fake", "gemini-test", home=self.home)
            self.assertEqual(x.exception.code, "low")
            self.assertIn("3p", options.quota("fake", "claude-test", home=self.home))
        # Non-zero remaining (e.g. 23% weekly, 73% 5h) is normal by default.
        with patch.object(options, "read_agy_usage", return_value=groups(.73, .23, .8, 0.0)):
            q = monitor._probe_agy_limits("fake", home=self.home)
            self.assertEqual(q["model_groups"]["gemini"]["state"], "normal")
            self.assertEqual(q["model_groups"]["3p"]["state"], "low")
            self.assertFalse(q["paused"])
            self.assertIn("gemini", options.quota("fake", "gemini-test", home=self.home))
            with self.assertRaises(options.IncludedQuotaError):
                options.quota("fake", "claude-test", home=self.home)
        # User-configured custom protection line persists and applies immediately.
        options.save_agy_guard_policy(self.home, min_5h=10, min_weekly=25)
        with patch.object(options, "read_agy_usage", return_value=groups(.73, .23, .8, .8)):
            q = monitor._probe_agy_limits("fake", home=self.home)
            self.assertEqual(q["guard_policy"], {"min_5h": 10, "min_weekly": 25})
            self.assertEqual(q["model_groups"]["gemini"]["state"], "low")
            self.assertEqual(q["model_groups"]["3p"]["state"], "normal")
            with self.assertRaises(options.IncludedQuotaError) as x:
                options.quota("fake", "gemini-test", home=self.home)
            self.assertEqual(x.exception.code, "low")

    def test_missing_stale_malformed_and_boundary(self):
        for g in (groups(None,.6,.8,.8), groups("0.8",.8,.8,.8),
                  groups(True,.8,.8,.8), groups(.8,.8,.8,.8,reset="2000-01-01T00:00:00Z"),
                  groups(.8,.8,.8,.8,reset="not-a-date")):
            with patch.object(options, "read_agy_usage", return_value=g):
                with self.assertRaises(options.IncludedQuotaError) as x:
                    options.quota("fake", "gemini-test", home=self.home)
                self.assertEqual(x.exception.code, "unknown")
        # Custom threshold boundary checks
        for window, week, normal in ((.10,.8,False),(.1001,.25,True),(.5,.2499,False)):
            self.assertEqual(options.agy_quota_groups(groups(window,week), min_5h=10, min_weekly=25)["gemini"]["state"]=="normal",normal)
        # Default 0% boundary checks
        for window, week, normal in ((0.0,.8,False),(.01,.01,True),(.5,0.0,False)):
            self.assertEqual(options.agy_quota_groups(groups(window,week))["gemini"]["state"]=="normal",normal)
        # Relay and direct launches share the same per-group policy.
        for window, week in ((.15,.25),(.01,.001),(.8782,.1661)):
            with patch.object(options, "read_agy_usage", return_value=groups(window,week,.01,.01)):
                for model in ("gemini-test","claude-test"):
                    options.quota("fake",model,relay=True,home=self.home)
        for window, week in ((0,.5),(.5,0),(None,.8)):
            with patch.object(options,"read_agy_usage",return_value=groups(window,week,.8,.8)):
                with self.assertRaises(options.IncludedQuotaError):
                    options.quota("fake","gemini-test",relay=True,home=self.home)
        options.save_agy_guard_policy(self.home, min_5h=10, min_weekly=25)
        with patch.object(options,"read_agy_usage",return_value=groups(.15,.2,.8,.8)):
            with self.assertRaises(options.IncludedQuotaError):
                options.quota("fake","gemini-test",relay=True,home=self.home)

    def test_chat_exact_selected_group_and_no_paid_fallback(self):
        c.budget.configure(self.db,total=1)
        with (patch.object(options,"models",return_value=["gemini-test","claude-test"]),
              patch.object(options,"read_agy_usage",return_value=groups(0.0,.7,.8,.8)),
              patch.object(monitor.subprocess,"run",return_value=NS(stdout=b'{"response":"OK"}')) as launch):
            d={"antigravity":{"path":"fake"}}
            g=monitor._chat_reply_for_member(self.home,dict(name="g",tool="antigravity",model="gemini-test"),"hi",[],d)
            self.assertIn("仅跳过该型号",g)
            self.assertIn("免费额度触发保护线",g)
            launch.assert_not_called()
            x=monitor._chat_reply_for_member(self.home,dict(name="a",tool="antigravity",model="claude-test"),"hi",[],d)
            self.assertEqual(x,"OK")
            cmd=launch.call_args.args[0]
            self.assertIn('{"useG1Credits":false}',cmd)
            self.assertIn("claude-test",cmd)
            self.assertEqual(c.budget.snapshot(self.db)["used"],1)
        with (patch.object(options,"models",return_value=["gemini-test"]),
              patch.object(options,"read_agy_usage",side_effect=OSError("missing")),
              patch.object(monitor.subprocess,"run") as launch):
            msg=monitor._chat_reply_for_member(self.home,dict(name="g",tool="antigravity",model="gemini-test"),"hi",[],{"antigravity":{"path":"fake"}})
            self.assertIn("套餐额度无法核实",msg)
            self.assertNotIn("免费额度触发保护线",msg)
            launch.assert_not_called()

    def test_web_text_direct_with_zero_budget(self):
        for i,tool in enumerate(("doubao","muse"),1):
            with (patch.object(c.cdp,"check_bound",return_value=True),
                  patch.object(c.cdp,"run_prompt",return_value="OK") as send,
                  patch.object(c.guard,"codex_quota",side_effect=AssertionError("not codex")),
                  patch.object(options,"quota",side_effect=AssertionError("not ag"))):
                m=dict(name=tool,tool=tool,model=tool+"-web")
                c.budget.configure(self.db,total=0,daily=0,per_task=0)
                self.assertEqual(monitor._chat_reply_for_member(self.home,m,"hi",[],{}),"OK")
                send.assert_called_once()
                self.assertEqual("hi",send.call_args.args[1])
                self.assertEqual(c.budget.snapshot(self.db)["used"],0)
                self.assertEqual(self.db.execute("SELECT count(*) FROM room_calls").fetchone()[0],i)

    def test_dashboard_local_gate_separate_from_provider(self):
        profile=self.home/"web-profile"
        profile.mkdir()
        (profile/".agentcrew_bound").touch()
        tools={t:{"adapter":True} for t in ("doubao","muse")}
        with (patch.object(c.cdp,"default_profile_dir",return_value=profile),
              patch.object(monitor,"_QUOTA_CACHE",{"data":{},"ts":0}),
              patch.object(monitor,"_cached_handoff_state",return_value={})):
            q=monitor.collect_quotas(self.home,tools)
            for tool in tools:
                self.assertEqual(q[tool]["kind"],"web_ready")
                self.assertEqual(q[tool]["provider_quota"],"unknown")
                self.assertIsNone(q[tool]["five_hour"])
                self.assertFalse(q[tool]["paid_features_authorized"])
                self.assertNotIn("paused",q[tool])
            q.update(codex={"paused":True,"tier":"billing_paused"},
                     antigravity={"paused":True,"tier":"hard_stop"})
            gov=monitor._build_governance(self.home,[],q,[],[],[],c.budget.snapshot(self.db))
            self.assertEqual(gov["system_state"],"本地启动总闸关闭")
            self.assertEqual(gov["relay_state"],"等待恢复")
            self.assertTrue(gov["launch_gate"]["blocked"])
            c.budget.configure(self.db,total=2)
            gov=monitor._build_governance(self.home,[],q,[],[],[],c.budget.snapshot(self.db))
            self.assertEqual(gov["system_state"],"本地启动余量可用")
            self.assertFalse(gov["launch_gate"]["blocked"])


if __name__=="__main__":
    unittest.main()

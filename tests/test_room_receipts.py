import sys, unittest, tempfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"agent-crew/scripts"))
import agentcrew as c
import monitor


class Room(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home=Path(temp.name).resolve()
        c.init(self.home,"standard",0)
        self.db=c.connect(self.home)
        self.addCleanup(self.db.close)
        self.members=[dict(name=x,tool=x,model="test") for x in ["codex","doubao","muse"]]

    def send(self,text):
        with patch.object(c.members,"list_all",return_value=self.members),patch.object(c,"discover",side_effect=AssertionError):
            monitor.apply_action(self.home,dict(action="chat_post",channel="room",text=text,ask_ai=True))
        return c.chat.read(self.db,channel="room")

    def test_roll(self):
        import threading
        original=threading.Thread
        workers=[]
        def track(*args,**kw):
            t=original(*args,**kw)
            if kw.get("daemon"): workers.append(t)
            return t
        def fake_send(*args,**kwargs):
            # Simulate actual successful dispatch after a real pre-send callback,
            # not the earlier blocked preflight.
            if kwargs.get("before_send"):kwargs["before_send"]()
            return "test response"
        with patch.object(c.members,"list_all",return_value=self.members), patch.object(
            c,"discover",return_value={}), patch.object(c,"load_bridges"), patch.object(
            monitor.threading,"Thread",side_effect=track), patch.object(
            c.cdp,"check_bound",return_value=True), patch.object(
            c.cdp,"run_prompt",side_effect=fake_send) as send:
            for text in ["@所有人 报道","@所有人 在线的回复","@all 报到！"]:
                msg=monitor.apply_action(self.home,dict(action="chat_post",channel="room",text=text,ask_ai=True))
                workers[-1].join(8)
                replies={x["sender"]:x["body"] for x in c.chat.read(self.db,channel="room") if x["reply_to"]==msg["seq"]}
                self.assertEqual(replies["doubao"],"test response")
                self.assertEqual(replies["muse"],"test response")
                self.assertNotIn("codex",replies)
                self.assertIn("system",replies)
            self.assertEqual(send.call_count,6)
            self.assertEqual(c.budget.snapshot(self.db)["used"],0)
            self.assertEqual(self.db.execute("SELECT count(*) FROM room_calls").fetchone()[0],6)

    def test_no_overage(self):
        (self.home/"room-policy.json").write_text('{"billing":"included-only"}')
        with patch.object(monitor.subprocess,"run") as launch:
            result=monitor._chat_reply_for_member(self.home,dict(name="w",tool="workbuddy",model="hy4.1-flash"),"hi",[],{"workbuddy":{"path":"fake"}},True)
            self.assertIn("加量包",result)
            launch.assert_not_called()

    def test_explicit_paid_model_blocked_even_direct(self):
        (self.home/"room-policy.json").write_text('{"billing":"included-only","workbuddy_direct":true}')
        m=dict(name="w",tool="workbuddy",model="example-paid")
        with patch.object(monitor.subprocess,"run") as launch:
            result=monitor._chat_reply_for_member(self.home,m,"hi",[],{"workbuddy":{"path":"fake"}},True)
            self.assertIsInstance(result,monitor._Notice)
            launch.assert_not_called()
        self.assertTrue(monitor.room_availability(m,{},{"workbuddy":{"path":"fake"}},{"workbuddy":["example-paid"]},direct=True,included=True)["blocked"])

    def test_budget(self):
        self.members=self.members[:1]
        rows=self.send("@所有人 帮我审查")
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[-1]["sender"],"system")
        self.assertIn("本地总次数",rows[-1]["body"])
        self.assertEqual(c.budget.snapshot(self.db)["used"],0)

    def test_included_windows(self):
        from test_v6_quota_handoff import _rl
        (self.home/"room-policy.json").write_text('{"billing":"included-only","codex_check_windows":true}')
        with patch.object(c.guard,"read_codex_rate_limits") as read:
            read.return_value=_rl(75,has_credits=True,balance="1")
            monitor.chat_codex_quota(self.home,"test")
            with self.assertRaises(ValueError):
                c.guard.codex_quota("test",relay=True)
            for pct in (7,2,0):
                read.return_value=_rl(pct,has_credits=True,balance="1")
                with self.assertRaises(ValueError):
                    monitor.chat_codex_quota(self.home,"test")

    def test_private(self):
        with patch.object(c.guard,"codex_quota",side_effect=ValueError("paid balance present balance=123")):
            r=monitor._chat_reply_for_member(self.home,self.members[0],"hi",[],{"codex":{"path":"mock"}})
            self.assertIsInstance(r,monitor._Notice)
            self.assertNotIn("123",r)

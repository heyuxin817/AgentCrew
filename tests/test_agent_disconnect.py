import json
import sys
import tempfile
import unittest
import subprocess
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"agent-crew/scripts"))
import monitor as m


class Connection(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        m.crew.init(self.home, "eco", 0)
        self.db = m.crew.connect(self.home)
        self.addCleanup(self.db.close)
        self.member = dict(name="alex", tool="workbuddy", model="hy4.1-flash")
        m.apply_action(self.home, dict(action="member_add", **self.member))

    def toggle(self, enabled):
        m.apply_action(self.home, dict(action="agent_connection", tool="codebuddy", enabled=enabled))

    def test_disconnect_all_then_restore(self):
        self.toggle(False)
        self.assertTrue(m.crew.disconnected(self.home/"projects"/"sample","workbuddy"))
        with patch.object(m, "_chat_reply_for_member") as run:
            for text in ("@alex hello", "@所有人 hello", "＠CodeBuddy hello"):
                result = m.apply_action(self.home, dict(action="chat_post", channel="room", text=text, ask_ai=True))
                self.assertEqual(result["resolved_targets"], ["alex"])
            run.assert_not_called()
        with self.assertRaises(ValueError):
            m.reserve_chat(self.home,self.member)
        self.toggle(True)
        self.assertFalse(m.crew.disconnected(self.home,"workbuddy"))
        self.assertTrue(m.crew.members.exists(self.db,"alex"))
        self.assertEqual(self.db.execute("select count(*) from chat_messages where body like '%hello'").fetchone()[0],3)

    def test_chat_is_separate(self):
        with self.assertRaises(ValueError):
            m.apply_action(self.home,dict(action="separate_room",enabled=True))
        self.assertFalse(m.independent_chat(self.home,self.member))
        m.apply_action(self.home,dict(action="separate_room",enabled=True,ack=True))
        self.assertFalse(m.independent_chat(self.home,dict(tool="api-chat")))
        self.assertTrue(m.independent_chat(self.home,dict(tool="codex")))
        tools={"codebuddy":{"path":"fake"}}
        with patch.object(m.crew.options,"models",return_value=["hy4.1-flash"]), patch.object(m,"_room_run",return_value=subprocess.CompletedProcess([],0,b'{"result":"ok"}')) as run:
            m._chat_reply_for_member(self.home,self.member,"hello",[],tools)
            run.assert_not_called()
            self.assertEqual(m._chat_reply_for_member(self.home,self.member,"hello",[],tools,allow_points=True),"ok")
            run.assert_called_once()
        self.assertEqual(m.crew.budget.snapshot(self.db)["used"],0)
        self.assertTrue(m.crew.budget.blocked(self.db,"project"))
        m.apply_action(self.home,dict(action="separate_room",enabled=False))
        self.assertFalse(m.independent_chat(self.home,self.member))

    def test_room_dispatch_and_restore(self):
        import time
        m.apply_action(self.home,dict(action="member_add",tool="codex",name="cx",model="gpt-test"))
        m.apply_action(self.home,dict(action="separate_room",enabled=True,ack=True))
        self.toggle(False)
        self.toggle(True)
        text="＠WorkBuddy @Codex 一起说你好"
        tools={"workbuddy":{"path":"fake-wb"},"codex":{"path":"fake-cx"}}
        reply=subprocess.CompletedProcess([],0,b'notice\n{"type":"result","result":"wb-ok"}\n',b'')
        with patch.object(m.crew,"discover",return_value=tools), patch.object(m.crew.options,"models",return_value=["hy4.1-flash"]), patch.object(m.crew.guard,"codex_quota"), patch.object(m.room_codex,"run",return_value="cx-ok") as cx, patch.object(m,"_room_run",return_value=reply) as wb:
            msg=m.apply_action(self.home,dict(action="chat_post",channel="room",text=text,ask_ai=True,allow_points=True,ack_wb_overage=True))
            for _ in range(160):
                answers=dict(self.db.execute("select sender,body from chat_messages where reply_to=?",(msg["seq"],)))
                if len(answers)>=2 and not set(m.live_room()["thinking"]).intersection(("cx","alex")):break
                time.sleep(.05)
            self.assertEqual(answers,{"cx":"cx-ok","alex":"wb-ok"})
            self.assertEqual(cx.call_args.args[1].text,text)
            self.assertEqual(json.loads(wb.call_args.kwargs["input"])["message"]["content"][-1]["text"],text)
            self.assertEqual(m.crew.budget.snapshot(self.db)["used"],0)

    def test_guard(self):
        m.apply_action(self.home,dict(action="separate_room",enabled=True,ack=True))
        with patch.object(m,"chat_codex_quota",side_effect=ValueError("paid balance")), patch.object(m,"_room_run") as run:
            result=m._chat_reply_for_member(self.home,dict(tool="codex",name="cx",model="gpt"),"hi",[],{"codex":{"path":"fake"}})
            self.assertIn("保护",result)
            run.assert_not_called()

    def test_invalid_actions(self):
        for tool,enabled in (("../bad",True),("codex","false")):
            with self.assertRaises(ValueError):
                m.apply_action(self.home,dict(action="agent_connection",tool=tool,enabled=enabled))

    def test_models(self):
        for text in ("--model <model> supported: (hy4.1-flash, deepseek-v4.1-flash)", "--model [model] choices: [hy4.1-flash, deepseek-v4.1-flash]"):
            with patch.object(subprocess,"run",return_value=subprocess.CompletedProcess([],0,text.encode())):
                self.assertEqual(m.crew.options.models("workbuddy","fake"),["deepseek-v4.1-flash","hy4.1-flash"])

import unittest,sys,tempfile,subprocess,json
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"agent-crew/scripts"))
import monitor as m


class Live(unittest.TestCase):
    def test_latest_request_wins(self):
        m.room_status("zz",8,"queued")
        m.room_status("zz",9,"pending")
        m.room_status("zz",8,"timeout",False)
        self.assertIn("zz",m.live_room()["thinking"])
        m.room_status("zz",9,"done",False)
        self.assertNotIn("zz",m.live_room()["thinking"])
        self.assertEqual(m.live_room()["status"]["zz"]["stage"],"done")

    def test_wb_direct(self):
        with tempfile.TemporaryDirectory() as td:
            home=Path(td).resolve()
            m.crew.init(home,"standard",0)
            (home/"room-policy.json").write_text(json.dumps(dict(billing="included-only",workbuddy_direct=True)))
            member=dict(name="wb",tool="workbuddy",model="deepseek-v4.1-flash")
            with patch.object(m.crew.options,"models",return_value=[member["model"]]),patch.object(m.subprocess,"run",return_value=subprocess.CompletedProcess([],0,b'{"result":"ok"}')) as run:
                self.assertEqual(m._chat_reply_for_member(home,member,"hi",[],{"workbuddy":{"path":"fake"}}),"ok")
                run.assert_called_once()
                self.assertIn(member["model"],run.call_args.args[0])

    def test_remove_and_restore(self):
        with tempfile.TemporaryDirectory() as td:
            home=Path(td).resolve()
            m.crew.init(home,"standard",0)
            db=m.crew.connect(home)
            try:
                for name in ("alpha","beta"):
                    m.apply_action(home,dict(action="member_add",tool="workbuddy",name=name,model="hy4.1-flash"))
                original=m.crew.chat.post(db,"@alpha hello",channel="room")
                m.apply_action(home,dict(action="member_remove",name="alpha"))
                self.assertTrue(m.crew.members.exists(db,"alpha"))
                self.assertEqual(m.crew.chat.post(db,"@all hi",channel="room")["resolved_targets"],["beta"])
                self.assertEqual(m.crew.chat.post(db,"@alpha hi",channel="room")["resolved_targets"],[])
                m.apply_action(home,dict(action="member_restore",name="alpha"))
                self.assertEqual(m.crew.chat.post(db,"@alpha hi",channel="room")["resolved_targets"],["alpha"])
                self.assertEqual(db.execute("select body from chat_messages where seq=?",(original["seq"],)).fetchone()[0],"@alpha hello")
            finally:
                db.close()

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"agent-crew/scripts"))
import doubao_work as d
import monitor

class DoubaoWork(unittest.TestCase):
    def test_real_cli_content_and_switching(self):
        for value in ("原文", [{"type":"text","text":"原文"}]):
            self.assertEqual(d.parse_response(json.dumps({"result":{"content":value}}).encode()),("原文",""))
        for field in ("tool_calls","error","is_error"):
            with self.assertRaises(ValueError):
                d.parse_response(json.dumps({"result":{"content":"ok",field:True}}).encode())
        with patch.object(d,"_native",return_value=Mock(returncode=7,stdout="正在切换账号".encode(),stderr=b"")):
            self.assertEqual(d._auth("cli"),"authorizing")

    def test_latest_local_receipt(self):
        with TemporaryDirectory() as tmp:
            home=Path(tmp)
            rec=dict(tool="muse",model="muse-web",sent=True,result="matched",started="2026-12-27")
            doc=dict(type="actual_authorized_non_codex_probe",receipts=[rec,dict(rec,started="2026-12-24",result="error")])
            (home/"channel-checks.json").write_text(json.dumps(doc))
            self.assertEqual(monitor.provider_validation(home)["muse:muse-web"]["result"],"matched")
            self.assertFalse(d.user_authorized_existing_points(home))

    def test_cli_login_only_on_explicit_request(self):
        with patch.object(d,"detect",return_value="cli"),patch.object(d,"selected",return_value=True),patch.object(d,"_login_process",None),patch.object(d,"_auth",return_value="login"),patch.object(d.subprocess,"Popen") as launch:
            launch.return_value.poll.return_value=None
            d.open_login_window(Path("."))
            d.open_login_window(Path("."))
            launch.assert_called_once()
            self.assertEqual(launch.call_args.args[0][-1],"--login")

    def test_route_is_opt_in_and_original_config_preserved(self):
        with TemporaryDirectory() as tmp:
            home=Path(tmp)
            self.assertFalse(d.selected(home))
            (home/"room-policy.json").write_text(json.dumps({"billing":"included-only","doubao_route":"work-cli"}))
            self.assertTrue(d.selected(home))
            self.assertTrue(monitor.included_chat(home))

    def test_pilot_fails_closed_if_policy_missing(self):
        with TemporaryDirectory() as tmp:
            r=Path(tmp)
            home=r/"local-checks"/"pilot"
            home.mkdir(parents=True)
            with patch.object(d,"__file__",str(r/"agent-crew"/"scripts"/"doubao_work.py")):
                self.assertTrue(d.selected(home))
                (home/"room-policy.json").write_text("{invalid")
                self.assertTrue(d.selected(home))

    def test_project_worker_blocked_before_claim_or_charge(self):
        with patch.object(d,"selected",return_value=True),patch.object(monitor.crew,"connect") as connect,patch.object(monitor.crew,"say"):
            a=monitor.NS(live="doubao")
            monitor.crew.worker("home",a)
            self.assertTrue(a.paused)
            connect.assert_not_called()

    def test_missing_cli_never_ready(self):
        with patch.object(d,"detect",return_value=None):
            q=d.probe(fresh=True)
            self.assertEqual(q["auth_state"],"offline")
            self.assertFalse(q["billing_safe"])
            self.assertTrue(q["paused"])

    def test_verified_login_alone_does_not_authorize(self):
        with patch.object(d,"detect",return_value="fake.exe"),patch.object(d,"_auth",return_value="verified"),patch.object(d,"_model_entitlement",return_value=True),patch.object(d.subprocess,"run") as launch:
            self.assertFalse(d.probe(fresh=True)["billing_safe"])
            with self.assertRaisesRegex(RuntimeError,"点数"):
                d.run("原话","temp")
            launch.assert_not_called()

    def test_work_route_never_calls_cdp_when_blocked(self):
        member={"name":"doubao","tool":"doubao","model":"doubao-web"}
        q={"kind":"doubao_cli","auth_state":"login","status_text":"CLI未登录","billing_safe":False}
        self.assertTrue(monitor.room_availability(member,{"doubao":q},{},{})["blocked"])
        with TemporaryDirectory() as tmp:
            home=Path(tmp)
            (home/"room-policy.json").write_text(json.dumps({"billing":"included-only","doubao_route":"work-cli"}))
            with patch.object(d,"run",side_effect=RuntimeError("未登录")),patch.object(monitor.crew.cdp,"run_prompt") as web,patch.object(monitor,"reserve_chat") as reserve:
                reply=monitor._chat_reply_for_member(home,member,"你好",[],{})
                self.assertIsInstance(reply,monitor._Notice)
                web.assert_not_called()
                reserve.assert_not_called()

    def test_once_exact_stdin_and_permission_mode(self):
        msg='原话  "\n@某人 & | < >'
        p=Mock(returncode=0,stdout=json.dumps({"type":"result","result":"答复","session_id":"1234-doubao-5678"},ensure_ascii=False).encode("utf8"))
        with patch.object(d,"probe",return_value={"path":"official.exe","dispatch_authorized":True}),patch.object(d.subprocess,"run",return_value=p) as launch:
            receipt=Mock()
            reply,sess=d.run(msg,"folder",before_launch=receipt)
            self.assertEqual((reply,sess),("答复","1234-doubao-5678"))
            receipt.assert_called_once()
            launch.assert_called_once()
            args,kw=launch.call_args
            self.assertEqual(kw["input"],msg.encode("utf8"))
            self.assertNotIn(msg,args[0])
            self.assertEqual(args[0][args[0].index("--permission-mode")+1],"ask_always")
            self.assertEqual(args[0][args[0].index("-p")+1],"-")

    def test_owner_points_authorized_but_requires_real_entitlement(self):
        with TemporaryDirectory() as tmp:
            home=Path(tmp)
            (home/"room-policy.json").write_text(json.dumps({"billing":"included-only","doubao_existing_points_policy":"owner-confirmed-no-paid-points"}))
            self.assertFalse(d.user_authorized_existing_points(home))
            home=Path(tmp)/"local-checks"/"pilot"
            home.mkdir(parents=True)
            (home/"room-policy.json").write_text(json.dumps({"billing":"included-only","doubao_existing_points_policy":"owner-confirmed-no-paid-points"}))
            self.addCleanup(patch.stopall)
            patch.object(d,"__file__",str(Path(tmp)/"agent-crew"/"scripts"/"doubao_work.py")).start()
            with patch.object(d,"detect",return_value="fake.exe"),patch.object(d,"_auth",return_value="login"):
                self.assertFalse(d.probe(home,fresh=True)["dispatch_authorized"])
            with patch.object(d,"detect",return_value="fake.exe"),patch.object(d,"_auth",return_value="verified"),patch.object(d,"_model_entitlement",return_value=False):
                self.assertFalse(d.probe(home,fresh=True)["dispatch_authorized"])
            with patch.object(d,"detect",return_value="fake.exe"),patch.object(d,"_auth",return_value="verified"),patch.object(d,"_model_entitlement",return_value=True):
                q=d.probe(home,fresh=True)
                self.assertTrue(q["dispatch_authorized"])
                self.assertFalse(q["billing_safe"])
                self.assertEqual(q["provider_quota"],"unknown")

    def test_no_unknown_or_cross_session_output(self):
        with self.assertRaises(ValueError):d.parse_response(b'{"unknown":true}')
        with self.assertRaises(ValueError):d.parse_response(b'{"result":"ok","session_id":"other-session-123"}',"old-session-123")
        with self.assertRaises(ValueError):d.command("official.exe","folder","bad & session")

if __name__=="__main__":unittest.main()

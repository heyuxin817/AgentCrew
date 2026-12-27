"""Entertainment refactor: fake transports + isolated temp ledgers only; no real model."""
import concurrent.futures
import json
import subprocess
import sys
import tempfile
import threading
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"agent-crew/scripts"))
import monitor as m
import room_context as rc
import room_codex as rpc

class RoomContext(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home=Path(self.tmp.name)
        m.crew.init(self.home,"standard",0)
        self.db=m.crew.connect(self.home)
        self.addCleanup(self.db.close)
        self.members=[]
        for name in ("a","b","c"):
            row=m.apply_action(self.home,dict(action="member_add",tool="workbuddy",model="real-model-id",name=name,role="NOT_A_PROMPT"))
            self.members.append(next(x for x in row["members"] if x["name"]==name))
        (self.home/"room-policy.json").write_text('{"billing":"included-only","workbuddy_direct":true}')
    def post(self,body,who="supervisor",channel="room",**kw):
        return m.crew.chat.post(self.db,body,sender=who,channel=channel,**kw)
    def turn(self,s,idx=0):
        return rc.begin(self.db,self.members[idx],s,m._old_notice)
    def test_shared_rows_at_cutoff_and_raw_bytes(self):
        old=self.post("  公开问题\r\n  ");self.post("PRIVATE","supervisor","project")
        peer=self.post("👋  \n对方原话\n","b",reply_to=old["seq"]);self.post("internal","system")
        raw='  @a \r\n“你好” \\t\t🌟  '
        now=self.post(raw);self.post("FUTURE");t=self.turn(now["seq"])
        self.assertEqual(t.text.encode(),raw.encode())
        self.assertEqual(list(t.history),[dict(seq=old["seq"],sender="supervisor",body=old["body"],reply_to=None),
            dict(seq=peer["seq"],sender="b",body=peer["body"],reply_to=old["seq"])])
        ev=json.loads(t.wire());parts=ev["message"]["content"]
        self.assertEqual([p["type"] for p in parts],["document","text"])
        self.assertEqual(json.loads(parts[0]["source"]["content"])["messages"],list(t.history))
        self.assertEqual(parts[1],{"type":"text","text":raw})
        self.assertEqual(len(t.wire().splitlines()),1)
        self.assertNotIn("NOT_A_PROMPT",t.wire().decode())
    def test_stable_separate_ids_reopen_and_dedup(self):
        s=self.post("@all x")["seq"];a=self.turn(s);b=self.turn(s,1)
        self.assertNotEqual(a.identity,b.identity);self.assertIsNone(self.turn(s))
        later=self.post("y")["seq"]
        with m.crew.connect(self.home) as db:
            self.assertEqual(rc.begin(db,self.members[0],later).identity,a.identity)
        db.close()
    def test_many_rows_not_just_one_peer_or_latest_50(self):
        for i in range(83): self.post(str(i),"b")
        q=self.post("hello"); t=self.turn(q["seq"])
        self.assertEqual(len(t.history),83)
        self.assertEqual([h["body"] for h in t.history],list(map(str,range(83))))
    def test_shared_history_limit_is_explicit_not_partial(self):
        self.post("xx");q=self.post("hi")
        with patch.object(rc,"MAX_HISTORY_BYTES",1),self.assertRaisesRegex(ValueError,"未截断"):
            self.turn(q["seq"])
        self.assertIsNotNone(self.turn(q["seq"]))
    def test_membership_race_restore_and_cross_channel(self):
        q=self.post("hello");t=self.turn(q["seq"])
        self.assertTrue(rc.valid(self.db,t))
        m.crew.chat.membership(self.db,"a");m.crew.chat.membership(self.db,"a",True)
        self.assertFalse(rc.valid(self.db,t))
        p=self.post("only project",channel="project")
        with self.assertRaises(ValueError):self.post("bad",reply_to=p["seq"])
        with self.assertRaises(ValueError):self.post("bad",channel="project",reply_to=q["seq"])
        with self.assertRaises(ValueError):self.post("bad",task_id="job")
        with self.assertRaises(ValueError):m.crew.chat.dispatch_mentions(self.db,q["seq"])
        self.assertIsNotNone(self.turn(self.post("next")["seq"]))
    def test_duplicate_submission_and_spoofed_sender(self):
        req=dict(action="chat_post",channel="room",text="  @a x\n",ask_ai=True,client_message_id=str(uuid.uuid4()))
        with patch.object(m,"_spawn_chat_replies") as run:
            values=[m.apply_action(self.home,req) for _ in range(2)]
            run.assert_called_once();self.assertEqual(values[1],dict(seq=values[0]["seq"],duplicate=True))
            with self.assertRaises(ValueError):m.apply_action(self.home,dict(req,text="different"))
            with self.assertRaises(ValueError):m.apply_action(self.home,dict(req,sender="a"))
    def test_workbuddy_native_envelope_and_isolated_folder(self):
        src=self.post(" raw\n");t=self.turn(src["seq"]); member=self.members[0]
        expected='  reply\r\n  '
        result=b'{"type":"system"}\n'+json.dumps(dict(type="result",subtype="success",result=expected)).encode()+b'\n'
        with patch.object(m.crew.options,"models",return_value=[member['model']]),patch.object(m.subprocess,"run",return_value=subprocess.CompletedProcess([],0,result)) as launch:
            self.assertEqual(m._chat_reply_for_member(self.home,member,t.text,t,{"workbuddy":{"path":"fake"}}),expected)
            args=launch.call_args;self.assertNotIn("--system-prompt",args.args[0]);self.assertIn("--no-session-persistence",args.args[0])
            self.assertEqual(args.kwargs["input"],t.wire());self.assertFalse(Path(args.kwargs["cwd"]).is_relative_to(self.home))
            self.assertFalse(Path(args.kwargs["cwd"]).is_relative_to(ROOT))
    def test_fresh_temp_cwd_is_not_child_of_project_or_home(self):
        exe=[sys.executable,"-I","-X","utf8","-c","from pathlib import Path;print(Path.cwd())"]
        out=m._room_run(self.home,exe,capture_output=True,check=True)
        wd=Path(out.stdout.decode().strip());self.assertFalse(wd.is_relative_to(ROOT));self.assertFalse(wd.is_relative_to(self.home))
        self.assertFalse(wd.exists())
    def test_codex_wire_inject_then_one_turn(self):
        self.post("earlier","b");src=self.post("  now\n")
        t=self.turn(src["seq"]);sent=[];pending=[]
        def send(v):
            sent.append(v);method=v.get("method")
            if "id" not in v:return
            from test_v6_quota_handoff import _rl
            result={"account/read":{"account":{"type":"chatgpt"}},"thread/start":{"thread":{"id":"t"},"modelProvider":"openai","model":"model"},"account/rateLimits/read":{"rateLimits":_rl(88)},"turn/start":{"turn":{"id":"x"}}}.get(method,{})
            if method=="turn/start":
                pending.append({"method":"item/completed","params":{"threadId":"t","turnId":"x","item":{"type":"agentMessage","text":"answer"}}})
            pending.append({"id":v["id"],"result":result})
            if method=="turn/start":pending.append({"method":"turn/completed","params":{"threadId":"t","turn":{"id":"x","status":"completed"}}})
        self.assertEqual(rpc.exchange(send,lambda:pending.pop(0),t,"model","TEMP"),"answer")
        self.assertEqual([x["method"] for x in sent],["initialize","initialized","account/read","thread/start","thread/inject_items","account/rateLimits/read","turn/start"])
        self.assertEqual(sent[-1]["params"]["input"],[{"type":"text","text":"  now\n"}])
        self.assertTrue(sent[3]["params"]["ephemeral"]);self.assertEqual(json.loads(sent[4]["params"]["items"][0]["content"][0]["text"])["sender"],"b")
    def test_codex_protocol_unavailable_never_attempts_turn(self):
        self.post("history");t=self.turn(self.post("hello")["seq"]);sent=[];pending=[]
        def send(v):
            sent.append(v)
            if "id" not in v:return
            if v["method"]=="thread/inject_items":pending.append({"id":v["id"],"error":{}})
            else:pending.append({"id":v["id"],"result":{"account":{"type":"chatgpt"},"thread":{"id":"t"},"modelProvider":"openai","model":"cx"}})
        with self.assertRaises(ValueError):rpc.exchange(send,lambda:pending.pop(0),t,"cx","tmp")
        self.assertNotIn("turn/start",[x["method"] for x in sent])
    def test_codex_known_bad_quota_stops_before_native_run(self):
        q=self.post("hi");member=dict(self.members[0],tool="codex");t=rc.begin(self.db,member,q["seq"])
        with patch.object(m.crew.guard,"codex_quota",side_effect=ValueError("blocked")),patch.object(rpc,"run") as launch:
            self.assertIsInstance(m._chat_reply_for_member(self.home,member,"hi",t,{"codex":{"path":"fake"}}),m._Notice)
            launch.assert_not_called()
    def exercise(self,text,discuss,answer):
        calls=[];threads=[];original=threading.Thread
        def track(*a,**kw):
            t=original(*a,**kw)
            if kw.get("daemon"):threads.append(t)
            return t
        def worker(home,member,text,turn,*a,**kw):
            calls.append((member["name"],text,turn.seq));return answer(member,text)
        with patch.object(m.crew,"discover",return_value={}),patch.object(m.crew,"load_bridges"),patch.object(m.threading,"Thread",side_effect=track),patch.object(m,"_chat_reply_for_member",side_effect=worker):
            q=m.apply_action(self.home,dict(action="chat_post",channel="room",text=text,ask_ai=True,discuss=discuss))
            self.assertTrue(threads);threads[0].join(8);self.assertFalse(threads[0].is_alive())
        return q,calls
    def test_parallel_first_wave_with_one_addressed_followup(self):
        q,calls=self.exercise("@all 分享",True,lambda m,text:"@c 同意吗？" if m["name"]=="a" else "意见")
        self.assertEqual(len(calls),4);self.assertEqual(calls[-1][:2],("c","@c 同意吗？"))
        self.assertEqual(self.db.execute("SELECT count(*) FROM room_delivery WHERE state='posted'").fetchone()[0],4)
        self.assertEqual(m.live_room()["thinking"],[])
    def test_free_talk_off_and_optional_unaddressed(self):
        _,calls=self.exercise("@all hello",False,lambda *a:"对吗？")
        self.assertEqual(len(calls),3)
        _,calls=self.exercise("今天聊什么？",True,lambda *a:"来了")
        self.assertEqual(len(calls),1)
    def test_receipt_not_participant_and_hidden_late_reply(self):
        def reply(member,text):
            m.apply_action(self.home,dict(action="member_remove",name=member["name"]))
            return "LATE"
        self.exercise("@a Hi",False,reply)
        self.assertFalse(self.db.execute("SELECT 1 FROM chat_messages WHERE body='LATE'").fetchone())
        self.assertEqual(self.db.execute("SELECT state FROM room_delivery").fetchone()[0],"membership-changed")
    def test_wrong_account_stops_before_thread_or_model(self):
        t=self.turn(self.post("hi")["seq"]);sent=[];pending=[]
        def send(v):
            sent.append(v)
            if "id" in v:pending.append({"id":v["id"],"result":{"account":{"type":"apiKey"}}})
        with self.assertRaisesRegex(ValueError,"订阅登录"):rpc.exchange(send,lambda:pending.pop(0),t,"cx","tmp")
        self.assertNotIn("turn/start",[x["method"] for x in sent])
    def test_positive_paid_balance_in_actual_connection_stops(self):
        from test_v6_quota_handoff import _rl
        t=self.turn(self.post("hi")["seq"]);sent=[];pending=[]
        def send(v):
            sent.append(v)
            results={"account/read":{"account":{"type":"chatgpt"}},"thread/start":{"thread":{"id":"t"},"model":"cx","modelProvider":"openai"},"account/rateLimits/read":{"rateLimits":_rl(80,has_credits=True,balance="3")}}
            if "id" in v:pending.append({"id":v["id"],"result":results.get(v["method"],{})})
        with self.assertRaises(ValueError):rpc.exchange(send,lambda:pending.pop(0),t,"cx","tmp")
        self.assertNotIn("turn/start",[x["method"] for x in sent])
    def test_antigravity_only_resumes_returned_member_id(self):
        member=dict(self.members[0],tool="antigravity",model="gemini-test");remote=str(uuid.uuid4())
        def request(text,result):
            q=self.post(text); t=rc.begin(self.db,member,q["seq"])
            with patch.object(m.crew.options,"models",return_value=["gemini-test"]),patch.object(m.crew.options,"quota"),patch.object(m,"_room_run",return_value=subprocess.CompletedProcess([],0,json.dumps(result).encode())) as fake:
                ans=m._chat_reply_for_member(self.home,member,text,t,{"antigravity":{"path":"fake"}})
                with m.crew.budget.atomic(self.db):rc.finish(self.db,t,"posted",q["seq"],getattr(ans,"native_id",None))
                return fake.call_args.args[1]
        first=request("  hi\n",{"response":"a","conversationId":remote});self.assertNotIn("--continue",first);self.assertNotIn("--conversation",first)
        second=request("next",{"response":"b"});self.assertIn(remote,second);self.assertEqual(second[-1],"next")
        self.assertTrue(any("useG1Credits" in flag and "false" in flag for flag in second))
        other=dict(member,name="b")
        self.assertFalse(rc.begin(self.db,other,self.post("other")["seq"]).native_id)
    def test_web_no_history_text_no_reuse_of_project_tab(self):
        self.post("MUST NOT BE REPLAYED","b");raw="  test\r\n";q=self.post(raw)
        for tool in ("muse","doubao"):
            member=dict(self.members[0],tool=tool)
            t=rc.begin(self.db,member,q["seq"]);self.assertFalse(t.history)
            with patch.object(m.crew.cdp,"check_bound",return_value=True),patch.object(m.crew.cdp,"run_prompt",return_value=" yes ") as run:
                self.assertEqual(m._chat_reply_for_member(self.home,member,raw,t,{})," yes ")
                self.assertEqual(run.call_args.args[1],raw);self.assertIs(run.call_args.kwargs["fresh_room"],True)
    def test_at_most_once_claim_race(self):
        seq=self.post("same request")["seq"]
        def claim(x):
            db=m.crew.connect(self.home)
            try:return rc.begin(db,self.members[0],seq)
            finally:db.close()
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:res=list(pool.map(claim,range(4)))
        self.assertEqual(sum(x is not None for x in res),1)

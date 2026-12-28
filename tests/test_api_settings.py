"""No calls to a real model, external service, or paid account."""
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'agent-crew'/'scripts'))
import api_connections as ac
import dashboard_settings as ui
import monitor

class Settings(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup); self.home=Path(self.tmp.name)
        self.local={'id':'studio','name':'Local Studio','kind':'custom','model':'demo','base':'http://127.0.0.1:19888/v1'}
        self.key='ephemeral-offline-test-value'
    def do(self,action,**p): return ac.action(self.home,dict(action=action,**p))
    def model(self,resp): return ac.action(self.home,{'action':'api_connection_models','id':'studio'},transport=lambda *args:resp)
    def test_initial_state_no_side_effects(self):
        self.assertEqual(ac.get(self.home),{'language':'zh','connections':[]});self.assertEqual(ac.language(self.home),'zh');self.assertEqual(list(self.home.iterdir()),[])
    def test_change_language_persists_and_restricts_values(self):
        self.assertEqual(self.do('api_language',language='en')['language'],'en');self.assertEqual(ac.language(self.home),'en')
        with self.assertRaisesRegex(ValueError,'language'): self.do('api_language',language='wrong')
    def test_save_local_without_network(self):
        with patch.object(ac,'request',side_effect=AssertionError): result=self.do('api_connection_save',**self.local)
        row=result['connections'][0];self.assertEqual(row['model'],'demo');self.assertIsNone(row['quota']);self.assertFalse(row['has_key'])
        self.assertEqual(ac.get(self.home),result);self.assertFalse((self.home/'crew.sqlite').exists())
    def test_models_from_transport_and_persistence(self):
        self.do('api_connection_save',**self.local)
        r=self.model({'data':[{'id':'seen'},{'id':'demo'}]}); self.assertEqual(r['connections'][0]['models'],['seen','demo'])
        self.assertEqual(self.do('api_settings_read'),r)
    def test_quota_unknown_for_unavailable_provider(self):
        self.do('api_connection_save',**self.local)
        with patch.object(ac,'request',side_effect=AssertionError), self.assertRaisesRegex(ValueError,'unsupported'): self.do('api_connection_quota',id='studio')
        self.assertIsNone(ac.get(self.home)['connections'][0]['quota'])
    def test_safe_addresses_and_no_key_reuse(self):
        for u in ['http://example.com','https://x:y@example.org','https://127.0.0.1/?token=a','http://127.0.0.1/../admin']:
            with self.assertRaisesRegex(ValueError,'url'): ac.url(u)
        with patch.object(ac,'crypt',return_value=b'protected'):
            self.do('api_connection_save',**{**self.local,'key':self.key})
            with self.assertRaisesRegex(ValueError,'rekey'):
                self.do('api_connection_save',**{**self.local,'base':'https://other.example/v1'})
    def test_invalid_custom_response_does_not_fake_models(self):
        self.do('api_connection_save',**self.local)
        with self.assertRaisesRegex(ValueError,'reply'): self.model({'no_models':True})
        self.assertIsNone(ac.get(self.home)['connections'][0]['models'])
    def test_delete_requires_confirmation_and_removes_only_profile(self):
        self.do('api_language',language='en');self.do('api_connection_save',**self.local)
        with self.assertRaisesRegex(ValueError,'confirm'): self.do('api_connection_remove',id='studio')
        r=self.do('api_connection_remove',id='studio',confirmed=True)
        self.assertEqual(r,{'language':'en','connections':[]})
    def test_balance_is_sourced_including_zero_and_failure(self):
        with patch.object(ac,'crypt',return_value=b'encrypted'):
            self.do('api_connection_save',**{**self.local,'kind':'deepseek','key':self.key})
            test={'id':'studio','action':'api_connection_quota'}
            paths=[]
            def api(b,p,k):paths.append((b,p));return {'balance_infos':[{'currency':'CNY','total_balance':'0.00'}]}
            r=ac.action(self.home,test,transport=api)['connections'][0]
            self.assertEqual(paths,[('https://api.deepseek.com','/user/balance')]);self.assertEqual(r['quota'],[{'amount':'0.00','currency':'CNY'}]);self.assertTrue(r['checked'])
            with self.assertRaisesRegex(ValueError,'reply'): ac.action(self.home,test,transport=lambda *a:{'balance_infos':[]})
            self.assertIsNone(ac.get(self.home)['connections'][0]['quota'])
    @unittest.skipUnless(os.name=='nt','Windows DPAPI')
    def test_encrypted_at_rest_not_in_public_view(self):
        self.do('api_connection_save',**{**self.local,'key':self.key})
        self.assertNotIn(self.key,json.dumps(ac.get(self.home)))
        self.assertNotIn(self.key.encode(),ac.dbpath(self.home).read_bytes())
        with ac.contextmanager_read(ac.dbpath(self.home)) as db: enc=db.execute('SELECT secret FROM connections').fetchone()[0]
        self.assertEqual(ac.crypt(enc,True).decode(),self.key)
    def test_shared_template_both_locales(self):
        src=(ROOT/'agent-crew/scripts/monitor.html').read_text(encoding='utf8')
        en=ui.page(src,'en'); zh=ui.page(src,'zh')
        for heading in ['My AI','Projects','Team notes','Refresh quota','New project']:
            self.assertIn(heading,en)
        for html in [en,zh]:
            self.assertEqual(html.count('id="deskSettings"'),1);self.assertNotIn('<!--AC_SETTINGS_PANEL-->',html)
            self.assertIn("text:val",html);self.assertIn('esc(m.body)',html)
            self.assertIn("lbl==='正常运行'",html);self.assertIn('data-m="@所有人"',html)
        self.assertIn('lang="en"',en);self.assertIn('lang="zh-CN"',zh);self.assertIn('团队笔记',zh)
    def test_normal_monitor_action_uses_same_settings(self):
        state=monitor.apply_action(self.home,{'action':'api_language','language':'en'})
        self.assertEqual(monitor.apply_action(self.home,{'action':'api_settings_read'}),state)
    def test_stays_local_no_credential_provider_scan(self):
        with patch.object(ac,'crypt',side_effect=AssertionError), patch.object(ac,'request',side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError,'key'):
                self.do('api_connection_save',**{**self.local,'kind':'openai'})
        self.assertEqual(ac.get(self.home)['connections'],[])

class LocalHTTP(unittest.TestCase):
    def test_loopback_http_reads_models_no_inference(self):
        from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
        import threading
        seen=[]
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.path)
                self.send_response(200);self.end_headers();self.wfile.write(b'{"data":[{"id":"fixture-only"}]}')
            def log_message(self,*args): pass
        with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server, tempfile.TemporaryDirectory() as tmp:
            th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
            try:
                h=Path(tmp)
                ac.action(h,{'action':'api_connection_save','id':'fixture','name':'Offline fixture','kind':'custom','model':'fixture-only','base':f'http://127.0.0.1:{server.server_port}/v1'})
                r=ac.action(h,{'action':'api_connection_models','id':'fixture'})
                self.assertEqual(r['connections'][0]['models'],['fixture-only'])
                self.assertEqual(seen,['/v1/models'])
            finally:server.shutdown();th.join()

class ManualApiChat(unittest.TestCase):
    def setUp(self):
        from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
        import threading
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.home=Path(self.tmp.name)
        self.posts=[];self.gets=[]
        posts,gets=self.posts,self.gets
        class Fixture(BaseHTTPRequestHandler):
            def do_GET(self):
                gets.append(self.path); self.answer({"data":[{"id":"fixture-chat"}]})
            def do_POST(self):
                posts.append((self.path,json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                self.answer({"choices":[{"message":{"content":"LOCAL_FIXTURE_REPLY"}}]})
            def answer(self,body):
                self.send_response(200);self.send_header("Content-Type","application/json");self.end_headers()
                self.wfile.write(json.dumps(body).encode())
            def log_message(self,*a):pass
        self.server=ThreadingHTTPServer(("127.0.0.1",0),Fixture)
        self.addCleanup(self.server.server_close)
        thread=threading.Thread(target=self.server.serve_forever,daemon=True);thread.start()
        self.addCleanup(self.server.shutdown)
        monitor.crew.init(self.home,"standard",3,quiet=True)
        self.profile=dict(id="local-studio",name="Local fixture",kind="custom",base=f"http://127.0.0.1:{self.server.server_port}/v1",model="fixture-chat")
        self.act("api_connection_save",**self.profile)
    def act(self,action,**kwargs):return monitor.apply_action(self.home,{"action":action,**kwargs})
    def enable(self):
        self.act("api_connection_models",id=self.profile["id"])
        state=self.act("api_connection_chat",id=self.profile["id"],enabled=True,confirmed=True)
        self.rev=state["connections"][0]["revision"]
        self.assertFalse(self.posts)
    def member(self):
        self.enable()
        self.name=self.act("member_add",tool="api-chat",model=self.profile["id"],name="api_fixture")["added"]
        return self.name
    def payload(self,**changes):
        import uuid
        return {"channel":"room","sender":"supervisor","text":"精确保留原话：  hello  ", "ask_ai":True,
                "to":self.name,"api_member":self.name,"api_revision":self.rev,"api_ack":True,"discuss":False,
                "client_message_id":str(uuid.uuid4()),**changes}
    def wait_reply(self,seq):
        import time
        for _ in range(160):
            db=monitor.crew.connect(self.home)
            try: rows=monitor.crew.chat.read(db,"room",since=seq)
            finally:db.close()
            if any(r.get("reply_to")==seq for r in rows):return rows
            time.sleep(.025)
        self.fail("No recorded reply or system receipt")
    def test_disabled_default_and_directory_required(self):
        self.assertFalse(ac.connection(self.home,self.profile["id"])["chat_enabled"])
        with self.assertRaisesRegex(ValueError,"Enable"):self.act("member_add",tool="api-chat",model=self.profile["id"])
        with self.assertRaisesRegex(ValueError,"model_unverified"):self.act("api_connection_chat",id=self.profile["id"],enabled=True,confirmed=True)
        db=monitor.crew.connect(self.home)
        try:
            with self.assertRaisesRegex(ValueError,"Register API"):monitor.crew.members.register(db,"fake","api-chat","fixture")
        finally:db.close()
        self.assertFalse(self.posts)
    def test_original_group_api_end_to_end_once(self):
        self.member()
        self.act("chat_post",channel="room",sender="supervisor",text="@所有人",ask_ai=True,discuss=True)
        self.act("chat_post",channel="room",sender="supervisor",text="@api_fixture 不经授权",ask_ai=True,discuss=False)
        self.act("chat_post",channel="room",sender="supervisor",text="没有指名",ask_ai=True,discuss=True)
        self.assertFalse(self.posts)
        payload=self.payload()
        msg=self.act("chat_post",**payload)
        rows=self.wait_reply(msg["seq"])
        self.assertTrue(any(r["sender"]==self.name and r["body"]=="LOCAL_FIXTURE_REPLY" for r in rows),rows)
        self.assertTrue(self.act("chat_post",**payload)["duplicate"])
        self.assertEqual(len(self.posts),1)
        path,obj=self.posts[0];self.assertEqual(path,"/v1/chat/completions")
        self.assertEqual(obj["messages"],[{"role":"user","content":payload["text"]}])
        self.assertEqual(obj["model"],"fixture-chat");self.assertEqual(obj["max_tokens"],512)
        self.assertFalse(obj["stream"])
        db=monitor.crew.connect(self.home)
        try:
            self.assertEqual(db.execute("SELECT count(*) FROM jobs").fetchone()[0],0)
            self.assertEqual(db.execute("SELECT used FROM policy").fetchone()[0],1)
            self.assertEqual(tuple(db.execute("SELECT tool,model FROM room_calls").fetchone()),("api-chat","fixture-chat"))
        finally:db.close()
    def test_unauthorized_and_changed_route_fails_closed(self):
        self.member()
        for args in ({"api_ack":False},{"discuss":True},{"to":"all"},{"api_revision":"old"}):
            with self.assertRaises(ValueError):self.act("chat_post",**self.payload(**args))
        self.act("api_connection_save",**{**self.profile,"model":"new-model"})
        self.assertFalse(ac.connection(self.home,self.profile["id"])["chat_enabled"])
        with self.assertRaises(ValueError):self.act("chat_post",**self.payload())
        self.assertFalse(self.posts)
    def test_cannot_bypass_global_cap(self):
        self.member()
        db=monitor.crew.connect(self.home)
        try:monitor.crew.budget.configure(db,total=0)
        finally:db.close()
        msg=self.act("chat_post",**self.payload())
        self.wait_reply(msg["seq"]);self.assertFalse(self.posts)
    def test_disable_and_remove_leave_members_and_history(self):
        self.member()
        self.act("api_connection_chat",id=self.profile["id"],enabled=False,confirmed=True)
        with self.assertRaises(ValueError):self.act("chat_post",**self.payload())
        self.act("api_connection_remove",id=self.profile["id"],confirmed=True)
        db=monitor.crew.connect(self.home)
        try:self.assertTrue(monitor.crew.members.exists(db,self.name))
        finally:db.close()
        self.assertFalse(self.posts)

class APIProtection(unittest.TestCase):
    def test_echoed_secret_detected_even_if_json_escaped(self):
        key='fixture"with\\escapes'
        self.assertTrue(ac.contains_key({"choices":[{"message":{"content":"echo "+key}}]},key))
        self.assertTrue(ac.contains_key({key:None},key))
        self.assertFalse(ac.contains_key({"choices":["reply"]},key))
    def test_reported_empty_balance_is_never_eligible(self):
        c={"chat_enabled":True,"model":"m","models":["m"],"quota":[{"amount":"0.00","currency":"CNY"}]}
        self.assertFalse(ac.route_available(c))
        c["quota"]=[{"amount":"4.00","currency":"CNY"}]
        self.assertTrue(ac.route_available(c))

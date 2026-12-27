import json
import tempfile
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'agent-crew/scripts'))
import agentcrew as c
import project_team as pt
import peerloop


class ProjectTeam(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name).resolve()
        self.folder=self.home/'workspace'
        self.folder.mkdir()
        self.old=self.folder/'a.txt'
        self.old.write_text("local")
        c.init(self.home,"standard",0)
        self.db=c.connect(self.home)
        self.addCleanup(self.db.close)
        for name in ['writer','critic']:
            c.members.register(self.db,name,'mock',name)
        self.call('brief',goal='count',allow=['a.txt','b.txt'],lead='writer')
        self.parts=[dict(file=f,task="count",must=["total"]) for f in ['a.txt','b.txt']]
        self.save()

    def save(self):
        raw=json.dumps(self.parts).encode()
        (self.home/'spec').write_bytes(raw)
        c.change(self.db,'unit','accepted','verified',artifact='spec',hash=c.digest(raw))

    def call(self,op,**kwargs):
        a=NS(command='project-'+op,id='unit',commit=kwargs.pop('commit',None),**kwargs)
        return pt.handle(c,self.db,self.home,a)

    def plan(self,stamp=None):
        return self.call('plan',authors=['writer','critic'],reviewers=['writer','critic'],commit=stamp)

    def ready(self):
        plan=self.plan()
        self.assertEqual([p["author"]["name"] for p in plan["tasks"]],['writer','critic'])
        self.plan(plan["confirmation"])
        for k in ['unit-1','unit-2']:
            raw=b'{"total":3}'
            (self.home/k).write_bytes(raw)
            c.change(self.db,k,'accepted','Peer pass',artifact=k,hash=c.digest(raw),reviewed=1)

    def test_conflict(self):
        self.ready()
        stamp=self.call('apply')['confirmation']
        self.old.write_text("manual")
        with self.assertRaisesRegex(ValueError,"Conflict"):
            self.call('apply',commit=stamp)
        self.assertEqual(self.old.read_text(),"manual")
        self.assertFalse((self.folder/'b.txt').exists())

    def test_preview_and_backup(self):
        self.ready()
        preview=self.call('apply')
        self.assertEqual(self.old.read_text(),'local')
        with self.assertRaisesRegex(ValueError,'differ'):
            self.call('apply',commit='bad')
        res=self.call('apply',commit=preview['confirmation'])
        self.assertEqual((self.home/res['backup']/'a.txt').read_text(),'local')
        self.assertEqual(self.old.read_text(),'{"total":3}')
        self.assertTrue(self.call('status')['applied'])
        with self.assertRaises(ValueError):
            self.call('apply',commit=preview['confirmation'])

    def test_rollback(self):
        self.ready()
        stamp=self.call('apply')['confirmation']
        with patch.object(pt.os,'link',side_effect=OSError('disk')):
            with self.assertRaises(OSError):
                self.call('apply',commit=stamp)
        self.assertEqual(self.old.read_text(),'local')
        self.assertFalse(self.call('status')['applied'])

    def test_no_escape_or_overlap(self):
        for bad in ['../a.txt','CON.txt','D:/x.txt','a.exe','a.txt:secret']:
            with self.assertRaises(ValueError):
                pt.checked_path(self.home,bad)
        for bad in ['a.txt','../z.txt','secret.txt']:
            self.parts[1]['file']=bad
            self.save()
            with self.assertRaises(ValueError):self.plan()
        self.assertEqual(self.db.execute('SELECT count(*) FROM jobs').fetchone()[0],1)

    def test_notes(self):
        stamp=self.plan()['confirmation']
        self.call('note',text="Rule 42")
        with self.assertRaises(ValueError):self.plan(stamp)
        self.plan(self.plan()['confirmation'])
        self.db.close()
        self.db=c.connect(self.home)
        self.addCleanup(self.db.close)
        j=c.job(self.db,'unit-1')
        prompt=c.prompt_for(self.db,self.home,j,False)
        self.assertIn('Rule 42',prompt)
        self.assertIn('local',prompt)
        with self.assertRaises(ValueError):self.call('apply')

    def test_tampered_result(self):
        self.ready()
        (self.home/'unit-2').write_text("other")
        with self.assertRaisesRegex(ValueError,"Artifact changed"):self.call('apply')

    def test_file_rework(self):
        self.parts[0]["task"]="[bad] count"
        self.save()
        self.plan(self.plan()["confirmation"])
        for key in ["unit-1","unit-2"]:
            state=peerloop.run(c,self.db,self.home,NS(id=key,must=["total"],limit=4,
                reworks=1,live=False,points_reviews=0))
            self.assertEqual(state["state"],"accepted")
        self.assertEqual(self.call("status")["tasks"][0]["retries"],1)
        self.assertEqual(self.old.read_text(),"local")
        res=self.call("apply",commit=self.call("apply")["confirmation"])
        self.assertTrue(res["applied"])
        self.assertEqual(json.loads(self.old.read_bytes()),{"total":3})

    def test_unrelated_memory_excluded(self):
        self.plan(self.plan()["confirmation"])
        j=c.job(self.db,"unit-1")
        with patch.object(c.chat,"context_for_member",side_effect=AssertionError), patch.object(
                c.members,"context_for",side_effect=AssertionError):
            c.prompt_for(self.db,self.home,j,False)
        self.old.write_text("manual")
        with self.assertRaisesRegex(ValueError,"Workspace changed"):
            c.prompt_for(self.db,self.home,j,False)

    def run_team(self,**kw):
        args=dict(live=False,tools=["mock"],limit=6,reworks=1,workbuddy_turns=0,
                  answers=None,runner=None,target=None)
        args.update(kw)
        return self.call("run",**args)

    def test_auto_resume(self):
        self.parts[0]["task"]="[bad] count"
        self.save()
        self.plan(self.plan()["confirmation"])
        with self.assertRaisesRegex(ValueError,"limit"):
            self.run_team(limit=4)
        self.assertEqual(self.call("status")["supervisor"]["stage"],"paused")
        self.assertEqual(c.job(self.db,"unit-1")["state"],"accepted")
        result=self.run_team(limit=2)
        self.assertEqual(result["state"],"ready")
        self.assertEqual(result["launches"],2)
        self.assertEqual(self.old.read_text(),"local")
        self.assertEqual(self.run_team()["launches"],0)
        self.assertEqual(self.call("status")["supervisor"]["stage"],"ready")

    def test_auto_guard(self):
        self.plan(self.plan()["confirmation"])
        with self.assertRaisesRegex(ValueError,"tools"):self.run_team(tools=["codex"])
        with self.assertRaisesRegex(ValueError,"live"):self.run_team(live=True)
        import sqlite3
        mutex=sqlite3.connect(self.home/"supervisor.sqlite")
        try:
            mutex.execute("BEGIN IMMEDIATE")
            with self.assertRaisesRegex(ValueError,"busy"):self.run_team()
        finally:
            mutex.close()
        self.assertEqual(c.job(self.db,"unit-1")["turn"],0)

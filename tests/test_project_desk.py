import sys, tempfile, unittest, json, threading, time
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"agent-crew/scripts"))
import agentcrew as c
import project_desk as desk
import project_hub as hub

class Desk(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name).resolve()
        c.init(self.base,"standard",0,quiet=True)
        db=c.connect(self.base)
        for name,tool,model in (("cx","codex","gpt-test"),("wb","workbuddy","deepseek-v4.1-flash")):
            c.members.register(db,name,tool,model)
        db.close()
        created=hub.create(c,self.base,dict(action="project_create",lead="cx",files="",goal="个人提示词知识库"))
        self.key=created["id"]
        self.rows=created["draft"]
        self.folder=self.base/"projects"/self.key
        self.db=c.connect(self.folder)
        self.addCleanup(self.db.close)
    def op(self,op,**args):
        return desk.action(c,self.base,dict(id=self.key,op=op,**args))
    def wait(self):
        for _ in range(160):
            if self.folder not in desk.running:return
            time.sleep(.05)
        self.fail("worker stuck")
    def view(self):
        return hub.overview(c,self.base)[0]
    def analysis(self):
        def fake(*args,**kwargs):
            with __import__("contextlib").closing(c.connect(self.folder)) as db:
                spec=json.dumps([dict(file="index.html",task="create page",must=["html"])])
                (self.folder/"brief").write_bytes(spec.encode())
                c.change(db,self.key,"review","review",hash=c.digest(spec.encode()),artifact="brief")
            return __import__("subprocess").CompletedProcess([],0,b"")
        with patch.object(c,"discover",return_value={"codex":{"path":"fake"}}),patch.object(desk.subprocess,"run",side_effect=fake):
            self.op("analyze",rows=self.rows,ack=True,lead="cx")
            self.wait()
        self.assertEqual(self.view()["desk"]["analysis"][0]["must"],["html"])
    def test_confirm_pause_rework_and_apply(self):
        self.analysis()
        with self.assertRaises(ValueError):
            self.op("run",rows=self.rows,ack=True,limit=2,points=0)
        started=threading.Event()
        def job(c,db,folder,a):
            started.set()
            a.stop.wait(3)
            raise ValueError("pause")
        with patch.object(desk.pt,"supervise",side_effect=job):
            self.op("run",rows=self.rows,limit=2,points=1,ack=True)
            self.assertTrue(started.wait(3))
            with self.assertRaises(ValueError):self.op("run",limit=2,points=1,ack=True)
            self.op("pause")
            self.wait()
        self.assertEqual(c.budget.snapshot(self.db)["allowed"],0)
        task=self.view()["tasks"][0]["id"]
        data=b"<html></html>"
        (self.folder/"page").write_bytes(data)
        def accept():
            c.change(self.db,task,"accepted","pass",reviewed=1,hash=c.digest(data),artifact="page")
        accept()
        self.op("revise",task=task,text="fix",revision=c.digest(data))
        self.assertEqual(c.job(self.db,task)["state"],"queued")
        accept()
        preview=self.op("preview")
        with self.assertRaises(ValueError): self.op("apply",commit="wrong")
        self.assertFalse((self.folder/"workspace/index.html").exists())
        self.op("apply",commit=preview["confirmation"])
        self.assertEqual((self.folder/"workspace/index.html").read_bytes(),data)
        with self.assertRaises(ValueError):self.op("apply",commit=preview["confirmation"])
    def test_workbuddy_lead_consent(self):
        with self.assertRaises(ValueError):
            self.op("analyze",rows=self.rows,ack=True,lead="wb")
        def failing_cli(*args,**kwargs):
            with __import__("contextlib").closing(c.connect(self.folder)) as db:
                self.assertTrue(c.members.consent(db,self.key))
            return __import__("subprocess").CompletedProcess([],2,b'{"error":"no login"}')
        with patch.object(c,"discover",return_value={"workbuddy":{"path":"fake"}}),patch.object(desk.subprocess,"run",side_effect=failing_cli):
            self.op("analyze",rows=self.rows,ack=True,lead="wb",points=1)
            self.wait()
        self.assertIn("no login",self.view()["desk"]["message"])
        self.assertFalse(c.members.consent(self.db,self.key))
        self.assertEqual(c.budget.snapshot(self.db)["allowed"],0)

    def test_controls(self):
        self.assertEqual(self.rows[0]["file"],"index.html")
        self.op("cancel")
        self.assertTrue(self.view()["desk"]["cancelled"])
        with self.assertRaises(ValueError):self.op("analyze",rows=self.rows,ack=True,lead="cx")
        self.op("restore")
        for row in (dict(self.rows[0],file="../escape.js"),dict(self.rows[0],author="wb",reviewer="wb")):
            with self.assertRaises(ValueError):self.op("analyze",rows=[row],ack=True,lead="cx")
        c.change(self.db,self.key,"waiting","question")
        w=self.view()["desk"]["waiting"][0]
        with self.assertRaises(ValueError):self.op("answer",task=self.key,ref=w["ref"]+1,text="no")
        self.op("answer",task=self.key,ref=w["ref"],text="yes")
        self.assertEqual(c.job(self.db,self.key)["state"],"queued")

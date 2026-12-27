from pathlib import Path
import sys,json,tempfile,unittest
from types import SimpleNamespace as NS
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"agent-crew/scripts"))
import agentcrew as c
import project_team as pt
import project_hub as hub
import monitor


class Hub(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.parent=self.root/"hub"
        c.init(self.parent,"standard",0)
        db=c.connect(self.parent)
        for name in ("red","blue"):c.members.register(db,name,"mock",name)
        db.close()

    def create(self,goal="创建一个网页",files=""):
        return monitor.apply_action(self.parent,dict(action="project_create",goal=goal,lead="red",files=files))

    def test_center(self):
        a=self.create()
        b=self.create("写报告")
        self.assertNotEqual(a["id"],b["id"])
        self.assertEqual(a["draft"][2]["file"],"ui/app.js")
        self.assertEqual(len(hub.overview(c,self.parent)),2)
        db=c.connect(self.parent)
        self.assertEqual(db.execute("select count(*) from jobs").fetchone()[0],0)
        db.close()
        for info in [a,b]:
            db=c.connect(self.parent/"projects"/info["id"])
            self.assertEqual(c.budget.snapshot(db)["allowed"],0)
            db.close()

    def test_paths(self):
        for bad in ["a/../b.py","foo//bar.py","COM1/title.txt","/root/f.py","a\\b.py","test/a.txt TEST/A.txt"]:
            with self.assertRaises(ValueError):self.create(files=bad)
        self.assertFalse(hub.overview(c,self.parent))

    def prepare(self):
        self.key=self.create(files="a/name.py b/name.py")["id"]
        self.home=self.parent/"projects"/self.key
        self.db=c.connect(self.home)
        self.addCleanup(self.db.close)
        spec=[]
        for folder in ("a","b"):
            path=self.home/"workspace"/folder/"name.py"
            path.parent.mkdir(parents=True)
            path.write_bytes(("#"+folder*24000+"\n").encode())
            spec.append(dict(file=folder+"/name.py",must=["count"],task="count"))
        self.accept(self.key,json.dumps(spec))
        args=dict(authors=["red","blue"],reviewers=["red","blue"])
        stamp=self.call("plan",**args)["confirmation"]
        self.call("plan",commit=stamp,**args)
        for i in ("1","2"):
            self.accept(self.key+"-"+i,"#"+i*28000+"\ncount=2")

    def accept(self,key,body):
        (self.home/key).write_bytes(body.encode())
        c.change(self.db,key,"accepted","pass",reviewed=1,artifact=key,hash=c.digest(body.encode()))

    def call(self,op,**kw):
        return pt.handle(c,self.db,self.home,NS(command="project-"+op,id=self.key,commit=kw.pop("commit",None),**kw))

    def test_large_nested(self):
        self.prepare()
        res=self.call("apply",commit=self.call("apply")["confirmation"])
        for folder in ("a","b"):
            path=Path(folder)/"name.py"
            self.assertEqual((self.home/res["backup"]/path).read_bytes(),("#"+folder*24000+"\n").encode())
            self.assertGreater((self.home/"workspace"/path).stat().st_size,27000)

    def test_suite(self):
        self.prepare()
        script=self.root/"checks.py"
        script.write_text("from pathlib import Path\nassert 'count=3' in Path('a/name.py').read_text()")
        args=dict(runner=script,target="a/name.py",rework=True)
        self.assertTrue(self.call("test",**args)["requeued"])
        self.assertEqual(c.job(self.db,self.key+"-2")["state"],"accepted")
        self.assertIn("count=2",pt.context(c,self.db,self.home,self.key+"-1"))
        self.accept(self.key+"-1","count=3")
        with self.assertRaises(ValueError):self.call("apply")
        self.assertTrue(self.call("test",**args)["passed"])
        self.assertTrue(self.call("apply")["confirmation"])

    def test_syntax(self):
        self.prepare()
        self.assertIn("name.py",pt.check_file(self.db,self.key+"-1","count ="))
        self.accept(self.key+"-1","count =")
        with self.assertRaises(ValueError):self.call("apply")

    def test_bridges_propagation_and_parent_fallback(self):
        import os
        from unittest.mock import patch
        fake_node=self.root/"node.exe"
        fake_cb=self.root/"codebuddy"
        fake_node.write_text("x",encoding="utf-8")
        fake_cb.write_text("x",encoding="utf-8")
        (self.parent/"bridges.json").write_text(
            json.dumps({"AGENTCREW_NODE":str(fake_node),"AGENTCREW_CODEBUDDY":str(fake_cb)}),
            encoding="utf-8",
        )
        proj=self.create(files="src/a.py")
        child=self.parent/"projects"/proj["id"]
        self.assertTrue((child/"bridges.json").is_file())
        (child/"bridges.json").unlink()
        # Even without child bridges.json, load_bridges falls back to parent hub bridges.json
        with patch.dict(os.environ,{},clear=True):
            c.load_bridges(child)
            self.assertEqual(os.environ.get("AGENTCREW_CODEBUDDY"),str(fake_cb))
            self.assertEqual(os.environ.get("AGENTCREW_NODE"),str(fake_node))

    def test_codebuddy_empty_output_surfaces_stderr(self):
        from unittest.mock import patch
        proj=self.create(files="src/a.py")
        child=self.parent/"projects"/proj["id"]
        db=c.connect(child)
        self.addCleanup(db.close)
        c.add(db,NS(id="wb-err",agent="workbuddy",goal="Check",after=[],contains="",json_object=False,pool=None,peer=None))
        c.change(db,"wb-err","running","workbuddy",turn=1)
        j=dict(c.job(db,"wb-err"))
        j["turn"]=0
        err_script=self.root/"emit_err.py"
        err_script.write_text("import sys; sys.stderr.write('connect ECONNREFUSED 127.0.0.1:57745\\n')",encoding="utf-8")
        a=NS(exe=sys.executable,model="deepseek-v4.1-flash",permission="read-only",timeout=30,idle_timeout=15,zero_cost=True,workspace=None)
        with patch.object(c,"command",lambda *args:[sys.executable,"-I",str(err_script)]):
            with self.assertRaisesRegex(ValueError,r"Empty CodeBuddy output.*ECONNREFUSED 127\.0\.0\.1:57745"):
                c.execute(db,child,j,"workbuddy",False,a)

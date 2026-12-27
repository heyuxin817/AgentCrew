import copy,hashlib,json,subprocess,sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"agent-crew/scripts"))
import agentcrew as c
import skills,workbench,monitor,budget

SPEC={"version":1,"name":"general-task","roles":[
    {"id":"planner","responsibility":"Define scope","tool":"mock","model":"planner","skills":[]},
    {"id":"reviewer","responsibility":"Check work","tool":"mock","model":"reviewer","skills":[]}
],"steps":[
    {"id":"brief","role":"planner","goal":"Confirm scope","after":[],"acceptance":["Scope approved"]},
    {"id":"review","role":"reviewer","goal":"Check scope","after":["brief"],"acceptance":["Requirements recorded"]}
]}

class RegistryBuilderTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.home=self.root/"ledger"
        c.init(self.home,"standard",0)
        self.db=c.connect(self.home)
        self.addCleanup(self.db.close)
        c.members.register(self.db,"existing","mock","existing",role="preserve")
        c.add(self.db,NS(id="existing-task",member="existing",goal="Keep this",after=[],contains="",json_object=False,pool=None,peer=None,peer_member=None))
    def manifest(self, spec):
        f=self.root/"manifest.json";f.write_text(json.dumps(spec),encoding="utf8")
        return f
    def snapshot(self):
        return (
            self.db.execute("SELECT count(*) FROM members").fetchone()[0],
            self.db.execute("SELECT count(*) FROM jobs").fetchone()[0],
            budget.snapshot(self.db)["used"],
        )

    def test_catalog_dedup_conflict_and_existing_registry(self):
        root=self.root/"canonical"; one=root/"a";one.mkdir(parents=True)
        common="---\nname: common\ndescription: Canonical\n---\nBody"
        a=one/"SKILL.md";a.write_text(common,encoding="utf8")
        cp=self.root/"other"/"a";cp.mkdir(parents=True); b=cp/"SKILL.md";b.write_text(common,encoding="utf8")
        cp2=self.root/"other"/"unique";cp2.mkdir();u=cp2/"SKILL.md";u.write_text("---\nname: extra\n---\nThird party instructions",encoding="utf8")
        cat=self.root/"catalog.tsv";cat.write_text(f"common\tsingle\t{b}\nextra\tsingle\t{u}\n",encoding="utf8")
        skills.add_root(self.db,root)
        skills.add_catalog(self.db,cat)
        scan=skills.scan(self.db,self.home)
        self.assertEqual(len(scan["skills"]),2);self.assertEqual(len(scan["variants"]),3)
        self.assertEqual(scan["conflicts"],[])
        self.assertEqual(next(x for x in scan["skills"] if x["name"]=="common")["skill_path"],str(a.resolve()))
        self.assertEqual(next(x for x in scan["skills"] if x["name"]=="extra")["excerpt"],"")
        skills.assign(self.db,"existing",["common","extra"])
        self.assertEqual(len(skills.context_for_member(self.db,"existing")),2)
        b.write_text(common+" different",encoding="utf8")
        scan=skills.scan(self.db,self.home)
        self.assertEqual(len(scan["conflicts"]),1)
        self.assertTrue(skills.variant_status(self.db,"common")["ambiguous"])
        with self.assertRaises(ValueError):skills.assign(self.db,"existing",["common"])
        self.assertIn("conflicting shared versions",skills.context_for_member(self.db,"existing")[0])
        cat.unlink()
        with self.assertRaises(ValueError):skills.scan(self.db,self.home)
        self.assertEqual(len(skills.list_skills(self.db)),2)

    def test_confirmed_creation_same_ledger_and_no_run(self):
        before=self.snapshot()
        plan=workbench.preview_manifest(self.home,SPEC)
        self.assertTrue(plan["ready_to_create"])
        self.assertEqual(before,self.snapshot())
        with patch.object(c.subprocess,"Popen") as launch:
            with self.assertRaises(ValueError):
                workbench.create_manifest(c,self.home,SPEC,"0"*64)
            self.assertEqual(before,self.snapshot())
            result=workbench.create_manifest(c,self.home,SPEC,plan["confirmation"])
            launch.assert_not_called()
        self.assertEqual(self.snapshot(),(before[0]+2,before[1]+2,0))
        self.assertEqual(result["live_launches"],0)
        self.assertEqual(c.job(self.db,"existing-task")["goal"],"Keep this")
        self.assertEqual(c.members.get_profile(self.db,"existing")["role"],"preserve")
        keys=plan["task_ids"]
        self.assertEqual(json.loads(c.job(self.db,keys["review"])["deps"]),[keys["brief"]])
        self.assertEqual(c.job(self.db,keys["review"])["state"],"queued")
        self.assertIn("Requirements recorded",c.job(self.db,keys["review"])["goal"])
        with self.assertRaises(ValueError):workbench.create_manifest(c,self.home,SPEC,plan["confirmation"])
        self.assertEqual(self.snapshot(),(before[0]+2,before[1]+2,0))

    def test_stale_and_atomic_rollback(self):
        before=self.snapshot()
        plan=workbench.preview_manifest(self.home,SPEC)
        changed=copy.deepcopy(SPEC);changed["steps"][0]["goal"]="changed"
        with self.assertRaises(ValueError):workbench.create_manifest(c,self.home,changed,plan["confirmation"])
        orig=c.add
        def fail(db,a):
            if a.id==plan["task_ids"]["review"]:raise ValueError("simulated write failure")
            return orig(db,a)
        with patch.object(c,"add",side_effect=fail):
            with self.assertRaisesRegex(ValueError,"simulated write failure"):workbench.create_manifest(c,self.home,SPEC,plan["confirmation"])
        self.assertEqual(self.snapshot(),before)
        self.assertTrue(workbench.preview_manifest(self.home,SPEC)["ready_to_create"])

    def test_actual_cli_and_monitor_confirmation(self):
        before=self.snapshot()
        f=self.manifest(SPEC)
        base=[sys.executable,"-I","-B",c.__file__,"--home",str(self.home)]
        r=subprocess.run(base+["workbench-preview",str(f)],capture_output=True,timeout=30,check=True)
        plan=json.loads(r.stdout.decode("utf8"))
        with self.assertRaises(ValueError):
            monitor.apply_action(self.home,{"action":"workbench_create","manifest":SPEC,"confirmation":plan["confirmation"],"confirmed":False})
        r=subprocess.run(base+["workbench-create",str(f),"--confirm",plan["confirmation"]],capture_output=True,timeout=30,check=True)
        result=json.loads(r.stdout.decode("utf8"));self.assertTrue(result["created"])
        self.assertEqual(self.snapshot(),(before[0]+2,before[1]+2,0))
        another=copy.deepcopy(SPEC);another["name"]="next-general"
        plan=monitor.apply_action(self.home,{"action":"workbench_preview","manifest":another})
        self.assertTrue(plan["preview_only"])
        before=self.snapshot()
        with patch.object(c.subprocess,"Popen") as launch:
            result=monitor.apply_action(self.home,{"action":"workbench_create","manifest":another,"confirmation":plan["confirmation"],"confirmed":True})
            launch.assert_not_called()
        self.assertEqual(self.snapshot(),(before[0]+2,before[1]+2,0))

if __name__=="__main__":unittest.main()

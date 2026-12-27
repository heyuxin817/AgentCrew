import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"agent-crew/scripts"))
import agentcrew as c
import peerloop


class Collaboration(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        c.init(self.home,"standard",0)
        self.db=c.connect(self.home)
        self.addCleanup(self.db.close)
        for name in ["writer","critic","backup"]:
            c.members.register(self.db,name,"mock",name)
        self.task=NS(id="sample",goal="[ask] [bad]",authors=["writer"],reviewers=["critic"],must=["total"],after=[],commit=None)
        self.args=NS(id="sample",must=["total"],limit=6,reworks=1,live=False,points_reviews=0)

    def plan(self):
        return peerloop.plan(c,self.db,self.task)

    def commit(self):
        self.task.commit=self.plan()["confirmation"]
        self.assertTrue(self.plan()["committed"])

    def execute(self):
        return peerloop.run(c,self.db,self.home,self.args)

    def test_ask_resume_rework(self):
        self.commit()
        with self.assertRaisesRegex(ValueError,"unanswered"):
            self.execute()
        self.args.answers=self.home/"answers.json"
        self.args.answers.write_text(json.dumps({"Count by ID?":"Count by ID"}))
        result=self.execute()
        self.assertEqual(result,dict(state="accepted",launches=4,reviews=2))
        self.assertEqual(c.job(self.db,"sample")["retries"],1)
        self.assertEqual(self.execute()["launches"],0)
        self.assertEqual(c.budget.snapshot(self.db)["used"],0)
        reviews=[json.loads(r[0]) for r in self.db.execute("SELECT body FROM events WHERE kind='reviewer-turn' ORDER BY seq")]
        self.assertEqual(len(reviews),2)
        self.assertNotEqual(reviews[0]["hash"],reviews[1]["hash"])

    def test_preview(self):
        self.task.commit=self.plan()["confirmation"]
        self.task.goal="changed"
        with self.assertRaisesRegex(ValueError,"Plan changed"):
            self.plan()
        self.assertEqual(self.db.execute("SELECT count(*) FROM jobs").fetchone()[0],0)

    def test_self(self):
        self.task.reviewers=["writer"]
        with self.assertRaisesRegex(ValueError,"independent"):
            self.plan()

    def test_load_and_dependencies(self):
        self.commit()
        self.task.id="next"
        self.task.commit=None
        self.task.after=["sample"]
        self.task.authors.append("backup")
        self.assertEqual(self.plan()["author"]["name"],"backup")
        self.commit()
        self.args.id="next"
        with self.assertRaisesRegex(ValueError,"dependencies"):
            self.execute()

    def test_binding(self):
        self.commit()
        self.args.must=["other"]
        with self.assertRaisesRegex(ValueError,"checks changed"):
            self.execute()
        self.db.execute("UPDATE members SET model='another' WHERE name='writer'")
        with self.assertRaisesRegex(ValueError,"team changed"):
            self.execute()

    def test_no_bypass(self):
        self.task.goal="count"
        self.commit()
        self.args.limit=1
        with self.assertRaisesRegex(ValueError,"launch limit"):
            self.execute()
        j=c.job(self.db,"sample")
        with self.assertRaisesRegex(ValueError,"reviewer must pass"):
            c.control(self.db,self.home,NS(command="approve",id="sample",hash=j["hash"],text="ok"))

    def test_shared_result(self):
        self.task.goal="first"
        self.commit()
        self.execute()
        self.task.id="next"
        self.task.commit=None
        self.task.inputs=["sample"]
        self.commit()
        j=c.job(self.db,"next")
        self.assertIn("Upstream results",c.prompt_for(self.db,self.home,j,False))
        self.args.id="next"
        self.assertEqual(self.execute()["state"],"accepted")
        src=c.job(self.db,"sample")
        (self.home/src["artifact"]).write_text("changed")
        with self.assertRaisesRegex(ValueError,"Artifact changed"):
            c.project_inputs(self.db,self.home,"next")

    def test_cross_tool_preference(self):
        for name,tool,model in [("first","codex","gpt-5.4"),("second","codex","gpt-5.3-codex"),
                                ("third","workbuddy","deepseek-v4.1-flash")]:
            c.members.register(self.db,name,tool,model)
        self.task.authors=["first"]
        self.task.reviewers=["second","third"]
        self.assertEqual(self.plan()["reviewer"]["name"],"third")
        self.task.reviewers=["second"]
        self.assertEqual(self.plan()["reviewer"]["name"],"second")

    def test_board_preview_and_commit(self):
        import monitor
        payload=dict(action="team_preview",id="board",goal="Count",authors=["writer"],
                     reviewers=["critic"],after=[],inputs=[],must=["total"])
        preview=monitor.apply_action(self.home,payload)
        self.assertEqual(self.db.execute("SELECT count(*) FROM jobs").fetchone()[0],0)
        commit=dict(payload,action="team_create",confirmation=preview["confirmation"])
        with self.assertRaises(ValueError):
            monitor.apply_action(self.home,commit)
        commit["confirmed"]=True
        with self.assertRaises(ValueError):
            monitor.apply_action(self.home,dict(commit,goal="Altered"))
        with self.assertRaises(ValueError):
            monitor.apply_action(self.home,dict(commit,live=True))
        monitor.apply_action(self.home,commit)
        self.assertEqual(c.job(self.db,"board")["state"],"queued")
        self.assertEqual(c.budget.snapshot(self.db)["used"],0)
        with self.assertRaises(ValueError):
            monitor.apply_action(self.home,commit)

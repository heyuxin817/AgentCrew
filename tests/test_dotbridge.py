import json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace as NS

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"agent-crew/scripts"))
import agentcrew as c
import budget,chat,dotbridge,members,monitor,workbench

class DotBridgeTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.home=self.root/"local-checks"/"pilot"
        self.home.parent.mkdir()
        c.init(self.home,"standard",0)
        self.db=c.connect(self.home)
        self.addCleanup(self.db.close)
        self.holder={"root":str(self.root),"agent":"Dot","busy":True}
        self.lock=patch.object(dotbridge.guard,"_read_handoff_holder",return_value=self.holder)
        self.lock.start();self.addCleanup(self.lock.stop)
        members.register(self.db,"mock-a","mock","m")
    def test_join_and_real_provenance_fixture(self):
        chat.post(self.db,"Old broadcast",channel="room",recipient="all")
        self.assertTrue(dotbridge.join(self.home)["joined"])
        self.assertFalse(dotbridge.join(self.home)["joined"])
        self.assertEqual(dotbridge.inbox(self.home)["messages"],[])
        result=dotbridge.announce(self.home,"Local bridge fixture only")
        self.assertEqual(result["message"]["sender"],"dot")
        rows=chat.read(self.db,channel="room",limit=5)
        dotbridge.annotate(self.db,rows)
        self.assertEqual(rows[-1]["dot_receipt"]["provenance"],"connected-dot-session/local-bridge")
        self.assertEqual(dotbridge.status(self.db)["online"],"unknown")
        self.assertEqual(budget.snapshot(self.db)["used"],0)
    def test_pending_room_only_exact_reply_and_replay(self):
        dotbridge.join(self.home)
        chat.post(self.db,"Other recipient",channel="room",recipient="mock-a")
        chat.post(self.db,"Different channel @Dot",channel="handoff")
        targeted=chat.post(self.db,"@Dot inspect this discussion",channel="room")
        everyone=chat.post(self.db,"@all team question",channel="room")
        reqs=dotbridge.inbox(self.home)["messages"]
        self.assertEqual([r["seq"] for r in reqs],[targeted["seq"],everyone["seq"]])
        self.assertTrue(targeted["dot_pending"])
        got=dotbridge.reply(self.home,targeted["seq"],"Local reply test")
        self.assertEqual(got["message"]["reply_to"],targeted["seq"])
        self.assertEqual([r["seq"] for r in dotbridge.inbox(self.home)["messages"]],[everyone["seq"]])
        with self.assertRaises(ValueError):dotbridge.reply(self.home,targeted["seq"],"duplicate")
        with self.assertRaises(ValueError):dotbridge.reply(self.home,99999,"unknown")
        self.assertEqual(budget.snapshot(self.db)["used"],0)
    def test_no_model_launch_and_no_dot_job(self):
        dotbridge.join(self.home)
        with (
            patch.object(monitor.crew,"discover") as discover,
            patch.object(monitor.crew.subprocess,"run") as launch,
            patch.object(monitor,"reserve_chat") as reserve,
        ):
            msg=monitor.apply_action(self.home,{"action":"chat_post","text":"@Dot hello","channel":"room","ask_ai":True})
            discover.assert_not_called();launch.assert_not_called();reserve.assert_not_called()
        with self.assertRaises(ValueError):
            chat.dispatch_mentions(self.db,msg["seq"])
        self.assertEqual(self.db.execute("SELECT count(*) FROM jobs").fetchone()[0],0)
        with self.assertRaises(ValueError):
            c.add(self.db,NS(id="not-local",member="dot",goal="Do work",after=[],contains="",json_object=False,pool=None,peer=None,peer_member=None))
        self.assertEqual(budget.snapshot(self.db)["used"],0)
    def test_impersonation_rejected_and_scope_verification(self):
        dotbridge.join(self.home)
        for sender in ("dot","Dot","DOT"):
            with self.assertRaises(ValueError):chat.post(self.db,"fake",sender=sender,channel="room")
        with self.assertRaises(ValueError):members.register(self.db,"imposter","mock","m",title="Dot")
        with self.assertRaises(ValueError):members.register(self.db,"another","dot","personal-dot")
        with self.assertRaises(ValueError):members.update(self.db,"dot",tool="codex",model="m")
        self.holder["busy"]=False
        with self.assertRaises(ValueError):dotbridge.announce(self.home,"must fail")
        self.assertEqual(self.db.execute("SELECT count(*) FROM dot_receipts").fetchone()[0],0)
    def test_snapshot_and_workbench_external_only(self):
        dotbridge.join(self.home)
        chat.post(self.db,"@Dot pending",channel="room")
        with patch.object(c,"discover",return_value={}):
            snap=monitor.snapshot(self.home,interactive=True)
        self.assertEqual(snap["chat"]["dot"]["pending"],1)
        self.assertEqual(snap["chat"]["dot"]["online"],"unknown")
        self.assertTrue(any(m["tool"]=="dot" for m in snap["members"]))
        spec={"version":1,"name":"test","roles":[{"id":"lead","responsibility":"lead","tool":"dot","model":"personal-dot","skills":[]}],
              "steps":[{"id":"job","role":"lead","goal":"test","after":[],"acceptance":["test"]}]}
        out=workbench.preview_manifest(self.home,spec)
        self.assertFalse(out["ready_to_create"])
        self.assertTrue(any(x["kind"]=="dot_external_chat_only" for x in out["pending"]))

if __name__=="__main__":unittest.main()

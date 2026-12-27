import sys, unittest, tempfile, json, subprocess, shutil
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]/"agent-crew/scripts"
sys.path.insert(0,str(ROOT))
import monitor
import agentcrew as c

class ModelPicker(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"),"Node required")
    def test_all_models_search(self):
        src=(ROOT/"monitor.html").read_text("utf8")
        js=src[src.index("const MODEL_PRETTY="):src.index("function memberLabel(")]
        js+=src[src.index("function buildPickCandidates()"):src.index("function renderPickList()")]
        js+="""
const who=k=>k;
const data={catalog:{workbuddy:Array.from({length:24},(_,i)=>'test-'+i).concat(['test-1','hy4.1-flash-paid']),codex:['test-1']}};
const all=buildPickCandidates(),assert=require('assert');
assert.equal(filterCandidates(all,'workbuddy','').length,25);
assert.equal(filterCandidates(all,'workbuddy','TEST-23')[0].model,'test-23');
assert.equal(filterCandidates(all,'workbuddy','paid').length,1);
assert.equal(filterCandidates(all,'codex','').length,1);
data.catalog={};assert.equal(filterCandidates(buildPickCandidates(),'workbuddy','').length,0);
"""
        subprocess.run(["node","-e",js],check=True)

    def test_new_member(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp).resolve()
            c.init(home,"standard",0)
            (home/"room-policy.json").write_text('{"billing":"included-only","wb_confirm_once":true}')
            with patch.object(monitor.subprocess,"run") as launch:
                added=monitor.apply_action(home,dict(action="member_add",tool="workbuddy",model="new-4.5",title="review"))
                member=next(x for x in added["members"] if x["name"]==added["added"])
                args=(home,member,"hi",[],{"workbuddy":{"path":"fake"}})
                self.assertIsInstance(monitor._chat_reply_for_member(*args),monitor._Notice)
                launch.assert_not_called()
                with patch.object(c.options,"models",return_value=["new-4.5"]):
                    launch.return_value=subprocess.CompletedProcess([],0,b'{"result":"test"}')
                    self.assertEqual(monitor._chat_reply_for_member(*args,allow_points=True),"test")
                    self.assertIn("new-4.5",launch.call_args.args[0])
                with patch.object(c.options,"models",return_value=[]):
                    self.assertIsInstance(monitor._chat_reply_for_member(*args,allow_points=True),monitor._Notice)
                    self.assertEqual(launch.call_count,1)

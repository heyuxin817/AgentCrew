import unittest
from pathlib import Path
from types import SimpleNamespace as NS
import sys,tempfile,sqlite3
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"agent-crew/scripts"))
import agentcrew as c
import monitor,flows,teams

class Flow(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        c.init(self.home,'standard',0)
        self.db=c.connect(self.home)
        self.addCleanup(self.db.close)

    def test_no_reply_when_zero(self):
        for tool,model in [('antigravity','gemini-a'),('codex','cx'),('workbuddy','hy4.1-flash')]:
            with patch('monitor.subprocess.run') as launch,patch.object(c.guard,'codex_quota'),patch.object(c.options,'models',return_value=[model]),patch.object(c.options,'quota'):
                with self.assertRaisesRegex(ValueError,'Launch cap'):
                    monitor._chat_reply_for_member(self.home,dict(name='a',tool=tool,model=model),'hello',[],{tool:{'path':'test'}},True)
                launch.assert_not_called()

    def test_last_slot_shared(self):
        c.budget.configure(self.db,total=1)
        monitor.reserve_chat(self.home,{'name':'alice'})
        with self.assertRaises(ValueError):
            c.budget.reserve(self.db,'task')

    def test_flow(self):
        for name in flows.TEMPLATES:
            a=NS(template=name,prefix=name,brief='example',roles=None,create=False)
            plan=flows.plan(c,self.db,a)
            self.assertEqual(len(plan['steps'][-1]['after']),2)
            self.assertFalse(self.db.execute('select 1 from jobs where id=?',(name+'-1',)).fetchone())
            teams.apply_preset(self.db,name,replace=True)
            a.create=True
            flows.plan(c,self.db,a)
            with self.assertRaises((ValueError,sqlite3.Error)):
                flows.plan(c,self.db,a)
        self.assertEqual(self.db.execute('select count(*) from jobs').fetchone()[0],12)


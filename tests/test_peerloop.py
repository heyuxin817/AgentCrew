import sys
from pathlib import Path
import unittest
import tempfile
from types import SimpleNamespace as NS

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'agent-crew/scripts'))
import agentcrew as c
import peerloop


class PeerLoop(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        c.init(self.home,'standard',0)
        self.db=c.connect(self.home)
        self.addCleanup(self.db.close)
        for name in ['writer','critic']:
            c.members.register(self.db,name,'mock',name)
        c.add(self.db,NS(id='draft',member='writer',peer_member='critic',peer=None,goal='[bad]',pool=None,contains='',json_object=False,after=[]))
        self.args=NS(id='draft',must=['total'],limit=4,reworks=1,live=False,points_reviews=0)

    def test_rework(self):
        result=peerloop.run(c,self.db,self.home,self.args)
        self.assertEqual(result['state'],'accepted')
        self.assertEqual(result['launches'],4)
        self.assertEqual(c.job(self.db,'draft')['retries'],1)
        self.assertEqual(c.budget.snapshot(self.db)['used'],0)

    def test_stop(self):
        self.args.reworks=0
        with self.assertRaisesRegex(ValueError,'rework limit'):
            peerloop.run(c,self.db,self.home,self.args)
        self.assertEqual(c.job(self.db,'draft')['state'],'failed')

    def test_no_live_escalation(self):
        self.args.live=True
        with self.assertRaises(ValueError):
            peerloop.run(c,self.db,self.home,self.args)
        self.assertEqual(c.job(self.db,'draft')['turn'],0)


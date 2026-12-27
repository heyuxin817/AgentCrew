import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"agent-crew/scripts"))
import peerloop

class TextProviders(unittest.TestCase):
    def test_project_candidates(self):
        writer=dict(name="db",tool="doubao",model="doubao-work-cli")
        critic=dict(name="review",tool="muse",model="muse-web")
        self.assertTrue(peerloop.pair_ok(writer,critic))
        self.assertTrue(peerloop.pair_ok(critic,writer))
        self.assertFalse(peerloop.pair_ok(writer,dict(writer,name="old",model="doubao-web")))
        self.assertFalse(peerloop.supported(dict(critic,model="unknown")))

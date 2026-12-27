import sys,unittest
from pathlib import Path
from unittest.mock import Mock, patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"agent-crew/scripts"))
import cdp


class Verify(unittest.TestCase):
    def test_continue_same_request(self):
        client=Mock()
        client.eval_js.side_effect=[True,True,False]
        updates=[]
        with patch.object(cdp.time,"sleep"):
            self.assertTrue(cdp.wait_verification(client,"tab",updates.append,sent=True))
        self.assertIn("原消息",updates[-1])
        client.call.assert_not_called()

    def test_timeout_no_resend(self):
        client=Mock()
        client.eval_js.return_value=True
        with patch.object(cdp.time,"monotonic",side_effect=[0,181]):
            with self.assertRaisesRegex(TimeoutError,"未重发"):
                cdp.wait_verification(client,"tab",None,sent=True)
        client.call.assert_not_called()

    def test_active_window_reuse(self):
        active=dict(port=5000,ws_path="/test")
        with patch.object(cdp,"_active_profile_devtools",return_value=active),patch.object(cdp,"open_login_window") as launch,patch.object(cdp,"WebSocketCDP") as conn:
            self.assertTrue(cdp.doubao_session("ignored","profile")[1])
            conn.assert_called_once_with(5000,"/test")
            launch.assert_not_called()

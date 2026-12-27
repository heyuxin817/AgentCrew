import sys,time,unittest
from pathlib import Path
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"agent-crew/scripts"))
import cdp

class MuseSideTests(unittest.TestCase):
    def test_click_new_side_chat_once_then_confirm_stable_empty(self):
        d=Mock()
        d.eval_js.side_effect=[True,False,True,False,True,True]
        with patch.object(cdp.time,"sleep"):
            cdp.open_muse_side_room(d,"tab",time.monotonic()+30)
        clicked=[a for a in d.eval_js.call_args_list if a.args[1]==cdp.MUSE_NEW_SIDE_JS]
        self.assertEqual(len(clicked),2) # first no match, second clicked exactly once
        self.assertEqual(d.eval_js.call_args_list[-1].args[1],cdp.MUSE_EMPTY_SIDE_JS)

    def test_old_thread_never_becomes_sendable(self):
        d=Mock()
        d.eval_js.side_effect=[True,True]+[False]*18
        with patch.object(cdp.time,"sleep"):
            with self.assertRaisesRegex(ValueError,"空白"):
                cdp.open_muse_side_room(d,"tab",time.monotonic()+30)
        d.call.assert_not_called()

    def test_submit_only_after_exact_scoped_button_and_returned_user_message(self):
        d=Mock()
        d.eval_js.side_effect=[{"x":10,"y":20},False,True]
        reserve=Mock()
        with patch.object(cdp.time,"sleep"):
            cdp.submit_muse_side_room(d,"tab","原文",time.monotonic()+30,reserve)
        reserve.assert_called_once()
        self.assertEqual([x.args[1]["type"] for x in d.call.call_args_list],["mousePressed","mouseReleased"])

    def test_missing_exact_send_button_does_not_reserve_or_click(self):
        d=Mock();d.eval_js.return_value=None
        reserve=Mock()
        with self.assertRaisesRegex(ValueError,"未提交"):
            cdp.submit_muse_side_room(d,"tab","原文",time.monotonic()+30,reserve)
        reserve.assert_not_called()
        d.call.assert_not_called()

    def test_unverified_submission_never_retries_mouse(self):
        d=Mock();d.eval_js.side_effect=[{"x":10,"y":20}]+[False]*12
        reserve=Mock()
        with patch.object(cdp.time,"sleep"):
            with self.assertRaisesRegex(TimeoutError,"未重发"):
                cdp.submit_muse_side_room(d,"tab","原文",time.monotonic()+30,reserve)
        self.assertEqual(d.call.call_count,2)
        reserve.assert_called_once()

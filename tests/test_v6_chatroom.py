import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent-crew/scripts"))
import agentcrew as crew
import chat
import members
import monitor


class TestV6Chatroom(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        crew.init(self.home, "standard", 0)
        self.db = crew.connect(self.home)
        self.addCleanup(self.db.close)

    def _cli(self, *args):
        cmd = [
            sys.executable,
            "-I",
            "-B",
            crew.__file__,
            "--home",
            str(self.home),
            *args,
        ]
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30)

    def test_multi_tool_chatroom_mentions_isolation_and_dispatch(self):
        # Put models from multiple Agent tools into the same chatroom via dashboard & CLI
        monitor.apply_action(
            self.home,
            {
                "action": "member_add",
                "name": "ag_lead",
                "tool": "antigravity",
                "model": "gemini-4-neon-low",
                "role": "策划",
            },
        )
        monitor.apply_action(
            self.home,
            {
                "action": "member_add",
                "name": "cx_dev",
                "tool": "codex",
                "model": "gpt-5.4",
                "role": "编码",
            },
        )
        monitor.apply_action(
            self.home,
            {
                "action": "member_add",
                "name": "wb_qa",
                "tool": "workbuddy",
                "model": "hy4.1-flash",
                "role": "审校",
            },
        )
        self.assertEqual(
            self._cli("member", "db_helper", "doubao", "doubao-web", "--role", "文案").returncode,
            0,
        )

        # 1. @所有人 broadcasts to every member
        m_all = monitor.apply_action(
            self.home,
            {
                "action": "chat_post",
                "channel": "project",
                "sender": "supervisor",
                "text": "@所有人 今天 0.6.0 同步对齐目标",
            },
        )
        self.assertEqual(m_all["recipient"], "all")
        self.assertEqual(
            set(m_all["resolved_targets"]), {"ag_lead", "cx_dev", "wb_qa", "db_helper"}
        )

        # 2. @single_member targets ONLY that member
        m_one = monitor.apply_action(
            self.home,
            {
                "action": "chat_post",
                "channel": "project",
                "sender": "supervisor",
                "text": "@wb_qa 请单独核查积分授权边界",
                "queue_tasks": True,
            },
        )
        self.assertEqual(m_one["recipient"], "wb_qa")
        self.assertEqual(m_one["resolved_targets"], ["wb_qa"])
        self.assertEqual(len(m_one["dispatched"]["queued"]), 1)
        self.assertEqual(m_one["dispatched"]["queued"][0]["member"], "wb_qa")

        # 3. Verify member prompt delivery isolation:
        #    ag_lead receives @所有人, does NOT receive @wb_qa private directive!
        #    wb_qa receives BOTH @所有人 and @wb_qa!
        crew.add(
            self.db,
            NS(
                id="t-ag",
                member="ag_lead",
                peer_member=None,
                pool=None,
                peer=None,
                goal="plan",
                contains="",
                json_object=False,
                after=[],
            ),
        )
        p_ag = crew.prompt_for(self.db, self.home, crew.job(self.db, "t-ag"), False)
        p_wb = crew.prompt_for(
            self.db, self.home, crew.job(self.db, m_one["dispatched"]["queued"][0]["id"]), False
        )
        self.assertIn("今天 0.6.0 同步对齐目标", p_ag)
        self.assertNotIn("请单独核查积分授权边界", p_ag)
        self.assertIn("今天 0.6.0 同步对齐目标", p_wb)
        self.assertIn("请单独核查积分授权边界", p_wb)

        # 4. CLI `chat dispatch` on @所有人 queues tasks for all 4 members cleanly
        r_disp = self._cli("chat", "dispatch", str(m_all["seq"]))
        self.assertEqual(r_disp.returncode, 0, r_disp.stdout + r_disp.stderr)
        disp = json.loads(r_disp.stdout)
        self.assertEqual(len(disp["queued"]), 4)

        # 5. Multi-mention @ag_lead @db_helper resolves to both
        m_two = chat.post(self.db, "@ag_lead @db_helper 一起出宣传文案", channel="project")
        self.assertEqual(m_two["recipient"], "ag_lead,db_helper")
        self.assertEqual(m_two["resolved_targets"], ["ag_lead", "db_helper"])

        # 6. One-click add without inventing lowercase name + @Friendly-Name mention + live mock reply
        added = monitor.apply_action(
            self.home,
            {
                "action": "member_add",
                "tool": "mock",
                "model": "demo-bot",
                "title": "小助",
            },
        )
        auto_id = added["added"]
        self.assertTrue(auto_id.startswith("mock_"))
        m_live = monitor.apply_action(
            self.home,
            {
                "action": "chat_post",
                "channel": "room",
                "sender": "supervisor",
                "text": "@小助 报个到",
                "ask_ai": True,
            },
        )
        self.assertEqual(m_live["resolved_targets"], [auto_id])
        import time
        for _ in range(20):
            msgs = chat.read(self.db, channel="room")
            if any(x["sender"] == auto_id for x in msgs):
                break
            time.sleep(0.05)
        self.assertTrue(any(x["sender"] == auto_id and "小助" in x["body"] for x in chat.read(self.db, channel="room")))


if __name__ == "__main__":
    unittest.main()

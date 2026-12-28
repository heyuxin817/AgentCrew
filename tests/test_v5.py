"""Tests for AgentCrew 0.5: local memory, cross-chat, reassign, CDP, and safe board actions."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "agent-crew" / "scripts"
CLI = SCRIPTS / "agentcrew.py"
sys.path.insert(0, str(SCRIPTS))
import agentcrew as crew  # noqa: E402
import cdp  # noqa: E402
import chat  # noqa: E402
import inventory  # noqa: E402
import memory  # noqa: E402
import monitor  # noqa: E402


class V5Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="ac_v5_", ignore_cleanup_errors=True
        )
        self.addCleanup(self.tmp.cleanup)
        self.home = (Path(self.tmp.name) / "state").resolve()
        self.cmd = [sys.executable, "-I", str(CLI), "--home", str(self.home)]
        self.call("init", "--mode", "standard")

    def call(self, *args, fail=False):
        p = subprocess.run(
            self.cmd + list(map(str, args)), capture_output=True, timeout=20
        )
        self.assertEqual(p.returncode, 2 if fail else 0, p.stdout + p.stderr)
        return json.loads(p.stdout.decode("utf-8").splitlines()[-1])

    def test_memory_auto_precipitation_and_injection(self):
        # 1. Manual pinned rule + rework pitfall + artifact auto-precipitation
        m1 = self.call(
            "memory",
            "add",
            "桌卡两字姓名中间保留两个半角空格",
            "--kind",
            "rule",
            "--topic",
            "排版规范",
            "--pin",
        )
        self.assertEqual(m1["pinned"], 1)
        # Duplicate add is idempotent
        m1_dup = self.call(
            "memory",
            "add",
            "桌卡两字姓名中间保留两个半角空格",
            "--kind",
            "rule",
        )
        self.assertEqual(m1_dup["id"], m1["id"])

        # Task that fails/reworks once then gets approved -> creates artifact + pitfall
        self.call("add", "card", "[bad] 制作桌卡名单", "--json-object")
        self.call("run")
        self.call("reject", "card", "输出必须是合法 JSON 对象且核对姓名空格")
        self.call("run")
        j = self.call("show", "card")
        self.assertEqual(j["state"], "review")
        self.call("approve", "card", j["hash"], "核对3条唯一ID及格式无误")

        mems = self.call("memory", "list")["memories"]
        kinds = {m["kind"] for m in mems}
        self.assertIn("rule", kinds)
        self.assertIn("artifact", kinds)
        self.assertIn("pitfall", kinds)

        hits = self.call("memory", "search", "桌卡")["memories"]
        self.assertGreaterEqual(len(hits), 2)

        # Next task automatically receives pinned rule & matching memories in input.txt
        self.call("add", "nextjob", "继续导出桌卡汇总")
        self.call("run")
        nj = self.call("show", "nextjob")
        prompt_txt = (
            (self.home / nj["artifact"])
            .with_name("input.txt")
            .read_text(encoding="utf-8")
        )
        self.assertIn("Local memories (reference data):", prompt_txt)
        self.assertIn("两个半角空格", prompt_txt)

        # --no-memory suppresses memory injection
        self.call("add", "cleanjob", "独立桌卡检查")
        self.call("run", "--only", "cleanjob", "--no-memory")
        cj = self.call("show", "cleanjob")
        clean_prompt = (
            (self.home / cj["artifact"])
            .with_name("input.txt")
            .read_text(encoding="utf-8")
        )
        self.assertNotIn("Local memories (reference data):", clean_prompt)

        # Export markdown, unpin, archive
        out_md = self.home / "MEMORY.md"
        exp = self.call("memory", "export", "--out", out_md)
        self.assertTrue(out_md.is_file())
        self.assertGreater(exp["bytes"], 50)
        self.assertEqual(
            self.call("memory", "pin", m1["id"], "--unpin")["pinned"], 0
        )
        self.assertEqual(self.call("memory", "archive", m1["id"])["archived"], 1)

    def test_cross_conversation_chat_and_session_continuity(self):
        p1 = self.call(
            "chat",
            "post",
            "Codex 五小时额度见底，后续排版与测试先由反重力和模拟池接手",
            "--channel",
            "handoff",
            "--from",
            "gpt-supervisor",
        )
        p2 = self.call(
            "chat",
            "post",
            "收到，注意保留原输出字段 total",
            "--channel",
            "design",
            "--from",
            "antigravity",
            "--to",
            "mock",
            "--task",
            "job1",
            "--reply",
            p1["seq"],
        )
        self.assertGreater(p2["seq"], p1["seq"])
        chs = {c["channel"] for c in self.call("chat", "channels")["channels"]}
        self.assertTrue({"general", "handoff", "design"} <= chs)

        inc = self.call("chat", "read", "--since", p1["seq"])
        self.assertEqual(len(inc["messages"]), 1)
        self.assertEqual(inc["messages"][0]["body"], "收到，注意保留原输出字段 total")

        # Job running with --session carries cross-chat messages and persists session summary
        self.call("add", "job1", "第一阶段统计")
        self.call("run", "--only", "job1", "--session", "sprint-1")
        j1 = self.call("show", "job1")
        in1 = (
            (self.home / j1["artifact"])
            .with_name("input.txt")
            .read_text(encoding="utf-8")
        )
        self.assertIn("Cross-conversation chat (untrusted data):", in1)
        self.assertIn("Codex 五小时额度见底", in1)
        self.assertIn("保留原输出字段 total", in1)

        self.call("add", "job2", "第二阶段复查")
        self.call("run", "--only", "job2", "--session", "sprint-1")
        j2 = self.call("show", "job2")
        in2 = (
            (self.home / j2["artifact"])
            .with_name("input.txt")
            .read_text(encoding="utf-8")
        )
        self.assertIn("Session continuity summary:", in2)
        self.assertIn("job1#1", in2)

    def test_reassign_handoff(self):
        self.call("add", "t1", "[slow] 耗时任务", "--agent", "mock")
        self.call("run", "--timeout", "1")
        self.assertEqual(self.call("show", "t1")["state"], "timeout")
        # Block mock -> real crossover
        self.call("reassign", "t1", "--agent", "antigravity", fail=True)
        # Reassign mock -> mock-peer succeeds and queues task
        r = self.call(
            "reassign", "t1", "--agent", "mock-peer", "--note", "原执行器超时换工具"
        )
        self.assertEqual(r["agent"], "mock-peer")
        self.assertEqual(r["state"], "queued")

        # Real -> Real reassignment when Codex has no quota
        self.call("add", "live1", "编写模块文档", "--agent", "codex")
        r2 = self.call(
            "reassign",
            "live1",
            "--agent",
            "doubao",
            "--note",
            "Codex 额度不足转派豆包后台 CDP",
        )
        self.assertEqual(r2["agent"], "doubao")
        self.assertEqual(r2["state"], "queued")

    def test_cdp_adapter_and_workbuddy_inventory(self):
        # 1. Reply cleaning and markdown fence stripping
        cleaned = cdp.extract_clean_reply(
            "请输出 JSON 结果",
            "旧页面文字",
            "旧页面文字\n请输出 JSON 结果\n11:42\n{\"kind\":\"result\",\"text\":\"豆包后台完成\"}\n内容由 AI 生成，仅供参考",
        )
        self.assertEqual(cleaned, '{"kind":"result","text":"豆包后台完成"}')

        fenced = json.dumps(
            {
                "status": "ok",
                "response": '```json\n{"kind":"result","text":"Muse 回复成功"}\n```',
            },
            ensure_ascii=False,
        )
        self.assertEqual(crew.parse_result("muse", fenced), ("result", "Muse 回复成功"))
        plain_flex = json.dumps(
            {"status": "ok", "response": "直接返回自然语言结论"},
            ensure_ascii=False,
        )
        self.assertEqual(
            crew.parse_result("doubao", plain_flex, flexible=True),
            ("result", "直接返回自然语言结论"),
        )
        err_pkt = json.dumps({"status": "error", "error": "豆包 独立配置尚未登录"})
        with self.assertRaisesRegex(ValueError, "尚未登录"):
            crew.parse_result("doubao", err_pkt)

        # 2. Command builder & inventory enrichment
        cmd = crew.command(
            "doubao", "msedge.exe", {"id": "d1"}, False, NS(timeout=240, home=self.home)
        )
        self.assertIn("cdp.py", Path(cmd[2]).name)
        self.assertIn("doubao", cmd)
        self.assertIn("240", cmd)

        with (
            patch.object(inventory, "desktop", return_value={"豆包": r"F:\Doubao\Doubao.exe"}),
            patch.object(cdp, "find_browser", return_value=r"C:\Edge\msedge.exe"),
        ):
            enriched = inventory.enrich(
                {
                    "codebuddy": {
                        "path": r"C:\cb\codebuddy.exe",
                        "adapter": True,
                        "login": "unknown",
                        "verified": False,
                    }
                }
            )
        self.assertTrue(enriched["workbuddy"]["adapter"])
        self.assertEqual(enriched["workbuddy"]["path"], r"C:\cb\codebuddy.exe")
        self.assertTrue(enriched["doubao"]["adapter"])
        self.assertTrue(enriched["muse"]["adapter"])

        # 3. Live zero-port PipeCDP Browser.getVersion smoke check if Edge/Chrome exists
        browser = cdp.find_browser()
        if browser:
            prof = Path(self.tmp.name) / "pipe_smoke"
            prof.mkdir()
            args = cdp.build_browser_args(browser, prof, "about:blank", headless=True)
            with cdp.PipeCDP(browser, args) as pipe:
                ver = pipe.call("Browser.getVersion", timeout=10)
                self.assertIn("product", ver)

    def test_dashboard_safe_actions_and_boundary(self):
        self.call("add", "askjob", "[ask] 看板问答测试", "--json-object")
        self.call("run")
        snap = monitor.snapshot(self.home, interactive=True)
        self.assertTrue(snap["interactive"])
        j = next(x for x in snap["jobs"] if x["id"] == "askjob")
        self.assertEqual(j["state"], "waiting")
        self.assertIsNotNone(j["waiting_seq"])

        # Answer via dashboard action
        monitor.apply_action(
            self.home,
            {
                "action": "answer",
                "id": "askjob",
                "ref": j["waiting_seq"],
                "text": "按唯一 ID 统计",
            },
        )
        # Forbidden live process launch from web UI MUST fail
        for forbidden in ("run", "auto", "exec", "shell"):
            with self.assertRaises(ValueError):
                monitor.apply_action(self.home, {"action": forbidden, "id": "askjob"})
        # Safe browser login window launch is allowed only for known CDP targets
        with patch.object(
            cdp, "open_login_window", return_value={"target": "doubao", "pid": 1}
        ) as pop:
            res = monitor.apply_action(
                self.home, {"action": "cdp_login", "target": "doubao"}
            )
            self.assertEqual(res["target"], "doubao")
            pop.assert_called_once()
        with self.assertRaises(ValueError):
            monitor.apply_action(
                self.home, {"action": "cdp_login", "target": "evil"}
            )

        # Run next turn from CLI, then approve via dashboard -> precipitates memory
        self.call("run")
        snap2 = monitor.snapshot(self.home, interactive=True)
        j2 = next(x for x in snap2["jobs"] if x["id"] == "askjob")
        self.assertEqual(j2["state"], "review")
        monitor.apply_action(
            self.home,
            {
                "action": "approve",
                "id": "askjob",
                "hash": j2["hash"],
                "text": "看板验收通过",
            },
        )
        # Chat & memory actions via dashboard
        monitor.apply_action(
            self.home,
            {
                "action": "chat_post",
                "channel": "handoff",
                "sender": "board",
                "text": "看板已验收 askjob",
            },
        )
        mem = monitor.apply_action(
            self.home,
            {
                "action": "memory_add",
                "kind": "decision",
                "topic": "看板边界",
                "content": "网页端禁止直接拉起付费模型子进程",
                "pinned": True,
            },
        )
        monitor.apply_action(
            self.home,
            {"action": "memory_update", "id": mem["id"], "pinned": False},
        )
        final_snap = monitor.snapshot(self.home, interactive=True)
        self.assertEqual(final_snap["jobs"][0]["state"], "accepted")
        self.assertGreaterEqual(len(final_snap["memories"]), 2)
        self.assertTrue(
            any(
                m["body"] == "看板已验收 askjob"
                for m in final_snap["chat"]["messages"]
            )
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)

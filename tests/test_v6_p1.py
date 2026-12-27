import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent-crew/scripts"))
import agentcrew as crew
import members


class TestV6P1(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home = self.base / "proj1"
        crew.init(self.home, "standard", 2)
        self.db = crew.connect(self.home)
        self.addCleanup(self.db.close)

    def _cli(self, *args, home=None):
        cmd = [
            sys.executable,
            "-I",
            "-B",
            crew.__file__,
            "--home",
            str(home or self.home),
            *args,
        ]
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30)

    def test_team_presets_apply_save_separation_and_member_lifecycle(self):
        presets_dir = self.base / "presets"

        # Built-in templates include video, design, dev
        r_tpl = self._cli("team", "templates", "--presets-dir", str(presets_dir))
        self.assertEqual(r_tpl.returncode, 0, r_tpl.stdout + r_tpl.stderr)
        ids = {p["id"] for p in json.loads(r_tpl.stdout)["presets"]}
        self.assertTrue({"video", "design", "dev"} <= ids)

        # Apply built-in video preset with a custom tool:model override
        r_apply = self._cli(
            "team", "apply", "video",
            "--override", "director=antigravity:gemini-4-hydrogen-low",
            "--presets-dir", str(presets_dir),
        )
        self.assertEqual(r_apply.returncode, 0, r_apply.stdout + r_apply.stderr)
        applied = json.loads(r_apply.stdout)
        self.assertEqual(set(applied["created"]), {"director", "visual", "reviewer"})

        # Add private member memory that must NEVER leak into saved team preset
        members.add_memory(
            self.db,
            "director",
            "PRIVATE_MEMORY_DO_NOT_EXPORT_12345",
            kind="fact",
            pinned=True,
        )

        # Save custom preset to separate directory
        r_save = self._cli(
            "team", "save", "my-video",
            "--title", "定制视频团队",
            "--description", "仅保存角色与职责",
            "--presets-dir", str(presets_dir),
        )
        self.assertEqual(r_save.returncode, 0, r_save.stdout + r_save.stderr)
        saved_info = json.loads(r_save.stdout)
        preset_text = Path(saved_info["path"]).read_text(encoding="utf-8")
        self.assertIn("director", preset_text)
        self.assertNotIn("PRIVATE_MEMORY_DO_NOT_EXPORT_12345", preset_text)

        # Apply saved preset into a second clean project
        home2 = self.base / "proj2"
        crew.init(home2, "standard", 0)
        r_apply2 = self._cli(
            "team", "apply", "my-video", "--presets-dir", str(presets_dir), home=home2
        )
        self.assertEqual(r_apply2.returncode, 0, r_apply2.stdout + r_apply2.stderr)
        m2 = {m["name"]: m for m in json.loads(r_apply2.stdout)["members"]}
        self.assertEqual(m2["director"]["tool"], "antigravity")
        self.assertEqual(m2["director"]["model"], "gemini-4-hydrogen-low")
        self.assertEqual(m2["director"]["memory_count"], 0)

        # Member update & prompt role profile injection
        r_upd = self._cli(
            "member-update", "visual",
            "--role", "高级动效视觉",
            "--instructions", "严格保持三色品牌规范",
        )
        self.assertEqual(r_upd.returncode, 0, r_upd.stdout + r_upd.stderr)
        crew.add(
            self.db,
            NS(
                id="v1",
                member="visual",
                peer_member=None,
                pool=None,
                peer=None,
                goal="design opener",
                contains="",
                json_object=False,
                after=[],
            ),
        )
        prompt = crew.prompt_for(self.db, self.home, crew.job(self.db, "v1"), False)
        self.assertIn("Role profile:", prompt)
        self.assertIn("严格保持三色品牌规范", prompt)

        # Cannot remove member with unfinished task; succeeds after cancel
        r_rm_fail = self._cli("member-remove", "visual")
        self.assertNotEqual(r_rm_fail.returncode, 0)
        self.assertEqual(self._cli("cancel", "v1").returncode, 0)
        r_rm_ok = self._cli("member-remove", "visual")
        self.assertEqual(r_rm_ok.returncode, 0, r_rm_ok.stdout + r_rm_ok.stderr)

        # Cannot delete built-in preset, can delete custom preset
        self.assertNotEqual(
            self._cli("team", "delete", "video", "--presets-dir", str(presets_dir)).returncode,
            0,
        )
        self.assertEqual(
            self._cli("team", "delete", "my-video", "--presets-dir", str(presets_dir)).returncode,
            0,
        )

    def test_shared_skill_registry_cross_tool_reuse_and_conflict_warning(self):
        shared_dir = self.base / "shared-skills"
        (shared_dir / "brand-guide").mkdir(parents=True)
        (shared_dir / "brand-guide" / "SKILL.md").write_text(
            "---\nname: brand-guide\ndescription: 共享品牌规范\n---\n使用青紫橙三色规范。\n",
            encoding="utf-8",
        )
        (shared_dir / "shared-qa").mkdir(parents=True)
        (shared_dir / "shared-qa" / "SKILL.md").write_text(
            "---\nname: shared-qa\ndescription: 跨工具统一验收清单\n---\n核对边界条件、哈希校验与零外链约束。\n",
            encoding="utf-8",
        )

        # Project-local override with the same name -> must trigger explicit conflict warning
        proj_skill = self.home / "skills" / "brand-guide"
        proj_skill.mkdir(parents=True)
        (proj_skill / "SKILL.md").write_text(
            "---\nname: brand-guide\ndescription: 项目私有覆盖版规范\n---\n本项目专用暗黑版式。\n",
            encoding="utf-8",
        )

        # Register shared root and scan
        r_add = self._cli("skills", "add-root", str(shared_dir), "--scope", "shared")
        self.assertEqual(r_add.returncode, 0, r_add.stdout + r_add.stderr)

        r_scan = self._cli("skills", "scan")
        self.assertEqual(r_scan.returncode, 0, r_scan.stdout + r_scan.stderr)
        scanned = json.loads(r_scan.stdout)
        by_name = {s["name"]: s for s in scanned["skills"]}
        self.assertEqual(by_name["brand-guide"]["scope"], "project")
        self.assertEqual(by_name["shared-qa"]["scope"], "shared")
        self.assertEqual(len(scanned["conflicts"]), 1)
        c = scanned["conflicts"][0]
        self.assertEqual(c["name"], "brand-guide")
        self.assertEqual(c["active_scope"], "project")
        self.assertEqual(c["shadowed_scope"], "shared")

        # Register two members on two DIFFERENT tools and assign the SAME shared skill
        members.register(self.db, "ag_writer", "antigravity", "gemini-4-hydrogen-low")
        members.register(self.db, "wb_checker", "workbuddy", "hy4.1-flash")

        self.assertEqual(
            self._cli("skills", "assign", "ag_writer", "shared-qa", "brand-guide").returncode,
            0,
        )
        self.assertEqual(
            self._cli("skills", "assign", "wb_checker", "shared-qa").returncode,
            0,
        )

        # Verify both different tools receive the exact same shared skill path & instructions
        crew.add(
            self.db,
            NS(
                id="t-ag",
                member="ag_writer",
                peer_member=None,
                pool=None,
                peer=None,
                goal="write module",
                contains="",
                json_object=False,
                after=[],
            ),
        )
        crew.add(
            self.db,
            NS(
                id="t-wb",
                member="wb_checker",
                peer_member=None,
                pool=None,
                peer=None,
                goal="check module",
                contains="",
                json_object=False,
                after=[],
            ),
        )
        p_ag = crew.prompt_for(self.db, self.home, crew.job(self.db, "t-ag"), False)
        p_wb = crew.prompt_for(self.db, self.home, crew.job(self.db, "t-wb"), False)
        shared_qa_path = json.dumps(str((shared_dir / "shared-qa" / "SKILL.md").resolve()), ensure_ascii=False)[1:-1]
        self.assertIn("跨工具统一验收清单", p_ag)
        self.assertIn("跨工具统一验收清单", p_wb)
        self.assertIn(shared_qa_path, p_ag)
        self.assertIn(shared_qa_path, p_wb)
        # Only ag_writer got brand-guide (project override)
        self.assertIn("项目私有覆盖版规范", p_ag)
        self.assertNotIn("项目私有覆盖版规范", p_wb)


if __name__ == "__main__":
    unittest.main()

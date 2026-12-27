import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent-crew/scripts"))
import agentcrew as c
import skills
import workbench

BASE = {
    "version": 1, "name": "graphic-design",
    "roles": [
        {"id": "lead", "responsibility": "Develop concept", "tool": "mock", "model": "lead", "skills": ["brand-style"]},
        {"id": "artist", "responsibility": "Design editable layout", "tool": "mock", "model": "artist", "skills": ["layout", "image-asset"]},
        {"id": "critic", "responsibility": "Review deliverable", "tool": "mock", "model": "critic", "skills": ["layout"]},
    ],
    "steps": [
        {"id": "brief", "role": "lead", "goal": "Confirm requirements", "after": [], "acceptance": ["Approved brief"]},
        {"id": "layout", "role": "artist", "goal": "Build editable layout", "after": ["brief"], "acceptance": ["Editable layered source"]},
        {"id": "copy", "role": "lead", "goal": "Draft copy", "after": ["brief"], "acceptance": ["Approved text"]},
        {"id": "review", "role": "critic", "goal": "Review both artifacts", "after": ["layout", "copy"], "acceptance": ["Correct size", "No missing fonts"]},
    ],
}
TOOLS = {"mock": {"lead", "artist", "critic"}}
SKILLS = {"brand-style", "layout", "image-asset"}

class WorkbenchPreviewTests(unittest.TestCase):
    def preview(self, spec, **kw):
        return workbench.preview_workbench(spec, registered_tools=TOOLS, available_skills=SKILLS, **kw)

    def test_design_and_video_and_order(self):
        a = self.preview(copy.deepcopy(BASE))
        self.assertTrue(a["ready_to_create"])
        self.assertFalse(a["live_ready"])
        self.assertEqual(a["live_launches"], 0)
        self.assertEqual(a["ordered_steps"][-1]["id"], "review")
        b = copy.deepcopy(BASE)
        b["name"] = "vibe-motion"
        b["steps"][1]["goal"] = "Produce a 15-second animation sample"
        self.assertTrue(self.preview(b)["ready_to_create"])

    def test_invalid_dags_and_extra_command(self):
        cases = (
            lambda x: x["steps"][0]["after"].append("review"),
            lambda x: x["steps"][0].update(role="missing"),
            lambda x: x["steps"][1].update(id="brief"),
            lambda x: x["steps"][1]["after"].append("missing"),
            lambda x: x["steps"][0].update(acceptance=[]),
            lambda x: x.update(command="not-allowed"),
            lambda x: x.update(version=True),
        )
        for mutate in cases:
            with self.subTest(mutate=mutate):
                spec = copy.deepcopy(BASE)
                mutate(spec)
                with self.assertRaises(ValueError):
                    self.preview(spec)

    def test_missing_model_skill_and_conflict(self):
        a = copy.deepcopy(BASE)
        a["roles"][0]["model"] = "unknown"
        self.assertFalse(self.preview(a)["ready_to_create"])
        b = copy.deepcopy(BASE)
        b["roles"][0]["skills"].append("unavailable")
        self.assertFalse(self.preview(b)["ready_to_create"])
        self.assertFalse(self.preview(BASE, skill_conflicts={"layout"})["ready_to_create"])

    def test_cli_readonly_existing_ledger_and_skill_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            home = root / "ledger"
            c.init(home, "standard", 0)
            db = c.connect(home)
            try:
                for idx, name in enumerate(sorted(SKILLS)):
                    f = root / "skills" / str(idx) / "SKILL.md"
                    f.parent.mkdir(parents=True)
                    f.write_text("---\nname: " + name + "\ndescription: Local test\n---\nFixture", encoding="utf-8")
                skills.add_root(db, root / "skills")
                skills.scan(db)
            finally:
                db.close()
            spec = root / "manifest.json"
            spec.write_text(json.dumps(BASE), encoding="utf8")
            ledger = home / "crew.sqlite"
            checksum = lambda: hashlib.sha256(ledger.read_bytes()).hexdigest()
            before = checksum()
            cmd = [sys.executable, "-I", "-B", c.__file__, "--home", str(home), "workbench-preview", str(spec)]
            r = subprocess.run(cmd, capture_output=True, timeout=30, check=True)
            obj = json.loads(r.stdout.decode("utf-8"))
            self.assertTrue(obj["ready_to_create"])
            self.assertEqual(obj["live_launches"], 0)
            self.assertEqual(checksum(), before)
            conflict = root / "skills" / "duplicate" / "SKILL.md"
            conflict.parent.mkdir()
            conflict.write_text("---\nname: layout\n---\nAnother fixture", encoding="utf8")
            before = checksum()
            obj = workbench.preview_existing_ledger(home, spec)
            self.assertFalse(obj["ready_to_create"])
            self.assertTrue(any(x["kind"] == "skill_conflict" for x in obj["pending"]))
            self.assertEqual(checksum(), before)

if __name__ == "__main__":
    unittest.main()

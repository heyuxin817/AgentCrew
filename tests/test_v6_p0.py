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


class TestV6P0(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        crew.init(self.home, "standard", 2)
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

    def test_member_ask_questions_answer_and_resume(self):
        members.register(self.db, "alice", "mock", "model-a")
        crew.add(
            self.db,
            NS(
                id="qtask",
                member="alice",
                peer_member=None,
                pool=None,
                peer=None,
                goal="[ask] clarify requirements",
                contains="",
                json_object=False,
                after=[],
            ),
        )
        # Turn 1: mock asks a question -> waiting
        r1 = self._cli("run", "--only", "qtask")
        self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
        j1 = crew.job(self.db, "qtask")
        self.assertEqual(j1["state"], "waiting")
        self.assertEqual(j1["turn"], 1)

        # Pending questions CLI lists it with ref and member
        rq = self._cli("questions")
        self.assertEqual(rq.returncode, 0, rq.stdout + rq.stderr)
        qs = json.loads(rq.stdout)["questions"]
        self.assertEqual(len(qs), 1)
        self.assertEqual(qs[0]["id"], "qtask")
        self.assertEqual(qs[0]["member"]["name"], "alice")
        ref = qs[0]["ref"]
        self.assertIsInstance(ref, int)

        # Supervisor answers -> queued
        ra = self._cli("answer", "qtask", str(ref), "Use compact JSON format")
        self.assertEqual(ra.returncode, 0, ra.stdout + ra.stderr)
        j2 = crew.job(self.db, "qtask")
        self.assertEqual(j2["state"], "queued")

        # Prompt for turn 2 includes paired Q&A history
        prompt = crew.prompt_for(self.db, self.home, j2, False)
        self.assertIn("Q&A history (newest first):", prompt)
        self.assertIn("Use compact JSON format", prompt)

        # Turn 2: resumes and finishes -> review
        r2 = self._cli("run", "--only", "qtask")
        self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
        j3 = crew.job(self.db, "qtask")
        self.assertEqual(j3["state"], "review")
        self.assertEqual(j3["turn"], 2)

    def test_workbuddy_resume_consent_only_after_answered_question(self):
        members.register(self.db, "wb", "workbuddy", "glm-5.3-flash")
        crew.add(
            self.db,
            NS(
                id="gl82",
                member="wb",
                peer_member=None,
                pool=None,
                peer=None,
                goal="verify resume consent",
                contains="",
                json_object=False,
                after=[],
            ),
        )
        # Cannot resume before turn 1
        with self.assertRaises(ValueError):
            members.allow(self.db, "gl82", resume=True)

        # Initial launch consent works once and is consumed
        members.allow(self.db, "gl82")
        self.assertTrue(members.consent(self.db, "gl82"))
        members.reserve(self.db, "gl82")
        self.assertFalse(members.consent(self.db, "gl82"))

        # Simulate turn 1 returning a question -> waiting
        crew.change(self.db, "gl82", "waiting", "Need target version?", turn=1)
        # Still waiting (unanswered) -> resume consent rejected
        with self.assertRaises(ValueError):
            members.allow(self.db, "gl82", resume=True)

        # Supervisor answers -> queued, turn=1
        wait_seq = self.db.execute(
            "SELECT max(seq) FROM events WHERE id='gl82' AND kind='waiting'"
        ).fetchone()[0]
        crew.control(
            self.db,
            self.home,
            NS(command="answer", id="gl82", ref=wait_seq, text="Target 0.6.0"),
        )

        # Resume consent via CLI succeeds
        rc = self._cli("allow-points-once", "gl82", "--resume")
        self.assertEqual(rc.returncode, 0, rc.stdout + rc.stderr)
        payload = json.loads(rc.stdout)
        self.assertTrue(payload["resume"])
        self.assertTrue(members.consent(self.db, "gl82"))

        # Duplicate resume consent while unused is rejected
        with self.assertRaises(ValueError):
            members.allow(self.db, "gl82", resume=True)

        # Consuming resume consent works once
        members.reserve(self.db, "gl82")
        self.assertFalse(members.consent(self.db, "gl82"))

    def test_member_isolated_long_term_memory_and_pitfall_precipitation(self):
        members.register(self.db, "alice", "mock", "model-a")
        members.register(self.db, "bob", "mock", "model-b")

        # Cannot combine --member and --global
        r_bad = self._cli("memory", "add", "invalid", "--member", "alice", "--global")
        self.assertNotEqual(r_bad.returncode, 0)

        # Add pinned rule to alice and fact to bob
        r_a = self._cli(
            "memory", "add", "ALICE_PINNED_RULE: always validate hashes",
            "--member", "alice", "--kind", "rule", "--topic", "security", "--pin",
        )
        self.assertEqual(r_a.returncode, 0, r_a.stdout + r_a.stderr)
        alice_mem_id = json.loads(r_a.stdout)["id"]

        r_b = self._cli(
            "memory", "add", "BOB_PRIVATE_NOTE: check latency",
            "--member", "bob", "--kind", "fact", "--topic", "perf", "--pin",
        )
        self.assertEqual(r_b.returncode, 0, r_b.stdout + r_b.stderr)

        # Bob cannot mutate Alice's memory ID
        with self.assertRaises(ValueError):
            members.update_memory(self.db, "bob", alice_mem_id, archived=True)

        # Alice runs a task, gets rejected once, reworks, and gets approved -> pitfall + artifact precipitated
        crew.add(
            self.db,
            NS(
                id="m1",
                member="alice",
                peer_member=None,
                pool=None,
                peer=None,
                goal="build parser",
                contains="",
                json_object=False,
                after=[],
            ),
        )
        self.assertEqual(self._cli("run", "--only", "m1").returncode, 0)
        self.assertEqual(
            self._cli("reject", "m1", "missing edge-case handling").returncode, 0
        )
        self.assertEqual(self._cli("run", "--only", "m1").returncode, 0)
        j = crew.job(self.db, "m1")
        self.assertEqual(j["state"], "review")
        self.assertEqual(j["retries"], 1)
        self.assertEqual(
            self._cli("approve", "m1", j["hash"], "edge cases covered").returncode, 0
        )

        # Search alice's independent memories -> both artifact and pitfall exist
        r_list = self._cli("memory", "list", "--member", "alice")
        self.assertEqual(r_list.returncode, 0)
        mems = json.loads(r_list.stdout)["memories"]
        kinds = {m["kind"] for m in mems}
        self.assertTrue({"rule", "artifact", "pitfall"} <= kinds)
        self.assertTrue(any("missing edge-case handling" in m["content"] for m in mems))

        # Verify strict isolation in prompts
        crew.add(
            self.db,
            NS(
                id="m2",
                member="alice",
                peer_member=None,
                pool=None,
                peer=None,
                goal="extend parser",
                contains="",
                json_object=False,
                after=[],
            ),
        )
        crew.add(
            self.db,
            NS(
                id="b1",
                member="bob",
                peer_member=None,
                pool=None,
                peer=None,
                goal="extend parser",
                contains="",
                json_object=False,
                after=[],
            ),
        )
        p_alice = crew.prompt_for(self.db, self.home, crew.job(self.db, "m2"), False)
        p_bob = crew.prompt_for(self.db, self.home, crew.job(self.db, "b1"), False)
        self.assertIn("ALICE_PINNED_RULE", p_alice)
        self.assertIn("missing edge-case handling", p_alice)
        self.assertNotIn("BOB_PRIVATE_NOTE", p_alice)
        self.assertIn("BOB_PRIVATE_NOTE", p_bob)
        self.assertNotIn("ALICE_PINNED_RULE", p_bob)
        self.assertNotIn("missing edge-case handling", p_bob)

        # Export markdown for alice
        r_exp = self._cli("memory", "export", "--member", "alice")
        self.assertEqual(r_exp.returncode, 0)
        md = json.loads(r_exp.stdout)["markdown"]
        self.assertIn("ALICE_PINNED_RULE", md)
        self.assertNotIn("BOB_PRIVATE_NOTE", md)

    def test_cross_member_peer_review_and_handoff_trail(self):
        members.register(self.db, "writer", "mock", "model-a")
        members.register(self.db, "reviewer", "mock", "model-b")
        members.register(self.db, "clone", "mock", "model-a")

        # Cannot peer-review with self or identical tool+model
        r_self = self._cli(
            "add", "bad1", "draft", "--member", "writer", "--peer-member", "writer"
        )
        self.assertNotEqual(r_self.returncode, 0)
        r_same = self._cli(
            "add", "bad2", "draft", "--member", "writer", "--peer-member", "clone"
        )
        self.assertNotEqual(r_same.returncode, 0)

        # Pin private memories for writer and reviewer
        members.add_memory(
            self.db, "writer", "WRITER_PRIVATE_DRAFT_STYLE", kind="rule", pinned=True
        )
        members.add_memory(
            self.db, "reviewer", "REVIEWER_AUDIT_CHECKLIST", kind="rule", pinned=True
        )

        # Add task with cross-member peer reviewer
        r_add = self._cli(
            "add", "doc", "write design spec", "--member", "writer", "--peer-member", "reviewer"
        )
        self.assertEqual(r_add.returncode, 0, r_add.stdout + r_add.stderr)

        # Run primary task -> review
        self.assertEqual(self._cli("run", "--only", "doc").returncode, 0)
        self.assertEqual(crew.job(self.db, "doc")["state"], "review")

        # Request peer review -> peer-queued
        self.assertEqual(self._cli("review", "doc").returncode, 0)
        j_pq = crew.job(self.db, "doc")
        self.assertEqual(j_pq["state"], "peer-queued")

        # Peer prompt gets reviewer's checklist, NEVER writer's private memory
        peer_prompt = crew.prompt_for(self.db, self.home, j_pq, True)
        self.assertIn("REVIEWER_AUDIT_CHECKLIST", peer_prompt)
        self.assertNotIn("WRITER_PRIVATE_DRAFT_STYLE", peer_prompt)

        # Run peer review -> reviewed=1, state=review, note starts with Peer pass:
        self.assertEqual(self._cli("run", "--only", "doc").returncode, 0)
        j_rev = crew.job(self.db, "doc")
        self.assertEqual(j_rev["state"], "review")
        self.assertEqual(j_rev["reviewed"], 1)
        self.assertTrue(j_rev["note"].startswith("Peer pass:"))

        # Show exposes both member and peer_member
        r_show = self._cli("show", "doc")
        shown = json.loads(r_show.stdout)
        self.assertEqual(shown["member"]["name"], "writer")
        self.assertEqual(shown["peer_member"]["name"], "reviewer")

        # Add follow-up task and send handoff message
        self.assertEqual(
            self._cli("add", "follow", "finalize", "--member", "reviewer").returncode, 0
        )
        self.assertEqual(
            self._cli("send", "doc", "follow", "Reviewed spec ready for next step").returncode, 0
        )

        # Handoff trail captures both cross-review and send
        r_h = self._cli("handoffs", "--member", "reviewer")
        self.assertEqual(r_h.returncode, 0, r_h.stdout + r_h.stderr)
        trail = json.loads(r_h.stdout)["handoffs"]
        kinds = {x["kind"] for x in trail}
        self.assertIn("context", kinds)
        self.assertIn("review", kinds)
        self.assertTrue(
            any(
                isinstance(x["detail"], dict)
                and x["detail"].get("message") == "Reviewed spec ready for next step"
                for x in trail
            )
        )


if __name__ == "__main__":
    unittest.main()

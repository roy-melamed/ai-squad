import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from ai_squad.board import Board, initialize
from ai_squad.__main__ import run_adapter

REV = "d" * 40
ROOT = Path(__file__).resolve().parents[1]


class QueueTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = initialize(self.root)
        self.b = Board(self.root)
        self.addCleanup(self.b.db.close)
        (self.root / "PRD.md").write_text("Fixture requirements", encoding="utf8")
        self.b.approve_prd(self.b.read_prd()[1], "I approve the PRD")
        self.b.add("A", "Export one row")

    def step(self, phase, outcome="pass", revision=None):
        packet = self.b.claim("A")
        self.assertEqual(packet["phase"], phase)
        self.b.report(packet["job"], outcome, phase + ".md", revision)
        return packet["job"]

    def build(self):
        self.step("plan")
        self.assertIsNone(self.b.claim())
        self.b.decide("A", "approve", "One row only")
        self.step("design")
        self.step("build", revision=REV)

    def test_prd_edit_blocks_delivery_and_invalidates_inflight_result(self):
        packet = self.b.claim()
        (self.root / "PRD.md").write_text("Revised requirements")
        digest = self.b.read_prd()[1]
        with self.assertRaises(ValueError):
            self.b.approve_prd(digest, "Scope approved")
        self.b.add("B", "Another item")
        with self.assertRaises(ValueError):
            self.b.claim("B")
        self.assertIsNone(self.b.item("B")["active"])
        with self.assertRaises(ValueError):
            self.b.approve_prd(packet["prd_sha256"], "I approve the PRD")
        self.b.approve_prd(digest, "I approve the PRD")
        with self.assertRaises(ValueError):
            self.b.report(packet["job"], "pass", "old plan")
        self.b.report(packet["job"], "blocked", "Review changed")
        self.assertEqual(self.b.claim("B")["prd_sha256"], digest)

    def test_replan_legacy_job_preserves_history_and_refusals(self):
        self.step("plan")
        self.b.decide("A", "approve", "Ready")
        job = self.b.claim()["job"]
        self.b.db.execute("UPDATE jobs SET packet='{}' WHERE id=?", (job,))
        with self.assertRaises(ValueError):
            self.b.decide("A", "replan", "Still working")
        self.b.report(job, "blocked", "Stopped and reconciled")
        prior = self.b.history("A")
        self.assertEqual(self.b.decide("A", "replan", "Resolved")["phase"], "plan")
        self.assertEqual(self.b.history("A")[:len(prior)], prior)
        self.step("plan", "refused")
        with self.assertRaises(ValueError):
            self.b.decide("A", "replan", "Must not bypass refusal")

    def test_worker_not_started_after_prd_edit(self):
        from unittest.mock import patch
        claim = self.b.claim

        def changed(key):
            packet = claim(key)
            (self.root / "PRD.md").write_text("Changed")
            return packet

        with patch.object(self.b, "claim", changed), patch("subprocess.run") as launch:
            with self.assertRaises(ValueError):
                run_adapter(self.b, "A", ["worker"], 1)
            launch.assert_not_called()

    def test_new_prd_cannot_inherit_test_results(self):
        self.build()
        self.step("review", revision=REV)
        self.step("test", revision=REV)
        (self.root / "PRD.md").write_text("A different requirement")
        self.b.approve_prd(self.b.read_prd()[1], "I approve the PRD")
        with self.assertRaisesRegex(ValueError, "another PRD"):
            self.b.decide("A", "approve", "Accept", REV)
        self.assertEqual(self.b.item("A")["phase"], "accept")

    def test_invisible_control_character_in_prd(self):
        (self.root / "PRD.md").write_text("Brief\x1b[2J")
        with self.assertRaisesRegex(ValueError, "printable"):
            self.b.read_prd()

    def test_human_acceptance_requires_tested_head(self):
        self.build()
        self.step("review", revision=REV)
        self.step("test", revision=REV)
        self.assertIsNone(self.b.claim())
        with self.assertRaises(ValueError):
            self.b.decide("A", "approve", "wrong head", "e" * 40)
        self.b.decide("A", "approve", "Accepted", REV)
        self.assertEqual(self.b.item("A")["phase"], "closed")

    def test_changed_revision_invalidates_prior_results(self):
        self.build()
        self.step("review", revision=REV)
        self.step("test", "changes", REV)
        self.assertIsNone(self.b.item("A")["revision"])
        self.step("build", revision="e" * 40)
        job = self.b.claim()["job"]
        with self.assertRaises(ValueError):
            self.b.report(job, "pass", "old review", REV)
        self.assertEqual(self.b.item("A")["active"], job)

    def test_late_followup_is_audited_without_rewinding(self):
        job = self.step("plan")
        self.b.decide("A", "approve", "Fits")
        self.b.observe(job, "session", "turn", "refused")
        self.assertFalse(self.b.history("A")[-1]["detail"]["applied"])
        self.assertEqual(self.b.claim()["phase"], "design")

    def test_duplicate_followup_one_hold_and_independent_progress(self):
        job = self.step("plan")
        for _ in range(2):
            self.b.observe(job, "session", "turn", "refused")
        self.assertEqual(sum(e["kind"] == "observed" for e in self.b.history("A")), 1)
        self.assertEqual(self.b.item("A")["hold"], "refused")
        self.assertIsNone(self.b.claim())
        self.b.add("B", "Independent")
        self.assertEqual(self.b.claim()["item"], "B")
        with self.assertRaises(ValueError):
            self.b.observe(job, "session", "turn", "ok")
        with self.assertRaises(ValueError):
            self.b.decide("A", "resume", "retry")

    def test_duplicate_and_conflicting_results(self):
        job = self.step("plan")
        self.b.report(job, "pass", "plan.md")
        self.assertEqual(len(self.b.history("A")), 3)
        with self.assertRaises(ValueError):
            self.b.report(job, "changes", "plan.md")

    def test_claim_survives_reopen_and_concurrent_readers(self):
        def claim(_):
            client = Board(self.root)
            try:
                return client.claim()
            finally:
                client.db.close()

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(claim, range(8)))
        self.assertEqual(sum(bool(r) for r in results), 1)
        self.assertIsNone(self.b.claim())

    def test_failed_adapter_never_redispatches(self):
        with self.assertRaises(ValueError):
            run_adapter(self.b, "A", [sys.executable, "-c", "print('{}')"], 10)
        self.assertIsNone(self.b.claim())
        job = self.b.item("A")["active"]
        self.b.report(job, "blocked", "Confirmed worker stopped")
        self.b.decide("A", "resume", "Dependency restored")
        self.assertNotEqual(self.b.claim()["job"], job)

    def test_refusal_in_quoted_evidence_is_data(self):
        job = self.b.claim()["job"]
        self.b.report(job, "pass", "Documented a provider refusal")
        self.assertIsNone(self.b.item("A")["hold"])

    def test_edited_brief_is_not_silently_overwritten(self):
        self.b.add("A", "Export one row")
        with self.assertRaises(ValueError):
            self.b.add("A", "Export everything")
        self.assertEqual(len(self.b.history("A")), 1)

    def test_distinct_roles_and_non_destructive_init(self):
        with self.assertRaises(FileExistsError):
            initialize(self.root)
        config = json.loads((ROOT / "examples/team.json").read_text())
        config["roles"]["review"] = config["roles"]["build"]
        (self.folder / "team.json").write_text(json.dumps(config))
        with self.assertRaises(ValueError):
            Board(self.root)

    def test_cli_worker_and_human_gate(self):
        def cli(*args):
            raw = subprocess.check_output([sys.executable, "-m", "ai_squad", "--root",
                                           str(self.root), *args], cwd=ROOT, text=True)
            return json.loads(raw)
        cmd = ["run", "--", sys.executable, "examples/worker.py"]
        self.assertEqual(cli(*cmd)["phase"], "scope")
        self.assertIsNone(cli(*cmd))
        cli("decide", "A", "approve", "OK")
        for phase in ("build", "review", "test", "accept"):
            self.assertEqual(cli(*cmd)["phase"], phase)
        self.assertEqual(cli("status")[0]["revision"], "a" * 40)
        self.assertIsNone(cli(*cmd))
        self.assertEqual(cli("history", "A")[-1]["kind"], "reported")

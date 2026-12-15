from dataclasses import replace
import tempfile
import unittest
from pathlib import Path

from ai_squad.cycle import Readback, cycle
from ai_squad.monitor import observe
from ai_squad.reconcile import Eligibility, Operation, ProjectIdentity, Reconciler, SessionIdentity


class CycleTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "queue"
        self.project = ProjectIdentity("tracker", "A", "repo", "root")
        self.store = Reconciler(self.path, self.project)
        self.binding = Eligibility(SessionIdentity(self.project, "owner", "s"), "approval")
        self.rows = {"a": ("open", "1"), "b": ("open", "2")}
        observe(self.store, self.rows, {"open"}, {"open"}, reconcile=set(self.rows))

    def test_uncertain_delivery_does_not_block_other_items(self):
        first_change = self.store.pending()[0]
        second_kind = replace(first_change, event="second-kind", kind="decision")
        cursor = self.store.cursor()
        self.assertTrue(self.store.intake(cursor, cursor, [second_kind]))
        sends = []

        def send(job):
            sends.append(job)
            if job.operation.issue.item == "a":
                raise TimeoutError

        first = cycle(self.store, lambda _: self.binding, send, lambda _: None, limit=3)
        self.assertEqual(len(first["errors"]), 1)
        self.assertEqual(len(first["sent"]), 1)
        store = Reconciler(self.path, self.project)
        observe(store, self.rows, {"open"}, {"open"}, reconcile=set(self.rows))
        second = cycle(store, lambda _: self.binding, send, lambda _: Readback("t", "ack"))
        self.assertEqual(len(second["received"]), 2)
        self.assertFalse(second["settled"])
        third = cycle(store, lambda _: self.binding, send, lambda _: Readback("t", "ack", "verified"))
        self.assertEqual(len(third["settled"]), 2)
        self.assertEqual([j.operation.issue.item for j in sends], ["a", "b"])
        self.assertEqual([(job.event, state) for job, state in store.active()],
                         [(second_kind.event, "reserved")])
        self.assertEqual(store.pending(), [second_kind])

    def test_recheck_before_send_and_late_stale_turn(self):
        sends = []
        gates = iter([self.binding, None, self.binding, self.binding])
        cycle(self.store, lambda _: next(gates), sends.append, lambda _: None)
        self.assertEqual([j.operation.issue.item for j in sends], ["b"])
        cycle(self.store, lambda _: None, sends.append, lambda _: Readback("a", "ack"))
        status = cycle(self.store, lambda _: None, sends.append,
                       lambda _: Readback("different", "ack", "stale"))
        self.assertTrue(status["errors"])
        self.assertFalse(status["settled"])
        self.assertEqual(len(sends), 1)

    def test_cycle_rebinds_only_the_unsent_session_and_terminal(self):
        change = self.store.pending()[0]
        operation = Operation(change.issue, change.kind, change.revision)
        original = self.store.reserve(
            operation, event=change.event, approval=self.binding.approval, target=self.binding.target,
        )
        fresh = replace(self.binding, target=replace(self.binding.target, session="fresh", terminal="pane"))
        sends = []
        rejected = cycle(self.store, lambda _: replace(fresh, approval="different"),
                         sends.append, lambda _: None, limit=2)
        self.assertIn(change.event, rejected["errors"])
        self.assertIn((original, "reserved"), self.store.active())
        sends.clear()

        report = cycle(self.store, lambda _: fresh, sends.append, lambda _: None)
        self.assertEqual(report["sent"], [original.id])
        [sent] = sends
        self.assertEqual(sent, replace(original, target=fresh.target, binding_version=1))

        read_jobs = []
        cycle(self.store, lambda _: None, sends.append,
              lambda job: read_jobs.append(job) or Readback("turn", "receipt"))
        self.assertIn(sent, read_jobs)

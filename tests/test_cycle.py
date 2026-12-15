import tempfile
import unittest
from pathlib import Path

from ai_squad.cycle import Readback, cycle
from ai_squad.monitor import observe
from ai_squad.reconcile import Eligibility, ProjectIdentity, Reconciler, SessionIdentity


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
        sends = []

        def send(job):
            sends.append(job)
            if job.operation.issue.item == "a":
                raise TimeoutError

        first = cycle(self.store, lambda _: self.binding, send, lambda _: None)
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
        self.assertFalse(store.active())
        self.assertFalse(store.pending())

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

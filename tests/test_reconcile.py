from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ai_squad.reconcile import (
    Change,
    Confirmation,
    Eligibility,
    IssueIdentity,
    Operation,
    ProjectIdentity,
    Reconciler,
    SessionIdentity,
)


class ReconcileTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "state.db"
        self.project = ProjectIdentity("site", "project", "repo", "/repo")
        self.issue = IssueIdentity(self.project, "item")
        self.target = SessionIdentity(self.project, "worker", "session")
        self.change = Change("event", self.issue, "r1", "issue", "{}")
        self.operation = Operation(self.issue, "assign", "r1")
        self.store = Reconciler(self.path, self.project)
        self.assertTrue(self.store.intake(None, "cursor", [self.change]))

    def reserve(self, operation=None, source=""):
        return self.store.reserve(
            operation or self.operation, event="event", approval="digest",
            target=self.target, expected_source=source,
        )

    def check(self, reservation):
        return Eligibility(self.target, "digest", reservation.expected_source)

    def test_intake_restart_duplicate_and_atomic_conflict(self):
        store = Reconciler(self.path, self.project)
        self.assertFalse(store.intake(None, "other", []))
        self.assertTrue(store.intake("cursor", "next", [self.change]))
        self.assertEqual(store.pending(), [self.change])
        with self.assertRaises(ValueError):
            store.intake("next", "lost", [
                replace(self.change, event="new"),
                replace(self.change, payload="conflict"),
            ])
        self.assertEqual(store.cursor(), "next")
        self.assertEqual(store.pending(), [self.change])
        store.acknowledge("event")
        store.intake("next", "last", [self.change])
        self.assertEqual(store.pending(), [])

    def test_scoped_store_and_unknowns(self):
        foreign = replace(self.project, project="different")
        with self.assertRaises(ValueError):
            Reconciler(self.path, foreign)
        other = Reconciler(self.path.with_name("other.db"), foreign)
        foreign_target = replace(self.target, project=foreign)
        self.assertEqual(foreign_target.role, self.target.role)
        with self.assertRaises(ValueError):
            self.store.reserve(self.operation, event="event", approval="digest", target=foreign_target)
        self.assertTrue(self.store.report_unknown("item", "blocked"))
        self.assertFalse(Reconciler(self.path, self.project).report_unknown("item", "blocked"))
        self.assertTrue(other.report_unknown("item", "blocked"))
        self.store.resolve_unknown("item", "blocked")
        self.assertTrue(self.store.report_unknown("item", "blocked"))

    def test_single_delivery_across_restart_and_concurrent_scans(self):
        reservation = self.reserve()
        sends = []

        def scan(_):
            store = Reconciler(self.path, self.project)
            self.assertEqual(store.reserve(
                self.operation, event="event", approval="digest", target=self.target,
            ), reservation)
            return store.deliver(reservation, self.check, sends.append)

        with ThreadPoolExecutor(max_workers=8) as executor:
            self.assertEqual(sum(executor.map(scan, range(12))), 1)
        self.assertEqual(sends, [reservation])
        self.assertEqual(self.store.active(), [(reservation, "sending")])
        self.assertTrue(self.store.hold_uncertain(reservation))
        self.assertFalse(scan(None))

    def test_gates_stale_session_and_superseded_revision(self):
        reservation = self.reserve()
        sends = []
        for gate in (
            None,
            Eligibility(self.target, "different digest"),
            Eligibility(replace(self.target, session="stale"), "digest"),
            Eligibility(self.target, "digest", "wrong source"),
        ):
            self.assertFalse(self.store.deliver(reservation, lambda _: gate, sends.append))
        transition = self.reserve(replace(self.operation, action="advance", generation="2"), "ready")
        self.assertTrue(self.store.deliver(transition, self.check, sends.append))
        self.assertFalse(self.store.deliver(transition, self.check, sends.append))
        self.store.intake("cursor", "next", [replace(self.change, event="new", revision="r2")])
        self.assertFalse(self.store.deliver(reservation, self.check, sends.append))
        self.assertEqual(sends, [transition])

    def test_timeout_late_receipt_and_verified_completion(self):
        reservation = self.reserve()
        sends = []

        def timeout(record):
            sends.append(record.id)
            raise TimeoutError

        with self.assertRaises(TimeoutError):
            self.store.deliver(reservation, self.check, timeout)
        store = Reconciler(self.path, self.project)
        self.assertEqual(store.active(), [(reservation, "held")])
        self.assertFalse(store.deliver(reservation, self.check, timeout))
        receipt = Confirmation(reservation.id, self.target, "receipt", "received")
        result = replace(receipt, evidence="verified")
        verify = lambda record, evidence: record.id == evidence.reservation
        self.assertFalse(store.confirm_completion(result, verify))
        self.assertFalse(store.confirm_receipt(
            replace(receipt, target=replace(self.target, session="incorrect")), verify,
        ))
        self.assertFalse(store.confirm_receipt(receipt, lambda *_: False))
        self.assertTrue(store.confirm_receipt(receipt, verify))
        self.assertFalse(store.confirm_completion(result, lambda *_: False))
        self.assertFalse(store.confirm_completion(replace(result, native_id="other"), verify))
        self.assertTrue(store.confirm_completion(result, verify))
        self.assertTrue(store.confirm_completion(result, verify))
        self.assertFalse(store.confirm_completion(replace(result, evidence="changed"), verify))
        self.assertEqual(store.active(), [])
        self.assertEqual(sends, [reservation.id])


if __name__ == "__main__":
    unittest.main()

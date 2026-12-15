from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import json
from threading import Barrier, Event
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
        self.target = SessionIdentity(self.project, "worker", "session", "original-terminal")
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

    def test_other_operations_wait_for_sending_held_and_received_issue(self):
        first = self.reserve()
        second = self.reserve(replace(self.operation, action="advance"))
        started, release = Event(), Event()

        def send(_):
            started.set()
            if not release.wait(5):
                raise TimeoutError("test sender was not released")

        other = Reconciler(self.path, self.project)
        with ThreadPoolExecutor() as pool:
            sending = pool.submit(self.store.deliver, first, self.check, send)
            try:
                self.assertTrue(started.wait(5))
                self.assertFalse(other.deliver(second, self.check, self.fail))
            finally:
                release.set()
            self.assertTrue(sending.result())

        self.assertTrue(self.store.hold_uncertain(first))
        self.assertFalse(other.deliver(second, self.check, self.fail))
        receipt = Confirmation(first.id, first.target, "turn", "receipt")
        self.assertTrue(self.store.confirm_receipt(receipt, lambda *_: True))
        self.assertFalse(other.deliver(second, self.check, self.fail))
        self.assertTrue(self.store.confirm_completion(receipt, lambda *_: True))
        self.assertTrue(other.deliver(second, self.check, lambda _: None))

    def test_rebind_records_evidence_and_fences_stale_callers(self):
        original = self.reserve()
        target = replace(self.target, session="fresh", terminal="terminal")

        def verify(job):
            return Eligibility(job.target, job.approval, job.expected_source)

        for invalid in (replace(target, role="other"), replace(target, session=""),
                        replace(target, terminal=""),
                        replace(target, project=replace(self.project, project="foreign"))):
            self.assertIsNone(self.store.rebind(original, invalid, verify))
        self.assertIsNone(self.store.rebind(original, target, lambda _: None))
        self.assertIsNone(self.store.rebind(
            original, target, lambda _: Eligibility(target, "changed approval"),
        ))
        updated = self.store.rebind(original, target, verify)
        self.assertEqual(updated, replace(original, target=target, binding_version=1))
        store = Reconciler(self.path, self.project)
        self.assertEqual(store.active(), [(updated, "reserved")])
        with store._transaction() as db:
            [(before, after)] = db.execute(
                "SELECT previous, replacement FROM reservation_rebinds WHERE id = ?", (original.id,),
            ).fetchall()
        self.assertEqual(json.loads(before)["target"]["session"], self.target.session)
        self.assertEqual(json.loads(after)["target"]["terminal"], target.terminal)
        returned = store.rebind(updated, original.target, verify)
        self.assertIsNotNone(returned)
        self.assertFalse(store.deliver(original, verify, self.fail))
        self.assertFalse(store.deliver(updated, verify, self.fail))
        self.assertTrue(store.deliver(returned, verify, lambda _: None))
        self.assertIsNone(store.rebind(returned, target, verify))
        self.assertTrue(store.hold_uncertain(returned))
        self.assertIsNone(store.rebind(returned, target, verify))

    def test_concurrent_send_and_rebind_have_one_winner(self):
        original = self.reserve()
        other = Reconciler(self.path, self.project)
        target = replace(self.target, session="fresh")
        barrier = Barrier(2, timeout=5)
        sends = []

        def send():
            barrier.wait()
            return self.store.deliver(original, self.check, sends.append)

        def rebind():
            barrier.wait()
            return other.rebind(original, target, lambda _: Eligibility(target, "digest"))

        with ThreadPoolExecutor() as pool:
            sending, rebinding = pool.submit(send), pool.submit(rebind)
            sent, rebound = sending.result(), rebinding.result()
        self.assertEqual(int(sent) + int(rebound is not None), 1)
        self.assertEqual(sends, [original] if sent else [])
        if rebound is not None:
            self.assertTrue(other.deliver(rebound, lambda _: Eligibility(target, "digest"), sends.append))
            self.assertEqual(sends, [rebound])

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

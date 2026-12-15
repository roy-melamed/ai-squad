from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

from ai_squad.monitor import observe
from ai_squad.reconcile import Eligibility, Operation, ProjectIdentity, Reconciler, SessionIdentity


class MonitorTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "state.db"
        self.project = ProjectIdentity("site", "project", "repo", "/repo")
        self.store = Reconciler(self.path, self.project)

    def scan(self, rows, *, reconcile=(), store=None, **kwargs):
        return observe(
            store or self.store, rows, {"ready"}, {"ready", "done"},
            reconcile=set(reconcile), **kwargs,
        )

    def test_initial_selection_status_filter_and_no_later_forced_queue(self):
        rows = {
            "historical": ("ready", "1"), "forced": ("ready", "1"),
            "inactive": ("done", "1"), "unknown": ("custom", "1"),
        }
        self.assertEqual(self.scan(rows, reconcile={"forced", "inactive", "unknown"}), ["custom"])
        [change] = self.store.pending()
        self.assertEqual((change.issue.item, change.revision, change.kind, change.payload),
                         ("forced", "1", "reconcile", "ready"))
        self.store.acknowledge(change.event)
        self.assertEqual(self.scan(rows, reconcile=rows), [])
        self.assertEqual(self.store.pending(), [])
        later = {**rows, "forced": ("other custom", "2"), "new inactive": ("done", "1")}
        self.assertEqual(self.scan(later, reconcile=later), ["other custom"])
        self.assertEqual(self.store.pending(), [])

    def test_unknown_is_reported_per_status_and_resolves_across_restart(self):
        rows = {"a": ("custom", "1"), "b": ("custom", "1")}
        self.assertEqual(self.scan(rows), ["custom"])
        reopened = Reconciler(self.path, self.project)
        self.assertEqual(self.scan(rows, store=reopened), [])
        self.assertEqual(self.scan({"b": rows["b"]}, store=reopened), [])
        self.assertEqual(self.scan({}, store=reopened), [])
        self.assertEqual(self.scan(rows), ["custom"])

    def test_coalesce_superseded_gone_and_inactive_then_allow_reentry(self):
        self.scan({})
        self.scan({"a": ("ready", "1"), "b": ("ready", "1"), "c": ("ready", "1")})
        self.scan({"a": ("ready", "2"), "c": ("done", "2")})
        self.assertEqual([(c.issue.item, c.revision) for c in self.store.pending()], [("a", "2")])
        self.scan({"a": ("ready", "2"), "c": ("ready", "3")})
        for change in self.store.pending():
            self.store.acknowledge(change.event)
        self.scan({})
        self.scan({"a": ("ready", "2"), "c": ("ready", "4")})
        self.assertEqual([(c.issue.item, c.revision) for c in self.store.pending()], [("c", "4")])

    def test_identical_reentry_only_restores_unsent_work(self):
        rows = {key: ("ready", "v1") for key in ("new", "reserved", "sent", "handled")}
        self.scan(rows, reconcile=rows)
        events = {c.issue.item: c for c in self.store.pending()}
        self.store.acknowledge(events["handled"].event)

        def reserve(key):
            change = events[key]
            return self.store.reserve(
                Operation(change.issue, "reconcile", change.revision), event=change.event,
                approval="approval", target=SessionIdentity(self.project, "worker", "s"),
            )

        def check(job):
            return Eligibility(job.target, job.approval)

        prior = reserve("reserved")
        sends = []
        self.assertTrue(self.store.deliver(reserve("sent"), check, sends.append))
        self.scan({})
        self.assertFalse(self.store.pending())
        self.assertFalse(self.store.deliver(prior, check, sends.append))
        self.scan(rows)
        self.assertEqual({c.issue.item for c in self.store.pending()}, {"new", "reserved"})
        self.assertTrue(self.store.deliver(prior, check, sends.append))
        self.assertTrue(self.store.deliver(reserve("new"), check, sends.append))
        self.scan({})
        self.scan(rows)
        self.assertFalse(self.store.pending())
        self.assertEqual(len(sends), 3)

    def test_project_and_action_hold_isolation(self):
        other_project = ProjectIdentity("site", "other", "other-repo", "/other")
        other = Reconciler(self.path.with_name("other.db"), other_project)
        rows = {"a": ("ready", "1"), "b": ("ready", "1"), "u": ("custom", "1")}
        self.assertEqual(self.scan(rows, reconcile={"a", "b"}), ["custom"])
        self.assertEqual(self.scan(rows, reconcile={"a"}, store=other), ["custom"])
        [first, second] = self.store.pending()

        def reserve(change):
            return self.store.reserve(
                Operation(change.issue, "assign", change.revision),
                event=change.event, approval="approval",
                target=SessionIdentity(self.project, "worker", "session"),
            )

        held, untouched = reserve(first), reserve(second)

        def check(record):
            return Eligibility(record.target, "approval")

        self.assertTrue(self.store.deliver(held, check, lambda _: None))
        self.assertTrue(self.store.hold_uncertain(held))
        self.scan({"u": rows["u"], "c": ("ready", "1")})
        self.assertEqual(self.store.active(), [(held, "held"), (untouched, "reserved")])
        self.assertFalse(self.store.deliver(untouched, check, self.fail))
        [new] = self.store.pending()
        self.assertTrue(self.store.deliver(reserve(new), check, lambda _: None))
        [foreign] = other.pending()
        self.assertEqual(foreign.issue.project, other_project)
        self.assertEqual(foreign.issue.item, "a")

    def test_reject_incomplete_identifiers_and_unknown_active_status(self):
        for rows in ({"": ("ready", "1")}, {"a": ("", "1")}, {"a": ("ready", "")}, {"a": "ab"}):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                self.scan(rows)
        with self.assertRaises(ValueError):
            self.scan({}, reconcile={""})
        with self.assertRaises(ValueError):
            observe(self.store, {}, {"missing"}, {"ready"}, reconcile=set())
        self.assertIsNone(self.store.cursor())

    def test_pre_fetch_cursor_rejects_stale_page_including_explicit_none(self):
        expected = self.store.cursor()
        self.scan({"a": ("ready", "1")}, reconcile={"a"}, expected_cursor=expected)
        winner = self.store.cursor()
        self.assertEqual(self.scan({"b": ("old", "1")}, expected_cursor=expected), [])
        self.assertEqual(self.store.cursor(), winner)
        self.assertEqual([c.issue.item for c in self.store.pending()], ["a"])
        self.scan({"a": ("ready", "2")}, expected_cursor=winner)
        self.assertEqual([c.revision for c in self.store.pending()], ["2"])

    def test_concurrent_loser_cannot_coalesce_winner(self):
        self.scan({})
        ready, proceed = Event(), Event()
        original = self.store.intake

        def delayed(*args):
            ready.set()
            if not proceed.wait(5):
                raise TimeoutError("test scanner was not released")
            return original(*args)

        second_store = Reconciler(self.path, self.project)
        with patch.object(self.store, "intake", delayed), ThreadPoolExecutor() as executor:
            loser = executor.submit(self.scan, {"old": ("old status", "1")})
            try:
                self.assertTrue(ready.wait(5))
                self.scan({"winner": ("ready", "1")}, store=second_store)
                winner = second_store.cursor()
            finally:
                proceed.set()
            self.assertEqual(loser.result(), [])
        self.assertEqual(self.store.cursor(), winner)
        self.assertEqual([c.issue.item for c in self.store.pending()], ["winner"])


if __name__ == "__main__":
    unittest.main()

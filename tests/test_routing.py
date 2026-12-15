from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ai_squad.cycle import Readback, cycle
from ai_squad.reconcile import Change, Eligibility, IssueIdentity, ProjectIdentity, Reconciler, SessionIdentity
from ai_squad.routing import route


class RoutingTests(unittest.TestCase):
    def classify(self, **changes):
        options = dict(
            stage="ready", owner="builder", active={"ready"}, roles={"builder", "reviewer"},
            human={"accept"}, verified=True, dependencies_ready=True,
            held=False, unresolved=False, busy=False,
        )
        return route(**(options | changes))

    def test_route_uses_explicit_owner_and_current_stage(self):
        self.assertEqual(self.classify(), "active")
        self.assertEqual(self.classify(owner="reviewer"), "active")
        for options in (
            {"owner": ""}, {"owner": "unknown"}, {"stage": ""}, {"stage": "closed"},
            {"stage": "accept", "active": {"accept"}}, {"verified": False},
            {"dependencies_ready": False}, {"held": True}, {"busy": True},
        ):
            with self.subTest(options=options):
                self.assertIsNone(self.classify(**options))

    def test_assessment_is_read_only_and_holds_win(self):
        stages = {"plan", "build", "verify"}
        for stage in stages:
            for owner in ("builder", "reviewer"):
                with self.subTest(stage=stage, owner=owner):
                    self.assertEqual(
                        self.classify(stage=stage, owner=owner, active=stages, unresolved=True),
                        "assessment",
                    )
        for options in (
            {"stage": "accept", "active": {"accept"}}, {"stage": "closed"}, {"stage": "unknown"},
            {"held": True}, {"busy": True}, {"verified": False},
            {"dependencies_ready": False}, {"owner": "unknown"},
        ):
            with self.subTest(options=options):
                self.assertIsNone(self.classify(unresolved=True, **options))

    def test_malformed_inputs_fail_closed(self):
        for options in (
            {"stage": None}, {"owner": " builder"}, {"active": "ready"},
            {"roles": ["builder"]}, {"human": {""}}, {"roles": {"builder", 4}},
            {"verified": 1}, {"dependencies_ready": "yes"}, {"unresolved": None},
            {"held": 0}, {"busy": []},
        ):
            with self.subTest(options=options):
                self.assertIsNone(self.classify(**options))

    def test_cycle_rechecks_owner_and_keeps_independent_work_moving_across_restart(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "scheduler.db"
            project = ProjectIdentity("site", "project", "repo", "root")
            store = Reconciler(path, project)
            items = ("history", "held", "owner", "independent", "human")
            store.intake(None, "snapshot", [
                Change(item, IssueIdentity(project, item), "1", "reconcile", "observed")
                for item in items
            ])
            owners = dict.fromkeys(items, "builder")
            owners["owner"] = "unconfigured"
            missing_receipts = {"history", "held"}
            assessments = set()
            sends = []

            def eligible(change):
                item = change.issue.item
                owner = owners[item]
                stage = {"human": "accept", "history": "closed"}.get(item, "ready")
                decision = self.classify(
                    owner=owner, stage=stage, held=item == "held",
                    unresolved=item in missing_receipts,
                )
                if decision == "assessment":
                    assessments.add(item)
                if decision == "active":
                    return Eligibility(SessionIdentity(project, owner, owner + "-session"), "approval")
                return None

            first = cycle(store, eligible, sends.append, lambda _: None, limit=5)
            self.assertEqual(first["sent"], [sends[0].id])
            self.assertEqual([job.operation.issue.item for job in sends], ["independent"])
            self.assertEqual(assessments, set())
            self.assertEqual(len(store.active()), 1)

            store = Reconciler(path, project)
            repeat = cycle(store, eligible, sends.append, lambda _: None, limit=5)
            self.assertEqual(repeat["sent"], [])
            owners["owner"] = "reviewer"
            resumed = cycle(store, eligible, sends.append, lambda _: Readback("turn", "ack", "result"), limit=5)
            self.assertEqual(resumed["settled"], [sends[0].id])
            self.assertEqual(resumed["sent"], [sends[1].id])
            self.assertEqual([(job.operation.issue.item, job.target.role) for job in sends],
                             [("independent", "builder"), ("owner", "reviewer")])
            self.assertEqual({change.issue.item for change in store.pending()},
                             {"history", "held", "human"})
            self.assertEqual(assessments, set())

    def test_external_receipt_assessment_is_delivered_and_confirmed_across_restart(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "scheduler.db"
            project = ProjectIdentity("site", "project", "repo", "root")
            issue = IssueIdentity(project, "item")
            work = Change("work-event", issue, "revision", "work", "build")
            assessment = Change("assessment-event", issue, "revision", "assessment", "build")
            store = Reconciler(path, project)
            store.intake(None, "first", [work, assessment])
            coordinator = SessionIdentity(project, "coordinator", "coordinator-session")
            worker = SessionIdentity(project, "builder", "worker-session")
            sends = []

            def eligible(change):
                decision = self.classify(stage=change.payload, active={"plan", "build", "verify"},
                                         unresolved=True)
                if decision == "assessment" and change.kind == "assessment":
                    return Eligibility(coordinator, "approval")
                if decision == "active" and change.kind == "work":
                    return Eligibility(worker, "approval")
                return None

            first = cycle(store, eligible, sends.append, lambda _: None, limit=2)
            [job] = sends
            self.assertEqual(first["sent"], [job.id])
            self.assertEqual((job.target, job.operation.action), (coordinator, "assessment"))
            self.assertEqual(store.pending(), [work])

            store = Reconciler(path, project)
            store.intake("first", "repeat", [work, assessment])
            read_jobs = []
            receipt = cycle(store, eligible, sends.append,
                            lambda job: read_jobs.append(job) or Readback("turn", "receipt"))
            self.assertEqual(receipt["received"], [job.id])
            self.assertEqual(receipt["sent"], [])
            self.assertEqual(store.active(), [(job, "received")])

            store = Reconciler(path, project)
            completion = cycle(
                store, eligible, sends.append,
                lambda job: read_jobs.append(job) or Readback("turn", "receipt", "assessment result"),
            )
            self.assertEqual(completion["settled"], [job.id])
            self.assertEqual(completion["sent"], [])
            self.assertEqual(cycle(store, eligible, sends.append, self.fail)["sent"], [])
            self.assertEqual(store.pending(), [work])
            self.assertEqual(store.active(), [])
            self.assertEqual(read_jobs, [job, job])
            self.assertEqual(sends, [job])

    def test_same_ledger_timeout_uses_readback_across_restart_without_replay(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "scheduler.db"
            project = ProjectIdentity("site", "project", "repo", "root")
            issue = IssueIdentity(project, "uncertain")
            work = Change("work-event", issue, "1", "work", "ready")
            stale_notification = Change("notification-event", issue, "1", "assessment", "ready")
            independent = Change(
                "other-event", IssueIdentity(project, "independent"), "1", "work", "ready",
            )
            store = Reconciler(path, project)
            store.intake(None, "initial", [work])
            worker = SessionIdentity(project, "builder", "worker-session")
            sends = []
            read_jobs = []

            def eligible(change):
                # Assessment is only for external receipts. This issue's
                # original worker delivery is held in the same ledger.
                if change.kind == "work" and self.classify(stage=change.payload) == "active":
                    return Eligibility(worker, "approval")
                return None

            def send(job):
                sends.append(job)
                if job.event == work.event:
                    raise TimeoutError("delivery may have reached the worker")

            timed_out = cycle(store, eligible, send, self.fail)
            [original] = sends
            self.assertEqual(timed_out["errors"], [work.event])
            self.assertEqual(store.active(), [(original, "held")])

            store = Reconciler(path, project)
            store.intake("initial", "replayed", [work, stale_notification, independent])
            checked = []

            def observe_eligibility(change):
                checked.append(change)
                return eligible(change)

            waiting = cycle(
                store, observe_eligibility, send, lambda job: read_jobs.append(job), limit=3,
            )
            self.assertEqual(waiting["waiting"], [original.id])
            self.assertEqual(checked, [independent, independent])
            self.assertEqual([job.event for job in sends], [work.event, independent.event])
            self.assertEqual(waiting["sent"], [sends[1].id])

            def read_receipt(job):
                if job.id == original.id:
                    read_jobs.append(job)
                    return Readback("original-turn", "native receipt")
                return Readback("other-turn", "receipt", "result")

            receipt = cycle(store, eligible, send, read_receipt)
            self.assertEqual(receipt["received"], [original.id, sends[1].id])
            self.assertEqual(receipt["sent"], [])
            self.assertEqual(store.active(), [(original, "received")])

            store = Reconciler(path, project)
            finished = cycle(
                store, eligible, send,
                lambda job: read_jobs.append(job) or Readback("original-turn", "native receipt", "result"),
            )
            self.assertEqual(finished["settled"], [original.id])
            self.assertEqual(finished["sent"], [])
            self.assertEqual(cycle(store, eligible, send, self.fail)["sent"], [])
            self.assertEqual(store.active(), [])
            self.assertEqual(store.pending(), [stale_notification])
            self.assertEqual(read_jobs, [original, original, original])
            self.assertEqual([job.event for job in sends], [work.event, independent.event])


if __name__ == "__main__":
    unittest.main()

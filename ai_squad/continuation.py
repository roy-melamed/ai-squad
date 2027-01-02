"""Follow a verified decision past a read-only assessment, once per return."""

from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sqlite3
from typing import Callable

from .cycle import Readback
from .reconcile import Reconciler, Reservation, SessionIdentity, _reservation


@dataclass(frozen=True)
class Completion:
    job: Reservation
    proof: Readback


@dataclass(frozen=True)
class Return:
    decision: Completion
    handback: Completion
    assessment: Completion
    steps: tuple[Completion, ...]


def returned(store: Reconciler, item: str, revision: str) -> Return | None:
    """Read the contiguous settled suffix. No replay of old approvals or active work.

    The adapter must recheck native results, tracker identity, authorization,
    external receipts, dependencies and holds again before each delivery.
    """
    db = sqlite3.connect(Path(store.path).as_uri() + "?mode=ro", uri=True)
    try:
        rows = db.execute(
            """SELECT id,body,state,receipt,result FROM operations
               WHERE json_extract(body,'$.operation.issue.item')=?
               ORDER BY rowid DESC LIMIT 11""", (item,)
        ).fetchall()
    finally:
        db.close()
    history = []
    for identifier, raw, state, receipt, result in rows:
        job = _reservation(raw)
        if state == "reserved" and not history and job.operation.action == "continue":
            continue  # deliver() checks that this exact unsent reservation still matches
        if (state != "settled" or not receipt or not result or identifier != job.id
                or job.operation.issue.project != store.project or job.target.project != store.project):
            return None
        seen, done = json.loads(receipt), json.loads(result)
        if (any(x["target"] != asdict(job.target) or x["reservation"] != identifier
                or not x["native_id"] or not x["evidence"] for x in (seen, done))
                or seen["native_id"] != done["native_id"] or done["evidence"].startswith("held:")):
            return None
        history.append(Completion(job, Readback(seen["native_id"], seen["evidence"], done["evidence"])))
        if job.expected_source.startswith("reply/"):
            break
    if len(history) < 3:
        return None
    decision, handback, assessment, *steps = reversed(history)
    first, second, third = decision.job, handback.job, assessment.job
    if (not first.expected_source.startswith("reply/") or not decision.proof.result.startswith("ROUTE/")
            or second.expected_source != f"disposition/ROUTE/{first.id}/{first.expected_source}"
            or second.operation.action != "tracker-return" or second.operation.generation != first.id
            or first.operation.revision != second.operation.revision or first.event != second.event
            or first.target != second.target or first.approval != second.approval
            or third.expected_source != "assessment" or third.operation.revision != revision
            or third.target != first.target or revision == first.operation.revision):
        return None
    for step in steps:
        op = step.job.operation
        if (op.action != "continue" or op.revision != revision or step.job.event != third.event
                or not op.generation.startswith(second.id + "/")):
            return None
    return Return(decision, handback, assessment, tuple(steps))


def confirmed(chain: Return, read: Callable[[Reservation], Readback | None]) -> bool:
    """A tracker return, assessment and each subsequent step need distinct native turns."""
    records = (chain.decision, chain.handback, chain.assessment, *chain.steps)
    return (len({(x.job.target.session, x.proof.turn) for x in records}) == len(records)
            and all(read(x.job) == x.proof for x in records))


def next_leg(results: tuple[str, ...]) -> str | None:
    """Each leg is a separate reservation. Unexpected or blocked results stop the chain."""
    return {
        (): "coordinate",
        ("build",): "build",
        ("review",): "review",
        ("build", "built"): "review",
        ("review", "passed"): "report",
        ("review", "blocked"): "report",
        ("build", "built", "passed"): "report",
        ("build", "built", "blocked"): "report",
        ("build", "blocked"): "report",
        ("build", "built", "blocked", "correct"): "correct",
        ("build", "built", "blocked", "correct", "built"): "recheck",
        ("build", "built", "blocked", "correct", "blocked"): "reconcile",
        ("build", "built", "blocked", "correct", "built", "passed"): "reconcile",
        ("build", "built", "blocked", "correct", "built", "blocked"): "reconcile",
    }.get(results)


def independent(team: tuple[SessionIdentity | None, ...], coordinator: SessionIdentity) -> bool:
    """Check the live bindings, including terminal and native worker identities."""
    return (len(team) == 3 and team[0] == coordinator
            and all(t is not None and t.project == coordinator.project and t.role.strip()
                    and t.session.strip() and t.terminal.strip() for t in team)
            and all(len({getattr(t, k) for t in team}) == 3
                    for k in ("session", "terminal", "role")))


@dataclass(frozen=True)
class Authority:
    """A decision permits one specific operation under its adapter's limits."""
    operation: str
    candidate: str
    baseline: str
    limits: str

    def permits(self, allowed: dict[str, str], current: tuple[str, str]) -> bool:
        return (all(isinstance(v, str) and v and v.isascii()
                    and all(c.isalnum() or c in "-_" for c in v)
                    for v in asdict(self).values())
                and allowed.get(self.operation) == self.limits
                and current == (self.candidate, self.baseline))

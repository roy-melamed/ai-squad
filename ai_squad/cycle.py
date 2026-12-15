"""One scheduler tick. Adapters retain responsibility for policy and evidence."""

from dataclasses import dataclass
from typing import Callable

from .reconcile import Change, Confirmation, Eligibility, Operation, Reconciler, Reservation


@dataclass(frozen=True)
class Readback:
    """Assigned-session evidence. A terminal result may itself be a hold."""

    turn: str
    receipt: str
    result: str = ""


def cycle(
    store: Reconciler,
    eligible: Callable[[Change], Eligibility | None],
    send: Callable[[Reservation], None],
    readback: Callable[[Reservation], Readback | None],
    *,
    limit: int = 1,
) -> dict[str, list[str]]:
    """Read receipts before work. Missing evidence never permits another send.

    The adapter must correlate the unique reservation with the native session,
    turn and final evidence. Settling a notification grants no workflow rights.
    """
    report = {name: [] for name in ("sent", "received", "settled", "waiting", "errors")}
    busy = set()
    reserved = {}
    for job, state in store.active():
        if state == "reserved":
            reserved[job.operation] = job
            continue
        busy.add(job.operation.issue)
        try:
            proof = readback(job)
            if not proof:
                report["waiting"].append(job.id)
                continue
            receipt = Confirmation(job.id, job.target, proof.turn, proof.receipt)
            if not store.confirm_receipt(receipt, lambda j, c: j == job and c == receipt):
                report["errors"].append(job.id)
                continue
            if state != "received":
                report["received"].append(job.id)
            if proof.result:
                result = Confirmation(job.id, job.target, proof.turn, proof.result)
                if store.confirm_completion(result, lambda j, c: j == job and c == result):
                    store.acknowledge(job.event)
                    report["settled"].append(job.id)
                else:
                    report["errors"].append(job.id)
        except Exception:
            report["errors"].append(job.id)

    for change in store.pending():
        if len(report["sent"]) >= limit:
            break
        if change.issue in busy:
            continue
        try:
            binding = eligible(change)
            if binding is None:
                continue
            operation = Operation(change.issue, change.kind, change.revision)
            job = reserved.get(operation)
            if job is None:
                job = store.reserve(operation, event=change.event, target=binding.target,
                                    approval=binding.approval, expected_source=binding.source)
            elif (job.event, job.approval, job.expected_source) != (
                change.event, binding.approval, binding.source,
            ):
                raise ValueError("conflicting reservation evidence")
            elif job.target != binding.target:
                job = store.rebind(job, binding.target, lambda _: eligible(change))
                if job is None:
                    continue
            if store.deliver(job, lambda _: eligible(change), send):
                report["sent"].append(job.id)
                busy.add(change.issue)
                store.acknowledge(change.event)
        except Exception:
            # A transport error is uncertain. A late receipt can still settle it.
            report["errors"].append(change.event)
    return report

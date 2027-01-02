# Periodic reconciliation

Open a `Reconciler(path, project)` per configured project. Use a private directory for
the database and its SQLite sidecars. `ProjectIdentity` binds the source site and
immutable project ID to the repository identity and root. Reusing a database with
another identity raises an error. Configuration and adapters supply workflow and
role mappings, approval references, accounts, limits, and live session discovery.

The scanner reconciles active operations and current work on each tick. Its adapter
normalizes changes, decisions, and results into `Change` records with stable event
IDs, immutable issue IDs, and current issue revisions. Feed ordered pages with an
opaque cursor that advances on new input. The scanner supplies the effective current
revision for each event, including late observations, so older data cannot roll back
the current issue. A false `intake` result means another scanner advanced the cursor.
Conflicting content for an existing event ID rolls back the page. Acknowledge an
event after its handling is durable. Pending events replay after a restart.

```python
from ai_squad.reconcile import Reconciler


def periodic_scan(config, adapter):
    store = Reconciler(config.state_path, config.project)
    for reservation, state in store.active():
        if state == "sending":
            store.hold_uncertain(reservation)
        if state != "reserved":
            receipt, result = adapter.read_native(reservation)
            if receipt is not None:
                store.confirm_receipt(receipt, adapter.verify_receipt)
            if result is not None:
                store.confirm_completion(result, adapter.verify_result)

    cursor = store.cursor()
    next_cursor, changes = adapter.read_changes(cursor)
    if not store.intake(cursor, next_cursor, changes):
        return

    for change in store.pending():
        # The planner reconciles current work and reserves eligible actions.
        # Deferred input stays pending. Unknowns use report_unknown once per
        # subject and reason, with resolve_unknown when the condition clears.
        if adapter.plan_and_record(store, change):
            store.acknowledge(change.event)

    for reservation, state in store.active():
        if state == "reserved":
            try:
                store.deliver(reservation, adapter.check, adapter.send)
            except TimeoutError:
                if store.report_unknown(reservation.id, "delivery uncertain"):
                    adapter.report_uncertain(reservation.id)
```

The planner calls `reserve` with an `Operation`, the source event ID, the approved
revision reference, and the verified `SessionIdentity`. An operation key binds the
issue, action, revision, and optional request ID or workflow generation. Repeated
planning must reuse the same reservation evidence. For a workflow transition,
reserve its own operation with the expected source state and use native state
readback as evidence. For a stale binding, discover and verify the project-owned
replacement before reserving. An existing reservation tied to a stale session
stays gated until its binding can be verified.

`adapter.check` returns `Eligibility` only after fresh readback verifies the ordinary
PRD gate and exact digest, current work and dependencies, configured role and live
session, and applicable approval, hold, spending, review, CI, QA, acceptance, and
release rules. It checks the current native source state for transitions. For a
human decision it verifies the outstanding request, authorized author, exact
candidate and operation, and preserves denials. Return `None` for anything
unverified, stale, foreign, busy, or blocked. The module compares the returned
binding with the reservation and checks the current ingested issue revision.

Delivery commits the sending claim before calling the adapter. The adapter passes
the reservation ID as the correlation ID and disables automatic send retries. A
crash after the claim or an uncertain send permits native readback only. Native
receipt and result verifiers check the correlation ID, exact target, stable native
evidence, and required evidence for the operation. A completion requires a verified
receipt first. `check` and the confirmation verifiers run under the SQLite write
transaction. Keep these callbacks bounded and read-only, and avoid reentering the
store inside them. A false confirmation or delivery can be inspected using the
native evidence and active reservation state.

For cutover, quiesce the old action path, reconcile in-flight work, and compare a
read-only view of legacy receipts, decisions, holds, and limits with the adapter's
view. Hold ambiguous history and keep original records. Enable one action path per
project. Reconcile reservations created since cutover before restoring any prior
path. A second project or replacement adapter can use the same scanner with its
own configuration and verified native bindings.

## Run one periodic scan

Use one scheduler per project and an exclusive project lock for the full read
and dispatch cycle. The monitor owns its store cursor. Take the cursor before
fetching a complete, validated active inventory. Stop on partial responses.
Use a stable revision that changes when the status, decision or verified
worker result changes. Keep personal data and raw comments in the adapter.

```python
from ai_squad.monitor import observe
from ai_squad.cycle import cycle

before = store.cursor()
rows = adapter.snapshot()  # item -> (status, revision)
unknown = observe(store, rows, active, known, reconcile=initial_recovery,
                  expected_cursor=before)
for status in unknown:
    adapter.notify_unknown(status)
report = cycle(store, adapter.eligible, adapter.send, adapter.readback)
```

The first scan takes a baseline. Only explicitly selected active items enter
initial recovery. Subsequent scans compare changes automatically. The adapter
returns `Eligibility` after checking the current project, decision, PRD,
dependencies, holds and assigned session. Return `None` for unavailable work.
Use the reservation ID for correlation. Return `Readback(turn, receipt)`
from the native session and add a stable result reference for that same turn
after verifying the terminal evidence. Missing or ambiguous evidence prevents
resending. A settled notification can describe a blocked result. It cannot
approve a change, move a ticket, authorize spending or grant release rights.
Check the report's errors and waiting IDs on every scan. Keep existing action
receipts authoritative at cutover and reconcile them again before rollback.

## Route verified work

Configure the active stage names, human-only stage names and agent roles
per project. Read the current owner from the work record. Call
`ai_squad.routing.route` with these values and the current verification,
dependency, hold, unresolved receipt and busy flags.

Both routes require a configured active technical stage. Use fresh inputs
in the cycle's eligibility callback, including when it runs again before
delivery. In a worker-dispatching cycle, bind an `active` worker operation
to the verified owner. Pass `unresolved=True` for prior receipts held by an
external worker system. For that case, an `assessment` can bind a read-only
notification to the verified coordinator. In a cycle that also queues worker
changes, give the notification its own stable event ID and operation kind,
and return no binding for the unresolved worker change.

### Coordinator-only monitor

A notification-only monitor binds both `active` and `assessment` events to
the configured, verified coordinator session. All its queued events are
notifications, including normal active-work notifications. The current
work-record owner still participates in route eligibility. Keep external
worker operations and their holds in their own action store. Confirming a
notification settles only that notification. The external store remains
authoritative for worker receipts, holds and any later action. Explicit
policy holds and human-only stages block both notification routes.

### Uncertain deliveries in the same ledger

Recover the original reservation through `cycle(..., readback=...)` after
restart. The cycle reads `sending`, `held` and `received` reservations before
consulting eligibility for pending events. The adapter checks the original
target and reservation correlation in the native session. Return `None`
while evidence is unavailable, `Readback(turn, receipt)` once receipt is
verified, and include the verified result for the same turn to settle.
Settlement acknowledges the original event. The receipt can arrive in one
scan and the matching result in a later scan or after another restart.

Use this readback path for the original operation. Same-issue events are
skipped for that scan, and the transactional issue fence prevents another
claim while the original reservation is sending, held or received. The
uncertain worker delivery and any coordinator notification for the same
receipt require zero replays. Other eligible issues can proceed.

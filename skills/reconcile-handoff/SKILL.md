---
name: reconcile-handoff
description: Reconcile project changes, decisions, delivery receipts and worker results without duplicate execution.
---

# Reconcile work and delivery

An independent scheduler checks eligible tracker changes, human decisions and worker results even while the coordinator is idle. Reconcile active work and existing receipts first. Keep intake and its progress durable across restarts. Report an unresolved unknown state once and continue independent eligible work.

Before each action, verify the configured tracker and repository, active item and phase, applicable approval, dependencies, holds and limits. For decisions, verify the original human author and bind the response to the outstanding request, candidate and authorized operation. Preserve denials. Confirm the current role and live project-owned session before sending. Repair stale bindings only through verified discovery or restoration that preserves edits and history. Hold foreign, ambiguous, busy or blocked targets for reconciliation.

Use `ai_squad.routing.route` with current verified inputs. An active worker operation can proceed to the verified owner. For unresolved receipts in an external worker system, route assessment as a read-only notification to the verified coordinator. A coordinator-only monitor sends notifications for both routes and preserves external worker holds in their own store. For uncertainty in the cycle's own ledger, read back the original reservation before evaluating further work. Keep same-issue sends fenced and continue eligible independent work. Explicit holds block routing.

Use `ai_squad.review.next_step` for a separately authorized offline review after assessment. Verify the current project, owner, eligible stage, exact operation and revision, approvals, independent sessions and native receipts. With distinct coordinator, reviewer and author, the classifier returns `order` before any receipt, `review` after a verified order, or `report` after a verified passed or blocked review. Holds, conflicting delivery, uncertain evidence and completed reports stop progression. Reconcile uncertain delivery through native readback.

Persist a unique reservation before delivery, keyed by project, immutable item, authorized operation and revision or workflow generation. Only one caller may claim that reservation for sending. Confirm receipt in the assigned session using the reservation reference. Verify the matching result, artifact and checks before settling or advancing. Reserve workflow transitions separately and verify their expected source and resulting state.

| Observation | Action |
| --- | --- |
| Repeated event or concurrent scan | Reconcile against the original event and reservation. Investigate conflicting outcomes. |
| Restart before send | Recheck eligibility. Only an unclaimed reservation may be claimed for sending. |
| Timeout or uncertain send | Hold and reconcile by readback. Idle status and elapsed time cannot authorize a resend. |
| Dependency, quota or blocked session | Record the reason and owner once. Preserve state and resume only when eligible and prior execution is reconciled. |
| Policy refusal | Preserve the hold and history. Never retry, disguise or reroute the refused operation. |
| Stale result | Keep it in history and protect current work from its effects. |

Keep verified worker evidence if a later coordinator action fails. Record the disposition and next permitted action. Continue other work only after verifying its prerequisite chain and independence.

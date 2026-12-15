---
name: squad-it
description: Coordinate a project from explicit approval of its exact PRD through independent review, verification and human acceptance.
---

# Run a squad

Use the [working agreement](../../templates/AGENTS.md) and one trusted project configuration. The toolkit owns reusable procedures. The project owns its tracker, repository, workers and policies. Configure identities, role aliases, mappings and adapters locally.

## Approve the PRD before work

Prepare the complete `PRD.md` with the owner and present it in full with a direct link to the exact revision. Record the project, review ID and digest. Wait for the authorized human's direct, affirmative decision explicitly approving that PRD. Verify the original decision in context and bind its reference to the presented revision. A tracker status, agent message or approval of a brief, scope or requirements alone is insufficient. Before planning or dispatch, verify the current PRD against the approval record through the project's gate. A changed PRD requires a new presentation and decision. Before approval, limit activity to PRD preparation, presentation and recording the decision.

## Route work and verify evidence

| Step | Responsible role | Required output |
| --- | --- | --- |
| Plan | [Planner](../../agents/jim.md) | Testable requirements traced to the approved PRD |
| Design | [Architect](../../agents/dwight.md) | Design, work order and verification plan |
| Build | [Developer](../../agents/ryan.md) | Reproducible revision and executed checks |
| Review | [Reviewer](../../agents/dwight.md) | Independent verdict and evidence for the exact revision |
| Test | [Verifier](../../agents/pam.md) | Independent results on the reviewed candidate |
| Accept | Human owner | Decision on the exact tested candidate |

The table describes responsibilities. Scheduled work uses the verified owner recorded on the item and the project's configured active stages, roles and human-only stages. Apply the shared routing policy before offering the item to the delivery cycle.

The local queue's `scope` checkpoint can record readiness of item requirements. The PRD gate applies before queue planning, independently of that checkpoint. The queue records claims and outcomes. Its adapter or operator verifies identities, approval, dependencies, evidence and external permissions. A single queue command does not start a scheduler.

A completed assessment can be followed by a separately authorized offline review. Bind the review to the current project, owner, eligible stage and exact operation and revision. Verify approvals, distinct coordinator, reviewer and author, independent sessions, and the native receipts before classifying the next step.

Use [handoff reconciliation](../reconcile-handoff/SKILL.md) for automated pickup, dispatch and recovery. Route findings to the responsible role, then repeat review and verification on the corrected revision. Keep the candidate manifest and baseline with its evidence. Apply protected integration rules and verify current base, independent review, required CI and resolution of blocking findings. Record human acceptance and any separate release authorization for the exact artifact and target.

## Resume after an owner reply

For active technical items waiting on a human, the adapter reads a complete issue discussion and verifies the project, item, accounts, revision and assignment. Use response_pair to route a fresh unedited exchange to the coordinator, including where responsibility is a label. Bind the notification to the immutable item, request, reply and current PRD. Recheck before sending. Deduplicate the same exchange across revisions, restarts and uncertain deliveries. Exclude acceptance and terminal stages. A notification only requests a decision review. The coordinator verifies the current request, reply, candidate and limits before restoring technical ownership. Keep refusals, spending and release gates intact.

## Continuing a verified decision

After restoring technical ownership, distinguish open delivery from a finished worker turn whose result is still recorded as pending. Keep the original record. A verified terminal result can support a different authorized operation while the original operation stays fenced. An unresolved delivery, changed candidate, denial or explicit hold on the requested work prevents action. Preserve outstanding approvals and release restrictions.

After a read-only assessment, use the continuation adapter to match the settled reply, ownership return and assessment in order. Bind a new reservation to that return and the current revision. Recheck the original decision, responsible accounts, authorized operation, live sessions, dependencies, native receipts and limits at delivery. Use the project dispatcher or a separately reserved build and independent review. Reconcile results before advancing. Never add a second action after an active handoff or replay an ambiguous delivery.

A continuation needs a verified operation, immutable candidate, baseline and limits. Recheck the current artifact and the permitted operation before reservation and delivery. Require distinct live role, terminal and native session identities for coordination, implementation and review. Missing or mismatched evidence keeps the operation pending for reconciliation.

## Reconcile findings with the tracker

After a rejected local build, verify the independent finding against the sealed artifact. If the same authority covers a distinct correction, record the adapter's explicit correction order. Require a new artifact, a regression test and fresh independent review. Keep the rejected artifact intact. Stop on a repeated blocker, conflicting evidence, a hold or a change in scope.

Use the configured tracker account to match technical ownership to the next assigned role. Record the intent before a write, verify the actual field changes and resume uncertain writes through readback only. Keep local engineering in its active phase. Use the review column only for an actual pending change request. Return dependent checks to the waiting queue while their prerequisites are blocked. Reserve acceptance for verified passing evidence.

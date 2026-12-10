---
name: squad-it
description: Coordinate an engineering team from an approved brief through planning, design, implementation, independent review, verification and human acceptance.
---

# Run a squad

Use this procedure with a shared work record. A text file, a tracker or the optional local queue can hold it. Start with the [coordinator profile](../../agents/michael.md), [working agreement](../../templates/AGENTS.md) and a project definition.

## Establish the scope

Find the current brief and the owner’s recorded decisions. If a consequential choice is missing, use [product discovery](../product-discovery/SKILL.md). Record the approved source version and distinguish active, deferred and retired work. Do not assume a filename, status or assignee proves approval.

Identify the responsible role, actual recipient and authority for each action. Confirm the required evidence, integration permissions and any delivery gates. A role name is a routing label. Verify identity separately when a decision depends on it.

## Route one step at a time

| Step | Who acts | Required output | Next step |
| --- | --- | --- | --- |
| Plan | [Planner](../../agents/jim.md) | Requirements, examples, dependencies and exclusions | Human scope decision |
| Scope | Owner | Recorded approval or requested revision | Design or plan |
| Design | [Architect](../../agents/dwight.md) | Design, work order and verification plan | Build or return a scope gap |
| Build | [Developer](../../agents/ryan.md) | Reproducible revision, change reference and check results | Review |
| Review | [Reviewer](../../agents/dwight.md) | Exact-revision verdict, findings and evidence | Test or rework |
| Test | [Verifier](../../agents/pam.md) | Independent report on the reviewed candidate | Human acceptance or rework |
| Accept | Owner | Decision on the tested revision | Close or request a new build |

Use the same role in design and review only when independent of implementation. A reviewer, developer and verifier must be distinct for a given change. A team may assign different people to design and review.

## Dispatch and reconcile

1. Read changes in the active work set. For each candidate, verify current scope, prerequisites, holds and any earlier claim. If the project uses a tracker, match configured states to their actual meanings. Surface an unknown state once and withhold action on affected items.
2. Choose an unclaimed task. Record a unique job, item, phase, intended recipient, approved source, revision or baseline, constraints, evidence needed and expected reply. Reserve before sending. A duplicated notification must refer to the same job.
3. Give the worker only the relevant profile, project context and assignment. Keep credentials and owner permissions out of the handoff. A worker reports one of `pass`, `changes`, `blocked` or `refused` with an evidence reference.
4. Inspect the result and the underlying artifact. Verify role, job, revision and any required checks before recording a pass. A missing receipt, timeout or repeated event goes through [handoff recovery](../reconcile-handoff/SKILL.md).
5. Record the next state and responsible role. Continue with the next eligible item. Pause when all remaining work is waiting on a known dependency or person.

## Handle corrections and releases

Return scope changes to planning. Route review findings or failed verification to development with a reproduction. A changed revision requires fresh review and testing. Investigate a recurring failure before attempting the same fix again.

Use the project’s protected integration procedure when applicable. Check the exact revision, current base, independent review, required checks and unresolved findings. If an integration produces different content, capture and verify the new candidate under the project’s review rules. Keep a combined candidate’s manifest and baseline with its evidence.

Record meaningful milestones once and link the source of truth. Preserve historical decisions. On closeout, reconcile each active item against the accepted deliverable. Retire omitted work reversibly, and reopen it only after a new owner decision. Acceptance does not grant release permission. Obtain separate approval for a specific artifact and target before any deployment.

## Using the optional queue

Follow the adapter contract in `docs/adapters.md` in the toolkit repository. The queue records phase changes and decisions. The operator or adapter must verify dependencies, identities, actual evidence and external permissions. Running one queue command never starts a background scheduler.

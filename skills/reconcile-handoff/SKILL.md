---
name: reconcile-handoff
description: Reconcile a missing, repeated, interrupted or refused handoff with the original job and its evidence before allowing more work.
---

# Reconcile a handoff

Find the original job, item, phase, revision, assigned worker and delivery record. Keep the worker’s outcome separate from any later coordinator response. Use durable evidence from the assigned session or execution, including the exact recipient, request and result identifiers when available.

| Observation | Action |
| --- | --- |
| No reply or a timeout | Keep the reservation. Check for receipt, running work, partial edits and a final artifact. |
| Repeated notification | Match the original event and job. Do nothing twice. Investigate conflicting outcomes. |
| Reported success | Verify the artifact, checks and revision independently before advancing. |
| Ordinary dependency failure | Record the missing dependency and owner. Resume only after resolution and confirmation that prior execution stopped. |
| Rate or quota limit | Preserve the assigned session and work. Wait for a reset signal, check for partial results and avoid duplicate submission. |
| Policy refusal | Record the structured terminal event once. Keep the item and dependent work on hold. Never retry, disguise or redirect the refused activity. |
| Stale result | Preserve it in history. Do not apply it to newer work. |

If the worker succeeded but the coordinator’s follow-up failed, preserve the worker’s result. A trusted completion callback can record the follow-up with the original job, coordinator session and turn. A quoted error in normal text is insufficient.

Before continuing independently, check the full prerequisite chain, current authorization, relevant holds, recipient availability and existing reservations. Skip any item whose independence is uncertain. Only an authorized dispatcher can submit work. When the runner cannot verify the recipient or apply these checks at delivery, leave the assignment queued.

Record the disposition and next permissible action. Do not erase a hold to empty a queue. The bundled queue allows retirement of refused items and requires new authorization to consider any future scope.

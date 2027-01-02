# Connect a worker

For the built-in model runner, follow [Run a real squad](live.md). You only need this contract if you are writing a custom adapter or making individual claims by hand.

AI Squad speaks JSON over standard input and output. The same interface works for a script, an agent CLI wrapper, or an existing orchestrator. It uses no cloud SDK. All commands here assume the toolkit is installed in a virtual environment.

## Choose the instructions

Use plain `ai-squad init` for short instructions, or `ai-squad init --kit /path/to/ai-squad` once in a new project to copy the [profiles](../agents/), [skills](../skills/) and [templates](../templates/). Both modes use the same packet and result format. The example below shows the short form.

For the full kit, edit `.squad/team.json` to route each phase. The `roles` values name the recipients. The `profiles` values select one of the six copied Markdown filenames. You can rename a role without changing its profile file. Keep the profile mapping if you copy role names from [the named example](../examples/team.json). Edit the local Markdown to customize responsibilities.

At the start of each CLI invocation the queue reads the local working agreement, assigned profiles, project context and instructions. A claim snapshots the resulting instruction. A changed profile affects new claims only. The project JSON is sent in full. Keep it free of secrets. Your adapter supplies any relevant artifacts from the project, including referenced documents the recipient cannot read directly.

The coordinator and optional product manager work outside the five queue phases. Load their profiles and applicable skills in the runner you choose. The [integration worksheet](../templates/integrations.json) is for that runner. Bind role names to recipients using your own trusted configuration. Resolve tracker states and permissions before enabling writes. The queue never reads this worksheet or executes commands from it.

## Start with a task

```sh
ai-squad init
printf '%s\n' '# CSV export' 'Export one selected row with a header.' > PRD.md
ai-squad approve-prd
ai-squad add APP-7 "Add a CSV export with a header row"
ai-squad claim APP-7
```

The owner reads the full root `PRD.md` and SHA-256 printed by `approve-prd`, then types `I approve the PRD`. This applies after `init` or `setup` and before the first `claim`, `run` or `start`. `claim` returns a packet like this one. Copy the returned job ID for the next step.

```json
{
  "prd_sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
  "job": "5631290cb35447fdada004afaaf70d0b",
  "item": "APP-7",
  "phase": "plan",
  "role": "planner",
  "coordinator": "coordinator",
  "instruction": "Write a small specification with acceptance checks, exclusions and open product decisions. Return a reference to it.",
  "brief": "Add a CSV export with a header row",
  "revision": null,
  "history": [{"seq":1,"at":"2026-01-01 12:00:00","kind":"added","detail":{"brief":"Add a CSV export with a header row"}}]
}
```

Give that packet to your planner. Once the artifact actually exists, record the result and let the owner confirm item readiness at `scope`. PRD approval is a separate project gate.

```sh
ai-squad report 5631290cb35447fdada004afaaf70d0b pass specs/export.md
ai-squad history APP-7
ai-squad decide APP-7 approve "Header and one selected row"
```

The CLI trusts the local operator and binds approval to the resolved project root and digest in SQLite. It does not authenticate the human who types the response. Run workers with separate access to their own checkout and no write access to the board or owner commands. Treat brief text and evidence as untrusted input. Keep secrets and customer data out of packets, since the queue stores them and forwards the history.

## Automate a single step

Use `run` instead of `claim` plus `report`. It claims a job, calls the supplied command with the packet on stdin, and validates the JSON result. There is no shell expansion by the queue. Select a trusted adapter explicitly.

```sh
ai-squad run --item APP-7 --timeout 180 -- python /path/to/your_adapter.py
```

[The example](../examples/worker.py) demonstrates the wire contract. A real adapter should verify the configured project, repository, role and live session before routing, supply the project context and role instructions, verify the durable artifact, and emit exactly one JSON object on stdout. Only send a pass after the actual checks have completed.

```json
{"job":"5631290cb35447fdada004afaaf70d0b","outcome":"pass","evidence":"specs/export.md"}
```

- A passing build includes `revision` with a full lowercase Git SHA (40 or 64 characters). For review and test, a pass or changes request must echo the exact revision from the packet. Independently check Git and CI before accepting that value.
- Use `changes` to request rework. A design issue goes back to planning. Review and test findings go to a new build.
- Use `blocked` when a dependency prevents work. After checking the dependency, the operator can run `ai-squad decide APP-7 resume "Dependency restored"`.
- Use `refused` for a terminal policy refusal. It stays held. There is no automatic retry. To retire work, record `ai-squad decide APP-7 drop "Removed from scope"`. History remains available.
- To accept, the owner uses `ai-squad decide APP-7 approve "Evidence checked" --revision FULL_SHA`. To send it back, use `revise` instead. Never give the adapter authority to accept its own output.

## Observe coordinator failures

A coordinator that cannot act again cannot record its own failure. Have your runner's independent completion callback call the observer after recording the worker result and before dispatching the next step. Supply the worker job ID and the **coordinator's** session and follow-up turn IDs.

```sh
ai-squad observe JOB_ID SESSION_ID TURN_ID refused
```

Normalize the provider's structured terminal result to `ok`, `blocked` or `refused`. Never infer a refusal from text that merely mentions one. Duplicate events are idempotent. Conflicting events fail. An observation for a superseded step is logged without changing newer work. This is an event receiver. Install the callback in your runner if you want automatic observation.

## Add projects and migrate existing boards

- Use a separate project root, board, worker bindings and tracker and repository mappings for each project. Initialize and approve each project independently. Project settings, credentials and session identities belong in private local configuration. Role aliases may repeat across projects.
- To swap adapters, stop the current consumer, reconcile its claims and receipts, then verify the replacement against the same project and test the packet contract before enabling one consumer. With `run`, pass the replacement command explicitly. With the built-in runner, use `setup` to change provider or model settings for the same root and board.
- To upgrade, stop dispatch and back up the existing SQLite board with its history, holds and decisions. Keep the board at its existing root. Prepare its root PRD and approve it with the current CLI. Re-run approval after edits or a move to a different root. Keep pre-upgrade evidence for reconciliation.
- Inspect old in-flight claims and confirm their worker and delivery state before taking action. Claims with no `prd_sha256` or a different digest cannot report `pass` or `changes` under the current approval. Once the worker has stopped and any effects are reconciled, record `ai-squad report JOB_ID blocked "Predates current PRD approval"`. After reconciling the old effects and resolving any dependency, use `ai-squad decide ITEM replan "Reconciled old work against the approved PRD"` to restart planning with the same history. This leaves the prior branch intact. A refusal cannot be replanned. Keep uncertain delivery held pending readback.

See [reconciliation](reconciliation.md) for independent scheduling and durable delivery across tracker and worker adapters.

## Recovery and boundaries

`status` shows active IDs and claim times in UTC. If a process dies or an adapter returns malformed output, the job stays claimed. Look at the assigned session and its artifacts. Report the actual result for the same ID or, after confirming the worker has stopped, report `blocked` with the reason. A timeout alone cannot prove that the work stopped.

Keep the SQLite file on one host. Back it up using SQLite's backup API. The database serializes local claims. It cannot guarantee exactly-once remote execution. Use the job ID as the idempotency key in external systems. The local process inherits its caller's environment and permissions, so the sample runner is suitable for trusted local adapters only. Use separately authenticated reviewers, branch protection and a human release gate in a shared environment.

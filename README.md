# AI Squad

**Give a team of coding agents one queue, a clear handoff, and two places to stop for a human.**

A developer finishes a change. The reviewer needs the exact commit, the approved scope, and the test results. If the coordinator crashes halfway through, a second worker shouldn't start the same job. AI Squad keeps that state in a local SQLite file and passes one JSON packet to each worker.

[Try it](#run-the-demo) · [Connect your agents](docs/adapters.md) · [See the URL shortener it came from](projects/url-shortener.md) · [MIT license](LICENSE)

## Run the demo

Use Python 3.10 or newer. No accounts, API keys, containers, or third-party runtime packages are required.

```sh
git clone https://github.com/roy-melamed/ai-squad.git
cd ai-squad
python -m ai_squad demo
```

The demo simulates two work items in a temporary directory. A coordinator receives the same refusal twice. That item stays on hold while a second moves from planning through independent verification.

```text
DOC-1   duplicate refusal event -> one hold, no redispatch
APP-2   planner      plan    -> scope
APP-2   owner        scope   -> design (simulated)
APP-2   architect    design  -> build
APP-2   developer    build   -> review
APP-2   reviewer     review  -> test
APP-2   verifier     test    -> accept
APP-2   waiting for a human to accept the tested revision
```

## How work moves

```mermaid
flowchart LR
  P[Plan] --> S{Owner approves scope}
  S -->|Yes| D[Design]
  S -->|Revise| P
  D --> B[Build]
  B --> R[Review commit]
  R -->|Pass| T[Test same commit]
  R -->|Changes| B
  T -->|Fail| B
  T -->|Pass| A{Owner accepts}
  A -->|Revise| B
  A -->|Yes| C[Closed]
  classDef owner fill:#ffe4ba,stroke:#a65d10,color:#271704
  class S,A owner
```

A coordinator selects ready work and passes it to the configured role. A worker returns evidence. The owner approves scope before design and accepts a specific tested revision at the end. Acceptance changes the local record only. The toolkit never merges or deploys anything.

## Try a persistent board

Run these from the clone. Each `run` executes one step. The included worker is a deterministic example that returns fictional evidence. Use a scratch board for it.

```sh
python -m ai_squad --root sandbox init
python -m ai_squad --root sandbox add CSV-1 "Export the selected row as CSV"
python -m ai_squad --root sandbox run -- python examples/worker.py
python -m ai_squad --root sandbox status
```

The item now waits at `scope`. A second `run` prints `null`. Record the scope decision and inspect the next handoff.

```sh
python -m ai_squad --root sandbox decide CSV-1 approve "One selected row, including column names"
python -m ai_squad --root sandbox run -- python examples/worker.py
python -m ai_squad --root sandbox history CSV-1
```

For another project, install this checkout with `python -m pip install .` in a virtual environment. Then run `ai-squad init` in that project's directory. Edit `.squad/team.json` to name your roles and set their instructions. [The original team's names](examples/team.json) are optional.

| What can go wrong | How the queue responds |
| --- | --- |
| Two workers race for a job | A SQLite transaction records one claim. |
| A model repeats a terminal event | The session and turn identify the observation. A duplicate has no second effect. |
| A worker exits without a valid reply | The job remains claimed for reconciliation. Check its history before reporting an outcome. |
| Review or verification asks for changes | A new build clears the old revision. Review and verification run again. |
| A provider refuses one item | The item stays held. Other items can still advance. |

## Where this fits

This is the portable core of a workflow I used with Herdr, OpenCode, Jira and GitHub. It generalizes the handoff and decision rules into a standalone tool. The original squad built the [URL Shortener API](https://github.com/roy-melamed/url-shortener-api) before I packaged this version.

Bring your own model or agent runner using the [adapter contract](docs/adapters.md). The queue records what trusted callers report. It cannot authenticate an agent, prove a test ran, or enforce repository permissions. Keep the owner commands and real release permissions outside worker access.

## Development

```sh
python -m unittest discover -s tests -v
python -m ai_squad --help
```

The tests use temporary boards and local subprocesses. Contributions should include a reproduction for any changed handoff, failure or recovery rule.

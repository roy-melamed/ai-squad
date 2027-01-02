# AI Squad

> **This is my first squad. [AI Squad V2](https://github.com/roy-melamed/ai-squad-v2) has replaced it** and is the one I use and work on now. V2 takes its work straight from Jira, tests and reviews each change, and tries the result in a real browser before a person approves it. This repository stays as a kit you can run locally with your own models, and as the record of how the first team worked.

**Choose your models, give the squad a task and review a real Git branch.**

Start with a complete PRD approved by the project owner. A planner derives acceptance checks, a developer implements the approved work, and separate reviewers and testers check the result. You decide what to build and whether the evidence is good enough to accept it.

The built-in runner calls a chat model for each phase and saves the results locally. A Python coordinator owns the queue. Each role gets a fresh request with its own instructions. Use one model or choose different models for different phases on the same endpoint. No integration code is required.

[Run a real task](#run-a-real-task) · [Try the sample project](docs/live.md#try-the-calculator) · [Meet the agents](#meet-the-agents) · [Project case study](projects/url-shortener.md) · [MIT license](LICENSE)

## Run a real task

You need Python 3.10+, Git with a commit identity, and a chat model that can return JSON. Choose a locally running Ollama model, an OpenAI API model, or a compatible Chat Completions endpoint. For automated checks, have a local Docker image with your test dependencies. You can also verify changes manually.

```sh
git clone https://github.com/roy-melamed/ai-squad.git
cd ai-squad
python -m ai_squad --root ../my-project setup
```

Replace `../my-project` with the root of your own Git repository. Use a project you trust with at least one commit. The wizard asks for your model, editable files, read-only context and verification method. Model calls can cost money. Review the [data and permissions](docs/live.md#what-leaves-your-machine) before using a hosted endpoint.

```sh
# Write the complete requirements in ../my-project/PRD.md first.
python -m ai_squad --root ../my-project approve-prd
python -m ai_squad --root ../my-project add TASK-1 "Fix the incorrect subtotal when quantity is zero"
python -m ai_squad --root ../my-project start --item TASK-1
```

At `approve-prd`, read the full root `PRD.md` and SHA-256 printed by the CLI, then type `I approve the PRD` to approve that revision. Approval is required before the first `claim`, `run` or `start`. After planning, read the acceptance examples. The item’s `scope` checkpoint records readiness for design.

```sh
python -m ai_squad --root ../my-project decide TASK-1 approve "The proposed examples cover the intended change"
python -m ai_squad --root ../my-project start --item TASK-1
python -m ai_squad --root ../my-project status
```

The candidate lives on a separate local branch. Your current checkout and index stay untouched. Review the diff and evidence, then accept the exact tested revision or request changes. Nothing is pushed, merged or deployed automatically.

**New to this?** [Run the included calculator exercise](docs/live.md#try-the-calculator) with three failing checks. The [runner guide](docs/live.md) also covers per-phase models, continuous queue processing, manual testing, optional issue imports and recovery.

## Meet the agents

The names come from the original team. Choose your own display names and routing in [team.json](templates/team.json). The profiles are ordinary Markdown instructions.

| Profile | Responsibility | What you get |
| --- | --- | --- |
| [Michael](agents/michael.md) | Coordination | A clear next assignment, decision or blocker for each item |
| [Product manager](agents/product-manager.md) | Optional discovery | A brief with the smallest useful outcome and explicit exclusions |
| [Jim](agents/jim.md) | Planning | Requirements with observable acceptance checks |
| [Dwight](agents/dwight.md) | Architecture and independent review | A design, then a verdict on the exact implementation revision |
| [Ryan](agents/ryan.md) | Development | An isolated change, revision and check results |
| [Pam](agents/pam.md) | Independent verification | A report showing what passed, failed or could not run |

### Skills

- [Run a squad](skills/squad-it/SKILL.md) covers assignment, handoffs, rework, evidence and closeout.
- [Product discovery](skills/product-discovery/SKILL.md) turns a rough idea into a brief through a short interview.
- [Reconcile a handoff](skills/reconcile-handoff/SKILL.md) handles duplicate events, missing replies, holds and interrupted work.

## Other ways to use the kit

### Option 1 · Use just the Markdown

1. Copy [agents](agents/), [skills](skills/) and [templates](templates/) together into your project. Keep their relative layout so the links still work.
2. Fill in [project.json](templates/project.json) and adapt the [working agreement](templates/AGENTS.md) to your project. Keep any existing project instructions intact.
3. Give the coordinator the working agreement, project context, Michael’s profile and the squad skill. Give each worker its profile, the agreement, relevant project context and a single assignment. Use your runner’s instruction field or load the files as context.
4. Prepare a complete [PRD](templates/PRD.md) from the brief or discovery. Present it in full with a direct link to the exact revision and record the owner’s explicit approval before assigning work. Keep a shared record of assignments and evidence.

A first message for the coordinator might be

> We want people to export one selected row as a CSV file. Start with the smallest useful version. Bring me the complete PRD for approval before assigning planning.

### Option 2 · Simulate the workflow without a model

Use Python 3.10 or newer. Run these commands from the clone. On systems that use `python3` or `py`, substitute that command for `python`.

```sh
python -m ai_squad demo
python -m ai_squad --root sandbox init --kit .
printf '%s\n' '# CSV export' 'Export one selected row with headers in displayed column order.' > sandbox/PRD.md
python -m ai_squad --root sandbox approve-prd
python -m ai_squad --root sandbox add CSV-1 "Export the selected row as CSV"
python -m ai_squad --root sandbox run -- python examples/worker.py
python -m ai_squad --root sandbox status
```

The demo uses a temporary board. It seeds a simulated PRD approval and shows a repeated refusal recorded once while another item proceeds. For the sandbox, read the printed PRD and digest and type `I approve the PRD`. The sandbox example uses a simulated worker with fictional evidence. The first item now waits at `scope`. A second `run` prints `null` until the owner decides.

```sh
python -m ai_squad --root sandbox decide CSV-1 approve "One selected row, including column names"
python -m ai_squad --root sandbox run -- python examples/worker.py
python -m ai_squad --root sandbox history CSV-1
```

For each new project, initialize its own root once, then customize its `.squad/` files, prepare its root PRD and run `approve-prd`.

```sh
python -m ai_squad --root ../my-project init --kit .
```

| Project file | What to customize |
| --- | --- |
| [team.json](templates/team.json) | Map phases to role names, profile files and short assignment instructions. [Original names](examples/team.json) are optional. |
| [project.json](templates/project.json) | Set the goal, approved source, constraints, required checks and evidence location. Everything here goes to workers. |
| [templates/AGENTS.md](templates/AGENTS.md) | Set shared rules for scope, evidence, holds and release authority. |
| [templates/integrations.json](templates/integrations.json) | Optional mapping worksheet for your own runner, tracker and review system. The queue does not activate integrations. |
| [agents/](agents/) and [skills/](skills/) | Edit local profiles and procedures. Skills and coordinator instructions are loaded by you or your runner. |

The initializer refuses to overwrite an existing board. Plain `init` still creates the lightweight configuration. To adopt the kit on an existing board, initialize a separate scratch folder and compare the files first. Follow the [migration and project isolation guide](docs/adapters.md#add-projects-and-migrate-existing-boards) to preserve the database and reconcile active claims.

Each kit-backed worker packet includes the working agreement, the assigned Markdown profile, project context and phase instruction in `instruction`. The other profiles and integration settings stay local. Keep credentials and private data out of the packets and configuration. The [adapter guide](docs/adapters.md) covers custom runners if you prefer your own integration. Use a separate board for simulated work.

## How work moves

```mermaid
flowchart LR
  PRD{Owner approves exact PRD} --> P[Plan]
  P --> S{Owner confirms item readiness}
  S -->|Yes| D[Design]
  S -->|Revise| P
  D --> B[Build]
  B --> R[Review revision]
  R -->|Pass| T[Test same revision]
  R -->|Changes| B
  T -->|Fail| B
  T -->|Pass| A{Owner accepts}
  A -->|Revise| B
  A -->|Yes| C[Closed]
  classDef owner fill:#ffe4ba,stroke:#a65d10,color:#271704
  class S,A owner
```

Discovery happens before planning. The coordinator manages handoffs across all five worker phases. The owner approves the PRD, confirms item readiness and accepts the tested revision. Use the [brief](templates/brief.md), [requirements](templates/requirements.md), [design](templates/design.md) and [evidence report](templates/evidence.md) as starting points.

The queue claims a job atomically. A missing reply leaves the job reserved for investigation. A refusal holds the affected item. Another call can pick an independent item. Your runner must verify dependencies and identities, supply the actual work environment and check evidence. The CLI uses Git commit IDs for revisions. The Markdown workflow can use any immutable artifact identifier.

Project schedulers can use [the shared routing policy](docs/reconciliation.md#route-verified-work) to classify work from the verified owner, configured stages and current gates. Routing applies across configured active technical stages. A verified coordinator can receive read-only notifications about external worker receipts. The delivery cycle recovers its own uncertain reservations through native readback.

Each `run` executes one adapter step. The built-in `start` loop processes eligible items until it reaches a gate or its step budget. Add `--watch 15` to poll while the process is running. Keep human decisions and release permissions outside worker access. For project-scoped scheduling and delivery reconciliation, see [reconciliation](docs/reconciliation.md).

## Where it came from

I used an agent team to build the [URL Shortener API](https://github.com/roy-melamed/url-shortener-api). The [case study](projects/url-shortener.md) shows who wrote the code, what independent review caught and where I made product and acceptance decisions. This kit extracts the reusable parts of that workflow.

## Development

```sh
python -m unittest discover -s tests -v
python -m ai_squad --help
```

To make the `ai-squad` command available from other projects, install the clone with `python -m pip install .` in a virtual environment. Pass the path to the clone as `--kit` when initializing a project with the Markdown files. The tests use temporary boards and local subprocesses.

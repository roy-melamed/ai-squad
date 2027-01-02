# Run a real squad

The CLI makes a fresh model call for each phase. A local process coordinates the queue and writes evidence. Models propose text and files. The runner owns Git and runs a fixed test command. The owner approves the exact PRD, confirms item readiness and accepts the tested revision.

## Try the calculator

Run these commands from the toolkit clone in a POSIX shell. You need Python 3.10+, Git with a configured author, a running model endpoint and Docker with Linux containers. The small [sample](../examples/calculator/) deliberately subtracts instead of adding.

```sh
mkdir ../squad-calculator
cp examples/calculator/*.sh ../squad-calculator/
git -C ../squad-calculator init
git -C ../squad-calculator add sum.sh checks.sh
git -C ../squad-calculator commit -m "Start with a failing addition check"
docker pull alpine:3.21
python -m ai_squad --root ../squad-calculator setup
```

Choose a [provider](#choose-models) and enter an available model ID. Use these answers for the remaining questions.

| Prompt | Answer |
| --- | --- |
| Optional overrides | Press Enter |
| Editable files | `sum.sh` |
| Read-only context | `checks.sh` |
| Local image | `alpine:3.21` |
| Test command | `sh checks.sh` |
| Save settings | `y` |

```sh
cat > ../squad-calculator/PRD.md <<'EOF'
# Calculator addition
Update only sum.sh to print the sum of two integer arguments followed by a newline.
For 9 and 4 expect 13, for 0 and 3 expect 3, and for -5 and 2 expect -3.
Keep checks.sh unchanged.
EOF
python -m ai_squad --root ../squad-calculator approve-prd
python -m ai_squad --root ../squad-calculator add SUM-1 "Implement integer addition in sum.sh for two command-line arguments. Print their sum followed by a newline. For 9 and 4 expect 13. For 0 and 3 expect 3. For -5 and 2 expect -3. Keep checks.sh unchanged."
python -m ai_squad --root ../squad-calculator start --item SUM-1
```

Read the full PRD and SHA-256 when prompted and type `I approve the PRD` before starting. After planning, confirm item readiness if the requirements match the approved PRD. You can use `decide SUM-1 revise "Describe the missing behavior"` to send it back.

```sh
python -m ai_squad --root ../squad-calculator decide SUM-1 approve "All three examples are correct. Fix only sum.sh and preserve checks.sh."
python -m ai_squad --root ../squad-calculator start --item SUM-1
python -m ai_squad --root ../squad-calculator history SUM-1
```

Each completed step prints its evidence path. Open the files in the project’s `.squad/runs/` directory. The test report includes the pinned image, command, exit code and local log filename. Check that the log shows `3 addition checks passed` and the item is at `accept`. Replace `FULL_SHA` below with the exact revision from the report.

```sh
git -C ../squad-calculator diff HEAD FULL_SHA
python -m ai_squad --root ../squad-calculator decide SUM-1 approve "Checked the change and all three examples" --revision FULL_SHA
```

This closes the local item. Integrating the branch into your project is a separate decision. There is no automatic push, merge, release or deletion.

## Choose models

Start with `python -m ai_squad --root ../my-project setup`. Use a trusted project and a model that supports JSON object output through Chat Completions. Run setup again between tasks to change the provider, models or checks. Stop any running watcher before changing settings.

| Provider | What you supply |
| --- | --- |
| `ollama` | A local [Ollama server](https://docs.ollama.com/api/openai-compatibility) and an installed chat model. Run `ollama list` to see model IDs. The API base is `http://127.0.0.1:11434/v1`. |
| `openai` | An available [Chat Completions](https://platform.openai.com/docs/api-reference/chat/create) model and `OPENAI_API_KEY` in the current environment. This uses billed API access. |
| `compatible` | A trusted compatible base URL including its API prefix, such as `http://127.0.0.1:8080/v1` for a local server. Set `AI_SQUAD_API_KEY` only when needed. Remote URLs require HTTPS. |

All roles share one endpoint. Override any of `plan`, `design`, `build`, `review` and `test` with available model IDs. Separate requests give roles separate context. Using the same model for every role does not provide independent human review.

Model quality matters. In a local trial a small model wrote a correct addition function, then misread the change during review. The queue held the unchanged rework. If a verdict conflicts with the log, inspect the branch and the test coverage. Choose a capable reviewer and verifier during setup. A model’s summary alone cannot establish what ran.

For a noninteractive setup, replace the example IDs and paths. Repeat `--edit`, `--read` and `--phase-model` as needed.

```sh
python -m ai_squad --root ../my-project setup --provider ollama --model YOUR_DEFAULT_MODEL --phase-model build=YOUR_CODER --phase-model review=YOUR_REVIEWER --edit src/total.py --read tests/test_total.py --image YOUR_LOCAL_TEST_IMAGE --check "python -m unittest discover -s tests"
# Write the complete ../my-project/PRD.md before approval.
python -m ai_squad --root ../my-project approve-prd
```

From a clone, setup automatically copies the Markdown kit to a new board. For an installed CLI, use `ai-squad --root ../my-project setup --kit /path/to/ai-squad` to include it. A pre-existing board keeps its own instructions. Use a new live item for real work. Before the first `claim`, `run` or `start`, the owner must approve the root `PRD.md`. Re-approve after any change to its bytes. See [migration](adapters.md#add-projects-and-migrate-existing-boards) for active claims. The project must have at least one commit and no tracked `.squad` files.

For project-specific context, fill in `.squad/project.json` before adding work. Keep it brief. Include the goal, constraints and required checks. The runner sends this file with each kit-backed request. The Docker command comes from setup alone.

## What leaves your machine

The endpoint receives role instructions, project context, the item brief, recorded item decisions, earlier summaries and the **committed contents** of selected files. Review these first. A compatible endpoint receives the compatible key when set. Do not use a shared key with an untrusted server. Use a local model for private projects if needed.

- Select individual UTF-8 text files relative to the repository root. Use `--read` for context or existing acceptance tests and `--edit` for replacements or new files. The combined input budget is 64,000 bytes. Smaller models may require less. Do not include secrets.
- Model output cannot specify commands, expand the allowed file list, or change the test settings. Check output stays local. The test model receives the configured command and exit code. Inspect raw logs yourself, especially for skipped checks.
- Settings live under `$XDG_CONFIG_HOME/ai-squad` or `~/.config/ai-squad`, associated with the exact project path and local board ID. Keys are read from the environment. The SQLite queue, instructions, evidence and logs are local files. Use a trusted checkout and operating system account. Approval is a trusted local operator action, recorded against the resolved root and PRD digest in the board. Enforce owner access through the OS and keep the board and approval command outside worker control.
- Each item starts from committed HEAD. Do not switch the baseline or edit the candidate branch mid-run. The developer creates a local `codex/squad-*` branch using a separate Git index. Uncommitted changes are excluded. Only selected text files can be created or replaced. Rename and deletion are outside this runner’s scope.

## Verification

Use a trusted local Docker image with `/bin/sh`, `cp` and your dependencies already installed. Setup pins its image ID. The runner checks the candidate before review and repeats the checks in a fresh workspace for verification. Each run copies the committed tree into a disposable workspace, disables networking, runs as a non-root user and limits CPU, memory, processes and time. It does not mount your working checkout or pass the host environment. Use trusted projects only. Containers are not a complete security boundary.

The runner supports regular files, up to 20,000 files and 256 MB of Git blobs. Use manual verification for repositories with symlinks, submodules, excluded private paths, larger trees, external dependencies or a different runtime. A nonzero check cannot become a pass based on a model’s answer.

Without Docker, choose a blank image in the wizard or use `--manual`. The runner stops at `test` after review. Have an independent verifier claim the job, check the exact revision in a separate environment and record the actual evidence using the job ID and revision returned by the queue.

```sh
python -m ai_squad --root ../my-project claim TASK-1
python -m ai_squad --root ../my-project report JOB_ID pass path/to/report.md --revision FULL_SHA
```

Use `changes` for a defect, `blocked` for a missing dependency or `refused` for a policy refusal. A revision change requires another review.

## Import one issue

These optional commands read a snapshot into the local queue. They copy issue text into the selected local project. Sync, tracker writes and PRD approval require separate action. Check the brief before starting a model run. Content from external systems may be untrusted.

```sh
python -m ai_squad --root ../my-project import-issue TASK-1 github "owner/repo#123"
python -m ai_squad --root ../my-project import-issue TASK-2 jira PROJECT-7
```

GitHub uses the authenticated [GitHub CLI](https://cli.github.com/manual/gh_issue_view). Jira Cloud uses the [issue API](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issues/) with `JIRA_CLOUD_ID`, `JIRA_EMAIL` and a read-only `JIRA_API_TOKEN` from your environment. The importer extracts plain text from the description. Check structured details and attachments separately.

## Run a queue and recover

```sh
python -m ai_squad --root ../my-project start --watch 15 --limit 20
```

After PRD approval, leave this process running to poll the local queue every 15 seconds while idle. For live tracker changes and worker events, use a project-scoped integration. See [reconciliation](reconciliation.md). A new CLI invocation resumes from the local database. The step budget is per invocation and defaults to eight. It is not a spending cap. Each eligible phase can incur a model charge. Use `--item` to limit the run to one task. Model requests use a ten-minute socket timeout on localhost and three minutes for remote endpoints. Slow local models may take several minutes per phase.

The queue assumes independently eligible items. Confirm dependencies before adding work. Human gates, active claims and holds are skipped. Other items can advance. A provider refusal stays held with no automatic retry. A malformed response, missing dependency, failed request or unchanged build puts the item on hold. Inspect the evidence before `decide ITEM resume "Dependency resolved"`. If a process dies with a live claim, inspect its revision and evidence before [reconciling the job](adapters.md#recovery-and-boundaries). Never assume a timeout proves non-delivery.

A failed review or check sends findings back to the developer. When you request changes at acceptance, use `decide ITEM revise "Explain what needs correcting"`. To remove an item from active work, use `decide ITEM drop "Reason"`. The old record remains available.

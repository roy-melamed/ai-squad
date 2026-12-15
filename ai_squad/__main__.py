"""Command line interface. Run with python -m ai_squad --help."""
import argparse
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

from .board import Board, initialize
from . import issues, live


def demo():
    with TemporaryDirectory() as root:
        initialize(root)
        board = Board(root)
        try:
            (Path(root) / "PRD.md").write_text("# Simulated queue exercise", encoding="utf8")
            board.approve_prd(board.read_prd()[1], "I approve the PRD")
            board.add("DOC-1", "Write a glossary")
            first = board.claim()
            board.report(first["job"], "pass", "spec/glossary.md")
            for _ in range(2):
                board.observe(first["job"], "example-session", "follow-up-1", "refused")
            print("DOC-1   duplicate refusal event -> one hold, no redispatch")
            board.add("APP-2", "Export a single row to CSV")
            for phase in ("plan", "design", "build", "review", "test"):
                packet = board.claim()
                assert packet["phase"] == phase and packet["item"] == "APP-2"
                head = "a" * 40 if phase in ("build", "review", "test") else None
                result = board.report(packet["job"], "pass", phase + ".md", head)
                print(f"APP-2   {packet['role']:<12} {phase:<7} -> {result['phase']}")
                if result["phase"] == "scope":
                    board.decide("APP-2", "approve", "Example scope decision")
                    print("APP-2   owner        scope   -> design (simulated)")
            print("APP-2   waiting for a human to accept the tested revision")
            print("Temporary board only. No agents, APIs or deployments were invoked.")
        finally:
            board.db.close()


def run_adapter(board, key, command, timeout):
    if command[:1] == ["--"]:
        command = command[1:]
    if not command or timeout <= 0:
        raise ValueError("supply a positive timeout and an adapter command after --")
    packet = board.claim(key)
    if packet is None:
        return None
    if board.verified_prd() != packet["prd_sha256"]:
        raise ValueError("PRD changed before adapter launch. Reconcile the claim")
    # A crash after claim never causes automatic resubmission.
    try:
        proc = subprocess.run(command, input=json.dumps(packet), text=True, encoding="utf8",
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              check=True, timeout=timeout)
        response = json.loads(proc.stdout)
        if not isinstance(response, dict) or response.get("job") != packet["job"]:
            raise ValueError("adapter must echo the claimed job")
        if set(response) - {"job", "outcome", "evidence", "revision"}:
            raise ValueError("unexpected fields in adapter result")
        return board.report(**response)
    except (OSError, ValueError, TypeError, subprocess.SubprocessError) as error:
        raise ValueError(f"adapter outcome uncertain for {packet['job']} "
                         f"({type(error).__name__}). Check history before reporting") from None


def parser():
    root = argparse.ArgumentParser(prog="ai-squad", description="Run an evidence-based team queue.")
    root.add_argument("--root", type=Path, default=Path.cwd(), help="project folder")
    commands = root.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="simulate handoffs using a temporary board")
    setup = commands.add_parser("setup", help="configure real model calls for a Git project")
    setup.add_argument("--provider", choices=("ollama", "openai", "compatible"))
    setup.add_argument("--model", help="default chat model ID")
    setup.add_argument("--phase-model", action="append", default=[], metavar="PHASE=MODEL")
    setup.add_argument("--base-url", help="compatible API base URL including /v1")
    setup.add_argument("--edit", action="append", default=[], help="editable file, repeatable")
    setup.add_argument("--read", action="append", default=[], help="context file, repeatable")
    setup.add_argument("--image", help="locally installed Docker test image")
    setup.add_argument("--check", help="fixed command inside the disposable test container")
    setup.add_argument("--manual", action="store_true", help="pause at test for independent manual checks")
    setup.add_argument("--kit", type=Path, help="path to the AI Squad clone")
    start = commands.add_parser("start", help="run real model calls until a gate or step limit")
    start.add_argument("--item", help="work only on one item")
    start.add_argument("--limit", type=int, default=8, help="maximum model steps per invocation")
    start.add_argument("--watch", type=int, metavar="SECONDS", help="wait for more work when idle")
    init = commands.add_parser("init", help="create local configuration without overwriting")
    init.add_argument("--kit", type=Path, metavar="CLONE",
                      help="copy portable agents, skills and templates from an AI Squad clone")
    commands.add_parser("approve-prd", help="present the full project PRD and record the owner's decision")
    commands.add_parser("status", help="list items, holds, jobs and claim times")
    add = commands.add_parser("add", help="register a brief once")
    add.add_argument("key")
    add.add_argument("brief")
    intake = commands.add_parser("import-issue", help="copy one GitHub or Jira issue to a local brief")
    intake.add_argument("key", help="local item ID")
    intake.add_argument("source", choices=("github", "jira"))
    intake.add_argument("reference", help="owner/repo#123 or PROJECT-7")
    claim = commands.add_parser("claim", help="reserve one job and print a JSON packet")
    claim.add_argument("key", nargs="?")
    show = commands.add_parser("history", help="read one item's audit trail")
    show.add_argument("key")
    run = commands.add_parser("run", help="run an explicitly chosen local adapter")
    run.add_argument("--item")
    run.add_argument("--timeout", type=int, default=300)
    run.add_argument("adapter", nargs=argparse.REMAINDER)
    report = commands.add_parser("report", help="record a result for a claimed job")
    report.add_argument("job")
    report.add_argument("outcome", choices=("pass", "changes", "blocked", "refused"))
    report.add_argument("evidence")
    report.add_argument("--revision")
    observe = commands.add_parser("observe", help="ingest a terminal coordinator event")
    observe.add_argument("job")
    observe.add_argument("session")
    observe.add_argument("turn")
    observe.add_argument("outcome", choices=("ok", "blocked", "refused"))
    decision = commands.add_parser("decide", help="record a human decision")
    decision.add_argument("key")
    decision.add_argument("action", choices=("approve", "revise", "resume", "replan", "drop"))
    decision.add_argument("reason")
    decision.add_argument("--revision")
    return root


def main():
    args = vars(parser().parse_args())
    root, method = args.pop("root"), args.pop("command")
    try:
        if method == "demo":
            demo()
            return 0
        if method == "init":
            print(initialize(root, kit=args["kit"]) / "team.json")
            return 0
        if method == "setup":
            print(json.dumps(live.setup(root.resolve(), **args), indent=2))
            return 0
        board = Board(root)
        try:
            if method == "start":
                return live.start(root.resolve(), board, **args)
            if method == "approve-prd":
                document, digest = board.read_prd()
                print(f"{board.root / 'PRD.md'}  SHA-256 {digest}\n\n{document}", file=sys.stderr)
                print("Owner only. Type 'I approve the PRD' to proceed:", file=sys.stderr)
                answer = board.approve_prd(digest, sys.stdin.readline().strip())
            elif method == "import-issue":
                answer = board.add(args["key"], issues.issue(args["source"], args["reference"]))
            elif method == "run":
                answer = run_adapter(board, args["item"], args["adapter"], args["timeout"])
            else:
                answer = getattr(board, method)(**args)
            print(json.dumps(answer, indent=2, ensure_ascii=False))
        finally:
            board.db.close()
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, subprocess.SubprocessError) as exc:
        print(f"ai-squad: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

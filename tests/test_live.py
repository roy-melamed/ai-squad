"""Offline integration tests. Only the external inference and Docker boundaries are replaced."""
from http.client import IncompleteRead
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from ai_squad import issues, live, models, project
from ai_squad.board import Board

ROOT = Path(__file__).resolve().parents[1]


class LiveTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "sample project"
        self.root.mkdir()
        env = patch.dict(os.environ, {"XDG_CONFIG_HOME": str(Path(tmp.name) / "settings")})
        env.start()
        self.addCleanup(env.stop)
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "example@example.invalid")
        (self.root / "math.py").write_text("answer = 0\n")
        (self.root / "test.py").write_text("assert answer == 42\n")
        (self.root / "unselected.txt").write_text("not for inference")
        self.git("add", ".")
        self.git("commit", "-qm", "baseline")
        self.initial = self.git("rev-parse", "HEAD")
        self.cli("setup", "--provider", "ollama", "--model", "small", "--phase-model",
                 "review=critic", "--edit", "math.py", "--read", "test.py", "--manual")
        self.board = Board(self.root)
        self.addCleanup(self.board.db.close)
        (self.root / "PRD.md").write_text("Fixture requirements", encoding="utf8")
        self.board.approve_prd(self.board.read_prd()[1], "I approve the PRD")
        self.board.add("A", "Return 42")
        self.config = live.settings_for(self.root)
        self.config.update(manual=False, image="sample", check="check")
        self.calls = []

    def cli(self, *args):
        return json.loads(subprocess.check_output(
            [sys.executable, "-m", "ai_squad", "--root", str(self.root), *args], cwd=ROOT, text=True))

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True).strip()

    def model(self, settings, phase, prompt, task):
        self.calls.append((phase, settings["models"][phase], task["files"].copy()))
        self.assertNotIn("not for inference", json.dumps(task))
        result = {"outcome": "pass", "summary": phase + " result"}
        if phase == "plan":
            result["acceptance"] = ["Return 42"]
        if phase == "design":
            result["steps"] = ["Update math.py", "Run the check"]
        if phase == "build":
            result["files"] = [{"path": "math.py", "content": "answer = 42\n"}]
        return result

    def run_steps(self, limit=8, code=0, model=None):
        with (patch.object(live, "settings_for", return_value=self.config),
              patch.object(models, "complete", side_effect=model or self.model),
              patch.object(project, "run_checks", return_value=code),
              patch("sys.stdout", new_callable=io.StringIO)):
            return live.start(self.root, self.board, None, limit, None)

    def approve_scope(self):
        self.run_steps()
        self.assertEqual(self.board.item("A")["phase"], "scope")
        self.board.decide("A", "approve", "Keep tests intact")

    def test_real_git_and_both_human_gates(self):
        (self.root / "math.py").write_text("preserve local work\n")
        self.approve_scope()
        self.assertEqual(self.run_steps(), 0)
        item = self.board.item("A")
        self.assertEqual(item["phase"], "accept")
        self.assertEqual([c[0] for c in self.calls], list(live.ROLES))
        self.assertEqual(self.calls[3][1], "critic")
        self.assertEqual(self.calls[3][2]["math.py"], "answer = 42\n")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.initial)
        self.assertEqual(self.git("show", item["revision"] + ":math.py"), "answer = 42")
        self.assertEqual(self.git("diff", "--name-only", self.initial, item["revision"]), "math.py")
        self.assertEqual((self.root / "math.py").read_text(), "preserve local work\n")
        self.assertFalse(self.git("diff", "--cached", "--name-only"))
        for event in self.board.history("A"):
            if event["kind"] == "reported":
                report = json.loads((self.root / event["detail"]["evidence"]).read_text())
                self.assertEqual(report["job"], event["detail"]["job"])
        self.board.decide("A", "approve", "Verified", item["revision"])

    def test_verdict_casing_and_unknown_outcomes(self):
        for outcome in ("PASS", "Changes", "BLOCKED", "Refused"):
            answer = {"outcome": outcome, "summary": "Result"}
            self.assertEqual(live.deliverable(answer, "test"), (outcome.lower(), "Result"))
        for value in ("probably pass", "pass with exceptions", "unverified", None):
            with self.assertRaises(ValueError):
                live.deliverable({"outcome": value, "summary": "Result"}, "test")

    def test_failed_checks_override_model(self):
        self.approve_scope()
        self.run_steps(limit=3, code=1)
        self.assertEqual(self.board.item("A")["phase"], "build")
        self.assertIsNone(self.board.item("A")["revision"])

    def test_fresh_verification_can_fail_after_review(self):
        self.approve_scope()
        self.run_steps(limit=3)
        self.assertEqual(self.board.item("A")["phase"], "test")
        self.run_steps(limit=1, code=1)
        self.assertEqual(self.board.item("A")["phase"], "build")
        self.assertIsNone(self.board.item("A")["revision"])

    def test_review_gets_current_files_and_explicit_diff(self):
        self.approve_scope()
        self.run_steps(limit=2)
        packet = self.board.claim("A")
        state = next((self.root / ".squad/runs").glob("*/state.json"))
        task = live.assignment(self.root, packet, self.config, json.loads(state.read_text()))
        self.assertEqual(task["files"]["math.py"], "answer = 42\n")
        self.assertEqual(task["candidate_revision"], packet["revision"])
        self.assertIn("-answer = 0\n+answer = 42", task["diff"]["math.py"])
        self.assertNotIn("original_files", task)

    def test_watch_waits_for_new_item_without_claiming_scope_gate(self):
        self.run_steps()
        def add_second(seconds):
            self.assertEqual(seconds, 5)
            self.board.add("B", "Second item")
        with (patch.object(live, "time") as clock,
              patch.object(models, "complete", side_effect=self.model),
              patch("sys.stdout", new_callable=io.StringIO)):
            clock.sleep.side_effect = add_second
            self.assertEqual(live.start(self.root, self.board, None, 1, 5), 0)
        clock.sleep.assert_called_once_with(5)
        self.assertEqual(self.board.item("A")["phase"], "scope")
        self.assertEqual(self.board.item("B")["phase"], "scope")

    def test_interactive_setup_keeps_members_of_existing_board(self):
        answers = ["compatible", "http://localhost:8181/v1", "default", "build=coder",
                   "math.py", "test.py", "", "y"]
        with patch("sys.stdin.isatty", return_value=True), patch("builtins.input", side_effect=answers):
            with patch("sys.stdout", new_callable=io.StringIO):
                live.setup(self.root, None, None, [], None, [], [], None, None, False, None)
        config = live.settings_for(self.root)
        self.assertTrue(config["manual"])
        self.assertEqual(config["models"]["build"], "coder")
        self.assertEqual(config["models"]["test"], "default")
        self.assertEqual(self.board.item("A")["phase"], "plan")

    def test_noop_build_stays_held(self):
        self.approve_scope()
        def noop(*args):
            reply = self.model(*args)
            if args[1] == "build":
                reply["files"][0]["content"] = "answer = 0\n"
            return reply
        self.assertEqual(self.run_steps(model=noop), 2)
        self.assertEqual(self.board.item("A")["hold"], "blocked")
        self.assertEqual(self.board.item("A")["phase"], "build")
        self.assertEqual(self.git("branch", "--list", "codex/squad-*"), "")

    def test_manual_stops_before_verification(self):
        self.config["manual"] = True
        self.approve_scope()
        self.run_steps()
        self.assertEqual(self.board.item("A")["phase"], "test")
        self.assertIsNone(self.board.item("A")["active"])
        self.assertEqual(self.board.claim("A")["phase"], "test")

    def test_refusal_does_not_stall_next_item(self):
        self.board.add("B", "Unrelated work")

        def answer(*args):
            if args[-1]["brief"] == "Return 42":
                raise models.Refused()
            return self.model(*args)

        self.assertEqual(self.run_steps(model=answer), 2)
        self.assertEqual(self.board.item("A")["hold"], "refused")
        self.assertEqual(self.board.item("B")["phase"], "scope")
        self.assertEqual(self.run_steps(model=answer), 0)
        self.assertEqual(len(self.calls), 1)

    def test_interrupted_response_does_not_leave_a_job_running(self):
        self.board.add("B", "Independent task")

        def truncated(*args):
            if args[-1]["brief"] == "Return 42":
                raise IncompleteRead(b"unpublished response data")
            return self.model(*args)

        self.assertEqual(self.run_steps(model=truncated), 2)
        self.assertIsNone(self.board.item("A")["active"])
        self.assertEqual(self.board.item("A")["hold"], "blocked")
        self.assertEqual(self.board.item("B")["phase"], "scope")
        evidence = self.board.history("A")[-1]["detail"]["evidence"]
        self.assertNotIn("unpublished response data", (self.root / evidence).read_text())

    def test_out_of_scope_and_unsafe_output(self):
        for path in ("../out", "test.py", ".git/config", "/tmp/out", ".env", "math.py/child"):
            with self.assertRaises(ValueError):
                project.commit(self.root, "refs/heads/check", self.initial, None,
                               [{"path": path, "content": "wrong"}], self.config, "a")
        self.assertIsNone(project.branch(self.root, "refs/heads/check"))

    def test_incomplete_plan_never_moves_to_scope(self):
        self.run_steps(model=lambda *a: {"outcome": "pass", "summary": "Done"})
        self.assertEqual(self.board.item("A")["hold"], "blocked")
        self.assertEqual(self.board.item("A")["phase"], "plan")

    def test_branch_drift_stops_review(self):
        self.approve_scope()
        self.run_steps(limit=2)
        state = next((self.root / ".squad/runs").glob("*/state.json"))
        ref = json.loads(state.read_text())["ref"]
        self.git("update-ref", ref, self.initial)
        self.assertEqual(self.run_steps(), 2)
        self.assertEqual(self.board.item("A")["hold"], "blocked")
        self.assertEqual(self.calls[-1][0], "build")

    def test_stale_setup_does_not_reuse_endpoint(self):
        (self.root / ".squad/local-id").write_text("changed")
        with self.assertRaises(ValueError):
            live.settings_for(self.root)

    def test_provider_response_and_explicit_refusal(self):
        with patch("ai_squad.models.build_opener") as opener:
            for reason in ("stop", "content_filter", "length"):
                reply = {"choices": [{"finish_reason": reason, "message": {
                    "content": '{"outcome":"pass","summary":"refused is just text"}'}}]}
                opener.return_value.open.return_value = io.BytesIO(json.dumps(reply).encode())
                task = {"files": {"math.py": "def solve():\n    return 42\n"},
                        "diff": {"math.py": "-old\n+new\n"}, "checks": {"exit_code": 0}}
                args = self.config, "review", ("review", "check"), task
                if reason == "stop":
                    self.assertEqual(models.complete(*args)["outcome"], "pass")
                    req = opener.return_value.open.call_args.args[0]
                    self.assertEqual(opener.return_value.open.call_args.kwargs["timeout"], 600)
                    self.assertEqual(json.loads(req.data)["model"], "critic")
                    message = json.loads(req.data)["messages"][-1]["content"]
                    self.assertIn("def solve():\n    return 42", message)
                    self.assertLess(message.index("-old\n+new"), message.index("def solve()"))
                    self.assertIn('Runner evidence: {"exit_code": 0}', message)
                    self.assertIsNone(req.get_header("Authorization"))
                else:
                    with self.assertRaises(models.Refused if reason == "content_filter" else ValueError):
                        models.complete(*args)

    def test_local_and_hosted_provider_configuration(self):
        self.assertEqual(models.endpoint("openai", None), "https://api.openai.com/v1")
        with self.assertRaises(ValueError):
            models.endpoint("openai", "https://example.invalid")
        with self.assertRaises(ValueError):
            models.endpoint("compatible", "http://example.invalid/v1")
        with patch.dict(os.environ, {"OPENAI_API_KEY": "sample", "AI_SQUAD_API_KEY": ""}):
            self.assertEqual(models.headers("compatible"), {})
            self.assertEqual(models.headers("openai"), {"Authorization": "Bearer sample"})

    def test_cli_with_a_local_http_fixture_and_manual_verification(self):
        requests = []
        replies = [
            {"acceptance": ["Expect 42"]},
            {"steps": ["Update the constant"]},
            {"files": [{"path": "math.py", "content": "answer = 42\n"}]},
            {},
        ]

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append((self.path, payload["model"], self.headers.get("Authorization")))
                result = dict(outcome="pass", summary="Fixture", **replies.pop(0))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"choices": [{"finish_reason": "stop", "message": {
                    "content": json.dumps(result)}}]}).encode())

        with HTTPServer(("127.0.0.1", 0), Handler) as server, patch.dict(
                os.environ, {"AI_SQUAD_API_KEY": ""}):
            thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            thread.start()
            try:
                self.cli("setup", "--provider", "compatible", "--base-url",
                         f"http://127.0.0.1:{server.server_port}/v1", "--model", "general",
                         "--phase-model", "review=critic", "--edit", "math.py", "--manual")
                cmd = [sys.executable, "-m", "ai_squad", "--root", str(self.root), "start"]
                subprocess.run(cmd, cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
                self.cli("decide", "A", "approve", "Correct example")
                subprocess.run(cmd, cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(requests, [("/v1/chat/completions", model, None)
                                   for model in ["general", "general", "general", "critic"]])
        self.assertEqual(self.cli("status")[0]["phase"], "test")
        job = self.cli("claim", "A")
        self.cli("report", job["job"], "pass", "fixture-report", "--revision", job["revision"])
        self.cli("decide", "A", "approve", "Fixture complete", "--revision", job["revision"])
        self.assertEqual(self.cli("status")[0]["phase"], "closed")

    def test_intake_is_read_only(self):
        with patch("subprocess.check_output", return_value='{"state":"OPEN","title":"A","body":"B"}'):
            self.assertEqual(issues.issue("github", "team/project#9"), "team/project#9\nA\nB")
        with (patch.dict(os.environ, {"JIRA_CLOUD_ID": "0" * 32, "JIRA_EMAIL": "a@example.invalid",
                                      "JIRA_API_TOKEN": "fixture"}),
              patch("ai_squad.issues.build_opener") as opener):
            fields = {"summary": "One", "resolution": None,
                      "description": {"content": [{"type": "text", "text": "Two"}]}}
            opener.return_value.open.return_value = io.BytesIO(
                json.dumps({"key": "EX-1", "fields": fields}).encode())
            self.assertEqual(issues.issue("jira", "EX-1"), "EX-1\nOne\nTwo")
            self.assertEqual(opener.return_value.open.call_args.args[0].get_method(), "GET")

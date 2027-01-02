"""Check the shipped kit using a project separate from the source clone."""
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from ai_squad.board import Board, initialize

ROOT = Path(__file__).resolve().parents[1]


class KitTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name) / "another project"

    def test_setup_and_links(self):
        subprocess.run([sys.executable, "-m", "ai_squad", "--root", str(self.project),
                        "init", "--kit", "."], cwd=ROOT, check=True, capture_output=True)
        folder = self.project / ".squad"
        for directory in ("agents", "skills", "templates"):
            for src in (ROOT / directory).rglob("*"):
                if not src.is_file():
                    continue
                target = folder / (src.name if src.name in ("team.json", "project.json")
                                   else src.relative_to(ROOT))
                self.assertEqual(src.read_bytes(), target.read_bytes())
        for src in folder.rglob("*.md"):
            for link in re.findall(r"\]\(([^)]+)\)", src.read_text(encoding="utf8")):
                if "://" not in link:
                    target = (src.parent / link).resolve()
                    self.assertTrue(target.is_relative_to(folder) and target.exists(), (src, link))
        (folder / "project.json").write_text('{"name":"Keep me"}', encoding="utf8")
        with self.assertRaises(FileExistsError):
            initialize(self.project, kit=ROOT)
        self.assertIn("Keep me", (folder / "project.json").read_text(encoding="utf8"))

    def test_role_and_project_context_follow_the_phase(self):
        folder = initialize(self.project, kit=ROOT)
        (folder / "project.json").write_text('{"name":"Example team"}', encoding="utf8")
        (folder / "templates/integrations.json").write_text('{"local":"private-binding"}')
        config = json.loads((folder / "team.json").read_text(encoding="utf8"))
        config["roles"]["plan"] = "writer"
        (folder / "team.json").write_text(json.dumps(config), encoding="utf8")
        board = Board(self.project)
        self.addCleanup(board.db.close)
        (self.project / "PRD.md").write_text("Fixture requirements", encoding="utf8")
        board.approve_prd(board.read_prd()[1], "I approve the PRD")
        board.add("NEW-1", "Save a draft")
        revision = "e" * 40
        for phase, profile in [("plan", "jim"), ("design", "dwight"), ("build", "ryan"),
                               ("review", "dwight"), ("test", "pam")]:
            packet = board.claim()
            self.assertEqual(packet["phase"], phase)
            self.assertEqual(packet["role"], config["roles"][phase])
            prompt = packet["instruction"]
            self.assertIn("Example team", prompt)
            self.assertIn("Team working agreement", prompt)
            self.assertIn(config["instructions"][phase], prompt)
            self.assertNotIn("private-binding", prompt)
            for path in (folder / "agents").glob("*.md"):
                self.assertEqual(path.read_text(encoding="utf8").strip() in prompt,
                                 path.stem == profile)
            board.report(packet["job"], "pass", phase + ".md",
                         revision if phase in ("build", "review", "test") else None)
            if phase == "plan":
                self.assertIsNone(board.claim())
                board.decide("NEW-1", "approve", "Scope approved")
        self.assertIsNone(board.claim())
        self.assertEqual(board.item("NEW-1")["phase"], "accept")

    def test_missing_source_leaves_no_board(self):
        with self.assertRaises(FileNotFoundError):
            initialize(self.project, kit=self.project / "missing")
        self.assertFalse((self.project / ".squad").exists())

    def test_wrong_profile_is_rejected_before_claim(self):
        folder = initialize(self.project, kit=ROOT)
        path = folder / "team.json"
        config = json.loads(path.read_text(encoding="utf8"))
        config["profiles"]["plan"] = "../templates/brief.md"
        path.write_text(json.dumps(config), encoding="utf8")
        with self.assertRaisesRegex(ValueError, "unknown profile"):
            Board(self.project)
        self.assertFalse((folder / "board.sqlite3").exists())

    def test_plain_init_retains_short_instructions(self):
        folder = initialize(self.project)
        board = Board(self.project)
        self.addCleanup(board.db.close)
        (self.project / "PRD.md").write_text("Fixture requirements", encoding="utf8")
        board.approve_prd(board.read_prd()[1], "I approve the PRD")
        board.add("A", "Simple task")
        original = json.loads((folder / "team.json").read_text(encoding="utf8"))
        self.assertEqual(board.claim()["instruction"], original["instructions"]["plan"])
        self.assertFalse((folder / "agents").exists())

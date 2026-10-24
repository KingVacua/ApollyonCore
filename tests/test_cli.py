"""CLI tests: exercise the argparse surface end to end."""
import tempfile
import unittest
from pathlib import Path

from apollyon.cli import main


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger = str(Path(self.tmp.name) / "ledger.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def test_create_show_advance(self):
        self.assertEqual(
            main(["--ledger", self.ledger, "task", "create",
                  "--objective", "o", "--scope", "s", "--owner", "Vacua",
                  "--stop", "done"]), 0
        )
        self.assertEqual(
            main(["--ledger", self.ledger, "task", "show", "task-0001"]), 0
        )
        self.assertEqual(
            main(["--ledger", self.ledger, "task", "advance", "task-0001",
                  "--to", "orientation"]), 0
        )
        self.assertEqual(
            main(["--ledger", self.ledger, "task", "status", "task-0001",
                  "--set", "reported"]), 0
        )

    def test_recommend_and_review_flow(self):
        main(["--ledger", self.ledger, "task", "create",
              "--objective", "o", "--scope", "s", "--owner", "Vacua",
              "--stop", "done"])
        self.assertEqual(
            main(["--ledger", self.ledger, "recommend", "task-0001",
                  "--summary", "s", "--action", "a"]), 0
        )
        self.assertEqual(
            main(["--ledger", self.ledger, "review", "rec-0001",
                  "--decision", "approved", "--by", "Vacua"]), 0
        )
        self.assertEqual(
            main(["--ledger", self.ledger, "ledger", "--verify"]), 0
        )

    def test_engine_self_approval_rejected(self):
        main(["--ledger", self.ledger, "task", "create",
              "--objective", "o", "--scope", "s", "--owner", "Vacua",
              "--stop", "done"])
        main(["--ledger", self.ledger, "recommend", "task-0001",
              "--summary", "s", "--action", "a"])
        self.assertEqual(
            main(["--ledger", self.ledger, "review", "rec-0001",
                  "--decision", "approved", "--by", "apollyon"]), 1
        )

    def test_unknown_task_errors_cleanly(self):
        self.assertEqual(
            main(["--ledger", self.ledger, "task", "show", "nope"]), 1
        )


if __name__ == "__main__":
    unittest.main()

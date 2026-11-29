import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.learning_automation import (
    backup,
    locked,
    quality,
    read,
    rollback,
    run_cycle,
    verify,
    write,
)
from tools.web_learning import add_example, connect, review


class AutomationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.config = {"root": str(self.root), "base_model": "test", "min_examples": 2}
        self.db = connect(self.root / "examples.sqlite3")
        for i in range(5):
            identity = add_example(
                self.db,
                "query",
                {"url": f"https://example.org/{i}", "snippet": f"evidence {i}"},
                {"question": f"q{i}", "answer": f"a{i}"},
            )
            review(self.db, identity, "approved", "tester", "own")

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def fake_train(self, command, **kwargs):
        output = Path(command[command.index("--output") + 1])
        dataset = Path(command[command.index("--dataset") + 1])
        (output / "adapter").mkdir(parents=True)
        (output / "adapter" / "adapter_config.json").write_text("{}")
        (output / "adapter" / "adapter_model.safetensors").write_bytes(b"weights")
        write(
            output / "evaluation.json",
            {
                "base_model": "test",
                "dataset_sha256": read(dataset / "manifest.json")["sha256"],
                "baseline": {"eval_loss": 2.0},
                "trained": {"eval_loss": self.loss},
            },
        )

    def test_quality_fails_closed(self):
        for loss in (None, float("nan"), float("inf"), -1, True, 2.1):
            self.assertFalse(
                quality({"baseline": {"eval_loss": 2}, "trained": {"eval_loss": loss}}, 0.02)
            )
        self.assertTrue(
            quality({"baseline": {"eval_loss": 2}, "trained": {"eval_loss": 1.5}}, 0.02)
        )

    def test_accept_skip_reject_failure_and_restore(self):
        self.loss = 1.5
        with patch("tools.learning_automation.subprocess.run", side_effect=self.fake_train):
            first = run_cycle(self.config)
            self.assertEqual(first["status"], "accepted")
            current = read(self.root / "current.json")
            self.assertEqual(run_cycle(self.config)["status"], "unchanged")
            # A new approval forces another candidate without touching the previous run.
            identity = add_example(
                self.db,
                "query",
                {"url": "https://example.org/new", "snippet": "new evidence"},
                {"question": "new question", "answer": "new answer"},
            )
            review(self.db, identity, "approved", "tester", "own")
            self.loss = 3
            rejected = run_cycle(self.config)
            self.assertEqual(rejected["status"], "rejected_quality")
            self.assertEqual(current, read(self.root / "current.json"))
        with patch("tools.learning_automation.subprocess.run", side_effect=RuntimeError("crash")):
            with self.assertRaises(RuntimeError):
                run_cycle(self.config)
        self.assertEqual(current, read(self.root / "current.json"))
        restored = rollback(self.root, Path(rejected["backup"]))
        self.assertNotEqual(restored["current"]["run"], current["run"])
        self.assertEqual(
            (
                Path(restored["current"]["run"]) / "adapter" / "adapter_model.safetensors"
            ).read_bytes(),
            b"weights",
        )
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM examples").fetchone()[0], 6)

    def test_backup_tampering_prevents_restore(self):
        folder = backup(self.root, self.db)
        verify(folder)
        (folder / "examples.sqlite3").write_bytes(b"bad")
        with self.assertRaises(ValueError):
            rollback(self.root, folder)
        self.assertFalse((self.root / "current.json").exists())

    def test_lock_prevents_overlapping_runs(self):
        with locked(self.root), self.assertRaises(RuntimeError):
            run_cycle(self.config)

    def test_insufficient_examples_skips_training(self):
        with patch("tools.learning_automation.subprocess.run") as training:
            result = run_cycle({**self.config, "min_examples": 100})
        training.assert_not_called()
        self.assertEqual(result["status"], "waiting_for_review")
        self.assertTrue(Path(result["backup"]).is_dir())
        self.assertEqual(
            json.loads(next((self.root / "history").glob("*.json")).read_text())["status"],
            "waiting_for_review",
        )


if __name__ == "__main__":
    unittest.main()

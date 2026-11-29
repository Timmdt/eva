import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from tools.train_web_adapter import lora_targets, train, validate_dataset
from tools.web_learning import add_example, collect, connect, export_dataset, review


class WebLearningTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = connect(self.root / "examples.db")

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def example(self, n, approved=False):
        identity = add_example(
            self.db,
            "Thema",
            {
                "url": f"https://example.org/{n}",
                "title": "Titel",
                "snippet": f"Beleg {n}",
            },
            {"question": f"Frage {n}?", "answer": f"Antwort {n}"},
        )
        if approved:
            review(self.db, identity, "approved", "Prüfer", "Eigener Inhalt")
        return identity

    def test_gemma_targets_only_text_decoder(self):
        model = MagicMock()
        model.config.model_type = "gemma4"
        names = [
            "model.language_model.layers.0.self_attn.q_proj",
            "model.vision_tower.layers.0.self_attn.q_proj",
            "model.audio_tower.layers.0.self_attn.q_proj",
            "model.language_model.embed_tokens",
        ]
        model.named_modules.return_value = [(name, None) for name in names]
        self.assertEqual(lora_targets(model), [names[0]])
        model.named_modules.return_value = []
        with self.assertRaises(ValueError):
            lora_targets(model)

    def test_dedup_preserves_review(self):
        identity = self.example(1, approved=True)
        self.assertEqual(identity, self.example(1))
        rows = list(self.db.execute("SELECT * FROM examples"))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "approved")

    def test_review_requires_rights_and_existing_id(self):
        identity = self.example(1)
        with self.assertRaises(ValueError):
            review(self.db, identity, "approved", "Prüfer", "")
        with self.assertRaises(ValueError):
            review(self.db, "missing", "rejected", "Prüfer", "")

    def test_export_only_approved_with_disjoint_sources(self):
        self.example(99)
        for i in range(5):
            self.example(i, approved=True)
        output = self.root / "dataset"
        counts = export_dataset(self.db, output)
        self.assertEqual(counts, {"train": 4, "eval": 1})
        manifest = validate_dataset(output)
        self.assertEqual(len(manifest["sources"]), 5)
        train = [json.loads(line) for line in (output / "train.jsonl").read_text().splitlines()]
        evaluation = [json.loads(line) for line in (output / "eval.jsonl").read_text().splitlines()]
        self.assertFalse(
            {r["completion"][0]["content"] for r in train}
            & {r["completion"][0]["content"] for r in evaluation}
        )
        self.assertNotIn("Antwort 99", (output / "train.jsonl").read_text())
        with self.assertRaises(FileExistsError):
            export_dataset(self.db, output)
        (output / "train.jsonl").write_text("{}\n")
        with self.assertRaises(ValueError):
            validate_dataset(output)

    def test_insufficient_sources_does_not_create_output(self):
        self.example(1, approved=True)
        with self.assertRaises(ValueError):
            export_dataset(self.db, self.root / "dataset")
        self.assertFalse((self.root / "dataset").exists())

    def test_training_evaluates_before_and_after_and_saves_adapter(self):
        for i in range(3):
            self.example(i, approved=True)
        dataset = self.root / "dataset"
        export_dataset(self.db, dataset)
        output = self.root / "run"
        modules = {
            name: MagicMock() for name in ("torch", "datasets", "peft", "transformers", "trl")
        }
        trainer = modules["trl"].SFTTrainer.return_value
        events = []
        trainer.evaluate.side_effect = lambda: events.append("evaluate") or {"eval_loss": 1.0}
        trainer.train.side_effect = lambda: events.append("train")
        trainer.save_model.side_effect = lambda path: Path(path).mkdir(parents=True)
        with patch.dict("sys.modules", modules):
            train(
                SimpleNamespace(
                    dataset=dataset,
                    output=output,
                    base_model="local-base",
                    max_steps=1,
                    max_length=128,
                )
            )
        self.assertEqual(events, ["evaluate", "train", "evaluate"])
        self.assertTrue((output / "adapter").is_dir())
        report = json.loads((output / "evaluation.json").read_text())
        self.assertFalse(report["activated"])
        self.assertEqual(report["base_model"], "local-base")
        with self.assertRaises(ValueError):
            train(SimpleNamespace(dataset=dataset, output=output))

    def test_research_filters_domains_and_stores_pending(self):
        fake_ollama = MagicMock()
        fake_ollama.chat.return_value = {
            "message": {
                "content": json.dumps(
                    {
                        "question": "Was ist belegt?",
                        "answer": "Eine belegte Antwort.",
                    }
                )
            }
        }
        sources = [
            {"url": f"https://{domain}/page", "title": "Titel", "snippet": "Beleg " * 30}
            for domain in ["example.org", "evil-example.org"]
        ]
        with (
            patch.dict("sys.modules", {"ollama": fake_ollama}),
            patch("module.web_search_module.WebSearchModule.search", return_value=sources),
        ):
            result = collect(self.db, "Thema", "teacher", 5, ["example.org"])
        self.assertEqual(result["new_pending"], 1)
        fake_ollama.chat.assert_called_once()
        self.assertEqual(self.db.execute("SELECT status FROM examples").fetchone()[0], "pending")


if __name__ == "__main__":
    unittest.main()

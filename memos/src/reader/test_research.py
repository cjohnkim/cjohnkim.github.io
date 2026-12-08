"""Regression checks for evidence identity, model replay, and source attribution."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import research


class ResearchTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        root = Path(temp)
        self.enterContext(patch.object(research, "ROOT", root))
        self.enterContext(patch.object(research, "STORE", root / "records"))
        (root / "topics").mkdir()
        (root / "transcripts").mkdir()
        (root / ".memos").mkdir()
        for name in ("_clusters", "research-threads"):
            (root / "topics" / (name + ".json")).write_text('{"clusters":[]}')
        self.entries = [
            dict(id="a", recorded_at="2026-12-01", areas=["Work"], topics=["storage"]),
            dict(id="b", recorded_at="2026-12-02", areas=["Work"], topics=["testing"]),
            dict(id="c", recorded_at="2026-12-03", areas=["Pieces"], topics=["storage"]),
        ]
        for entry in self.entries:
            path = root / "transcripts" / (entry["id"] + ".raw.json")
            path.write_text(json.dumps({"segments":[dict(start=0, end=5, text="Replay the original test.")]}))

    def freeze(self, groups=(), ids=()):
        return research.freeze(self.entries, groups, ids, lambda e: e["id"])

    def test_scope_and_snapshot_survive_live_edits(self):
        scope = self.freeze(["Tag/storage", "Tag/testing", "Collection/Work"])
        before = research.read("datasets", scope)
        self.assertEqual([d["id"] for d in before["memos"]], ["a", "b"])
        question = research.inquire(scope, "How do I replay a test?")
        (research.ROOT / "transcripts/a.raw.json").write_text('{"segments":[]}')
        self.assertEqual(question, research.inquire(scope, "How do I replay a test?"))
        self.assertNotEqual(scope, self.freeze(["Tag/storage", "Tag/testing", "Collection/Work"]))
        with self.assertRaises(ValueError):
            self.freeze(["Tag/testing"], ["c"])

    def test_exact_replay_and_notes(self):
        question = research.inquire(self.freeze(), "How do I replay a test?")
        tags = dict(models=[dict(name="local", digest="version1")])
        result = dict(done=True, response="Repeat the recorded test [S1].")
        with patch.object(research, "ollama", side_effect=[tags, result, tags, result]) as api:
            key = research.run(question, "local", "Answer briefly.")
            detail = research.dispatch(dict(op="replay", key=question, run=key), [], None)
            self.assertEqual(api.call_args_list[1], api.call_args_list[3])
        self.assertEqual(len(detail["runs"]), 2)
        self.assertEqual(detail["runs"][1]["replay_of"], key)
        self.assertEqual(detail["runs"][0]["cited"], ["S1"])
        with patch.object(research, "ollama", return_value=dict(models=[dict(name="local", digest="version2")])):
            with self.assertRaisesRegex(ValueError, "changed"):
                research.dispatch(dict(op="replay", key=question, run=key), [], None)
        with self.assertRaises(ValueError):
            research.observe(question, "A note", ["S99"], "Reader")
        research.observe(question, "A note", ["S1"], "Reader")
        self.assertEqual(research.detail(question)["observations"][0]["author"], "Reader")


if __name__ == "__main__":
    unittest.main()

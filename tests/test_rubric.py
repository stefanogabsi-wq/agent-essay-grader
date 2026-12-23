"""Marking key tests (stdlib unittest). Run from the project folder:

    uv run python -m unittest discover -s tests -v

Never touches data/: the saved-key file is redirected to a temporary folder.
"""
import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import rubric  # noqa: E402


def english() -> dict:
    return json.loads((ROOT / "rubric.json").read_text(encoding="utf-8"))


class TempKeyFile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old = rubric.KEY_FILE
        rubric.KEY_FILE = Path(self.tmp.name) / "data" / "marking_key.json"

    def tearDown(self):
        rubric.KEY_FILE = self._old
        self.tmp.cleanup()


class Rounding(unittest.TestCase):
    def test_half(self):
        self.assertEqual(rubric.round_grade(4.24, "half"), 4.0)
        self.assertEqual(rubric.round_grade(4.25, "half"), 4.5)  # halves go up
        self.assertEqual(rubric.round_grade(4.75, "half"), 5.0)

    def test_quarter(self):
        self.assertEqual(rubric.round_grade(4.125, "quarter"), 4.25)
        self.assertEqual(rubric.round_grade(4.12, "quarter"), 4.0)
        self.assertEqual(rubric.round_grade(3.875, "quarter"), 4.0)

    def test_decimal(self):
        self.assertEqual(rubric.round_grade(4.25, "decimal"), 4.3)
        self.assertEqual(rubric.round_grade(4.24, "decimal"), 4.2)

    def test_bounds_and_unknown(self):
        self.assertEqual(rubric.round_grade(6.2, "half"), 6.0)
        self.assertEqual(rubric.round_grade(0.8, "half"), 1.0)
        with self.assertRaises(ValueError):
            rubric.round_grade(4, "third")

    def test_old_swiss_grade_unchanged(self):
        # (points * 5 / 20) + 1 rounded to 0.1, as before
        self.assertEqual(rubric.swiss_grade(13), 4.3)
        self.assertEqual(rubric.swiss_grade(20), 6.0)
        self.assertEqual(rubric.swiss_grade(0), 1.0)


class Weights(unittest.TestCase):
    def setUp(self):
        self.key = rubric.validate_key(english(), fill_defaults=True)

    def test_equal_weights_match_points_formula(self):
        self.key["rounding"] = "decimal"
        for scores in ({"content": 3, "communicative": 3, "organisation": 4, "language": 3},
                       {"content": 5, "communicative": 5, "organisation": 5, "language": 5},
                       {"content": 0, "communicative": 1, "organisation": 2, "language": 0}):
            g = rubric.grade_for(scores, self.key)
            pts = sum(scores.values())
            self.assertEqual(g["points"], pts)
            self.assertEqual(g["grade"], rubric.swiss_grade(pts))
            self.assertAlmostEqual(g["percent"], pts * 5)
            self.assertTrue(g["equal_weights"])

    def test_unequal_weights(self):
        for d, w in zip(rubric.DIMENSIONS, (40, 20, 20, 20)):
            next(x for x in self.key["dimensions"] if x["id"] == d)["weight"] = w
        self.key["rounding"] = "quarter"
        g = rubric.grade_for({"content": 5, "communicative": 0, "organisation": 0, "language": 0}, self.key)
        self.assertEqual(g["percent"], 40)
        self.assertEqual(g["exact"], 3.0)  # 1 + 5 * 0.40
        self.assertEqual(g["grade"], 3.0)
        self.assertFalse(g["equal_weights"])
        g = rubric.grade_for({"content": 4, "communicative": 3, "organisation": 3, "language": 2}, self.key)
        # 40*4/5 + 20*3/5 + 20*3/5 + 20*2/5 = 32 + 12 + 12 + 8 = 64% -> 1 + 3.2 = 4.2 -> quarter 4.25
        self.assertEqual(g["percent"], 64)
        self.assertEqual(g["grade"], 4.25)
        self.assertEqual(g["points"], 12)

    def test_scores_are_clamped(self):
        g = rubric.grade_for({"content": 9, "communicative": -2, "organisation": "3", "language": None}, self.key)
        self.assertEqual(g["points"], 5 + 0 + 3 + 0)

    def test_full_key_text_shows_weights(self):
        next(x for x in self.key["dimensions"] if x["id"] == "content")["weight"] = 40
        next(x for x in self.key["dimensions"] if x["id"] == "language")["weight"] = 10
        txt = rubric.full_key(self.key)
        self.assertIn("(40% of the grade)", txt)
        self.assertIn("(10% of the grade)", txt)
        self.assertNotIn("Weights", rubric.grade_formula(self.key))
        self.assertIn("weighted", rubric.grade_formula(self.key))


class Validation(unittest.TestCase):
    def good(self) -> dict:
        return rubric.validate_key(english(), fill_defaults=True)

    def errors(self, raw) -> list[str]:
        with self.assertRaises(rubric.KeyValidationError) as cm:
            rubric.validate_key(raw)
        return cm.exception.errors

    def test_shipped_and_ready_keys_are_valid_strictly(self):
        rubric.validate_key(english())
        files = sorted((ROOT / "keys").glob("*.json"))
        self.assertGreaterEqual(len(files), 4)
        for p in files:
            with self.subTest(key=p.name):
                k = rubric.validate_key(json.loads(p.read_text(encoding="utf-8")))
                self.assertEqual([d["id"] for d in k["dimensions"]], rubric.DIMENSIONS)
                self.assertEqual(sum(d["weight"] for d in k["dimensions"]), 100)
                if p.stem != "en-b2":
                    self.assertRegex(k["credit"], "Not an official|Kein offizielles|pas une grille officielle|Non è una griglia ufficiale")

    def test_order_is_normalised_and_unknown_fields_dropped(self):
        raw = self.good()
        raw["dimensions"].reverse()
        raw["secret"] = "x"
        k = rubric.validate_key(raw)
        self.assertEqual([d["id"] for d in k["dimensions"]], rubric.DIMENSIONS)
        self.assertNotIn("secret", k)

    def test_weights_must_sum_to_100(self):
        raw = self.good()
        raw["dimensions"][0]["weight"] = 30
        self.assertTrue(any("add up to 105%" in e for e in self.errors(raw)))

    def test_weight_must_be_whole_and_in_range(self):
        raw = self.good()
        raw["dimensions"][0]["weight"] = "25"
        self.assertTrue(any("whole number" in e for e in self.errors(raw)))
        raw = self.good()
        raw["dimensions"][0]["weight"], raw["dimensions"][1]["weight"] = 2, 48
        self.assertTrue(any("between" in e for e in self.errors(raw)))
        raw = self.good()
        raw["dimensions"][0]["weight"] = 25.0  # JSON numbers from a browser
        rubric.validate_key(raw)

    def test_exactly_four_parts(self):
        raw = self.good()
        raw["dimensions"] = raw["dimensions"][:3]
        self.assertTrue(any("missing" in e for e in self.errors(raw)))
        raw = self.good()
        raw["dimensions"].append(dict(raw["dimensions"][0]))
        self.assertTrue(any("twice" in e for e in self.errors(raw)))
        raw = self.good()
        raw["dimensions"][0]["id"] = "style"
        self.assertTrue(any("unknown part" in e for e in self.errors(raw)))

    def test_six_bands(self):
        raw = self.good()
        del raw["dimensions"][1]["bands"]["0"]
        self.assertTrue(any("bands 0, 1, 2, 3, 4 and 5" in e for e in self.errors(raw)))
        raw = self.good()
        raw["dimensions"][1]["bands"]["6"] = "extra"
        self.assertTrue(any("bands 0, 1, 2, 3, 4 and 5" in e for e in self.errors(raw)))
        raw = self.good()
        raw["dimensions"][1]["bands"]["3"] = "   "
        self.assertTrue(any("band 3 is empty" in e for e in self.errors(raw)))

    def test_rounding_enum(self):
        raw = self.good()
        raw["rounding"] = "third"
        self.assertTrue(any("Rounding" in e for e in self.errors(raw)))
        raw["rounding"] = ["half"]
        self.assertTrue(any("Rounding" in e for e in self.errors(raw)))
        raw.pop("rounding")
        self.assertTrue(any("Rounding" in e for e in self.errors(raw)))  # strict: required
        self.assertEqual(rubric.validate_key(raw, fill_defaults=True)["rounding"], "half")

    def test_lengths(self):
        raw = self.good()
        raw["name"] = "x" * (rubric.LIMITS["name"] + 1)
        raw["dimensions"][0]["label"] = "y" * (rubric.LIMITS["label"] + 1)
        raw["dimensions"][0]["bands"]["5"] = "z" * (rubric.LIMITS["band"] + 1)
        errs = self.errors(raw)
        self.assertEqual(len([e for e in errs if "longer than" in e]), 3)
        raw = self.good()
        raw["name"] = ""
        self.assertTrue(any("Key name is empty" in e for e in self.errors(raw)))

    def test_not_a_key(self):
        self.assertTrue(self.errors([1, 2]))
        self.assertTrue(self.errors({"name": "x"}))

    def test_old_file_without_weights_gets_defaults(self):
        raw = english()
        for d in raw["dimensions"]:
            d.pop("weight", None)
            d.pop("description", None)
        raw.pop("rounding")
        k = rubric.validate_key(raw, fill_defaults=True)
        self.assertEqual(rubric.weights(k), {d: 25 for d in rubric.DIMENSIONS})


class SaveAndLoad(TempKeyFile):
    def test_default_when_nothing_saved(self):
        self.assertEqual(rubric.key_source(), "default")
        self.assertEqual(rubric.load_key()["name"], rubric.load_default_key()["name"])

    def test_save_then_load_without_restart(self):
        k = rubric.load_key()
        k["name"] = "My class key"
        k["dimensions"][0]["label"] = "Ideas"
        rubric.save_key(k)
        self.assertTrue(rubric.KEY_FILE.is_file())
        self.assertEqual(rubric.key_source(), "saved")
        self.assertEqual(rubric.load_key()["name"], "My class key")
        self.assertEqual(rubric.labels()["content"], "Ideas")
        self.assertEqual(rubric.LABELS["content"], "Ideas")  # old attribute follows the active key

    def test_invalid_save_keeps_old_key(self):
        k = rubric.load_key()
        k["name"] = "First"
        rubric.save_key(k)
        bad = copy.deepcopy(k)
        bad["dimensions"][0]["weight"] = 99
        with self.assertRaises(rubric.KeyValidationError):
            rubric.save_key(bad)
        self.assertEqual(rubric.load_key()["name"], "First")

    def test_corrupt_saved_file_falls_back(self):
        rubric.KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
        rubric.KEY_FILE.write_text("{not json", encoding="utf-8")
        self.assertEqual(rubric.key_source(), "default (saved key unreadable)")
        self.assertEqual(rubric.load_key()["name"], rubric.load_default_key()["name"])

    def test_templates_and_reset(self):
        ids = {t["id"] for t in rubric.list_templates()}
        self.assertTrue({"de", "fr", "it", "en-b2"} <= ids)
        k = rubric.reset_key("de")
        self.assertEqual(k["language"], "Deutsch")
        self.assertEqual(rubric.load_key()["based_on"], "de")
        rubric.reset_key(None)
        self.assertFalse(rubric.KEY_FILE.exists())
        self.assertEqual(rubric.key_source(), "default")
        for bad in ("../rubric", "nope", ""):
            with self.assertRaises(FileNotFoundError):
                rubric.load_template(bad)

    def test_rubric_file_env_still_works(self):
        other = english()
        other["name"] = "From RUBRIC_FILE"
        p = Path(self.tmp.name) / "other.json"
        p.write_text(json.dumps(other), encoding="utf-8")
        old = os.environ.get("RUBRIC_FILE")
        os.environ["RUBRIC_FILE"] = str(p)
        try:
            self.assertEqual(rubric.load_key()["name"], "From RUBRIC_FILE")
            rubric.save_key(rubric.load_template("fr"))  # a saved key wins over RUBRIC_FILE
            self.assertEqual(rubric.load_key()["language"], "Français")
        finally:
            if old is None:
                os.environ.pop("RUBRIC_FILE", None)
            else:
                os.environ["RUBRIC_FILE"] = old


class Snapshot(TempKeyFile):
    def test_run_keeps_the_key_it_started_with(self):
        start = rubric.reset_key("en-b2")
        state = {"key": rubric.snapshot()}
        changed = copy.deepcopy(start)
        changed["name"] = "Changed later"
        for d, w in zip(changed["dimensions"], (40, 20, 20, 20)):
            d["weight"] = w
        changed["rounding"] = "decimal"
        rubric.save_key(changed)
        # the next essay sees the new key ...
        self.assertEqual(rubric.load_key()["name"], "Changed later")
        # ... the running essay does not
        self.assertEqual(rubric.key_of(state)["name"], start["name"])
        scores = {"content": 5, "communicative": 2, "organisation": 2, "language": 2}
        self.assertEqual(rubric.grade_for(scores, rubric.key_of(state))["grade"], 4.0)  # 11/20 -> 3.75 -> half 4.0
        self.assertEqual(rubric.grade_for(scores, rubric.load_key())["grade"], 4.2)  # 64% -> 4.2

    def test_snapshot_is_a_copy(self):
        k = rubric.load_key()
        snap = rubric.snapshot(k)
        k["dimensions"][0]["label"] = "mutated"
        self.assertNotEqual(snap["dimensions"][0]["label"], "mutated")

    def test_runs_without_snapshot_use_legacy_key(self):
        rubric.save_key({**rubric.load_template("de"), "rounding": "half"})
        k = rubric.key_of({})  # older run: equal weights, one decimal, as it was graded
        self.assertEqual(k["rounding"], "decimal")
        self.assertTrue(rubric.equal_weights(k))
        self.assertEqual(rubric.grade_for({"content": 3, "communicative": 3, "organisation": 4, "language": 3}, k)["grade"], 4.3)


class Words(unittest.TestCase):
    def test_word_range_languages(self):
        self.assertEqual(rubric.word_range("Write 140 - 190 words"), (140, 190))
        self.assertEqual(rubric.word_range("Schreiben Sie 300 bis 400 Wörter"), (300, 400))
        self.assertEqual(rubric.word_range("Rédigez un texte de 250 à 300 mots"), (250, 300))
        self.assertEqual(rubric.word_range("Scrivi 200-250 parole"), (200, 250))
        self.assertEqual(rubric.word_range("Écrivez entre 150 et 180 mots"), (150, 180))
        self.assertEqual(rubric.word_range("Scriva tra 120 e 150 parole"), (120, 150))
        self.assertEqual(rubric.word_range("zwischen 180 und 250 Wörter"), (180, 250))
        self.assertEqual(rubric.word_range("between 180 and 250 words"), (180, 250))
        self.assertIsNone(rubric.word_range("Write an essay"))


if __name__ == "__main__":
    unittest.main()

"""Run from the repository root with python -m unittest src.analysis.test_holdout."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from src.analysis.freeze_holdout import EXTERNAL, KEY, MASKED, freeze
from src.analysis.validate_predictions import score_frozen
from src.modeling import split_data


class HoldoutTest(unittest.TestCase):
    def test_four_tier_rehearsal(self):
        # Generated schools exercise all four categories without using real labels.
        rows = []
        for i, sid in enumerate(sorted(EXTERNAL) + [f"X{n:03d}" for n in range(44)]):
            for year in (2024, 2025):
                rows.append([sid, "A", year, split_data.CATEGORY_ORDER[i % 4],
                             500+i, 5000+i, 25, 1000+i, 625-i, 900+i, 635-i])
        panel = pd.DataFrame(rows, columns=KEY + ["category", "teacher_count",
                             "student_count", "school_budget",
                             "min_rank", "min_score", "avg_rank", "avg_score"])
        external = panel.school_id.isin(EXTERNAL)
        export = panel.drop(columns=["min_score", "avg_rank", "avg_score"])
        features = (export.loc[~external], export.loc[external])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "exercise"
            with self.assertRaises(ValueError):
                freeze(panel, features, split_data, root)
            with self.assertRaisesRegex(ValueError, "Missing panel outcome columns: avg_score"):
                freeze(panel.drop(columns="avg_score"), features, split_data, root, rehearsal=True)
            result = freeze(panel, features, split_data, root, rehearsal=True)
            self.assertTrue(result["rehearsal"])
            self.assertRegex(result["fold_version"], r"^[0-9a-f]{40}$")
            self.assertEqual((result["seed"], result["n_folds"], result["val_schools"]),
                             (20261210, 5, 10))
            handoff = root / "for_c"
            self.assertEqual({path.name for path in handoff.iterdir()},
                             {"train.csv", "panel_clean_blind.csv"})
            train_path = handoff / "train.csv"
            train = pd.read_csv(train_path)
            self.assertTrue(train.cv_fold.notna().all())
            self.assertTrue(train.groupby("school_id").cv_fold.nunique().eq(1).all())
            self.assertEqual(hashlib.sha256(train_path.read_bytes()).hexdigest(),
                             result["sha256"]["train"])
            folds = train[["school_id", "cv_fold"]].drop_duplicates()
            self.assertEqual(folds.school_id.nunique(), 34)
            self.assertEqual(sorted(folds.cv_fold.value_counts()), [6, 7, 7, 7, 7])
            held = ~panel.school_id.isin(folds.school_id)
            blind = pd.read_csv(handoff / "panel_clean_blind.csv")
            self.assertEqual(held.sum(), 26)
            self.assertTrue(blind.loc[held, MASKED].isna().all().all())
            pd.testing.assert_frame_equal(blind.loc[~held], panel.loc[~held], check_dtype=False)
            val = pd.read_csv(root / "private/val.csv")
            self.assertFalse(set(val.school_id) & (set(folds.school_id) | EXTERNAL))
            self.assertFalse(any(s in json.dumps(result) for s in val.school_id))
            fake = val[KEY].assign(prediction=1200)
            path = root / "predictions.csv"
            fake.iloc[1:].to_csv(path, index=False)
            with self.assertRaises(ValueError):
                score_frozen(root, path, path)
            fake.to_csv(path, index=False)
            scores = score_frozen(root, path, path)
            self.assertEqual(scores["main_model"]["overall"]["rows"], len(val))
            with self.assertRaises(FileExistsError):
                score_frozen(root, path, path)

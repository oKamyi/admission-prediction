# -*- coding: utf-8 -*-
"""滚动/预测入口的最小回归测试。

运行：python -m unittest src.modeling.test_rolling
覆盖 #29 复核提出的四类问题：
  1. 类别编码必须用训练侧固定映射（验证子集缺参考类别时不得把另一类别编码成基线）
  2. 扩张窗口选权重只能用「年份 < t」的回测结果，无历史年份退回固定权重
  3. 空验证年份不得崩溃，缺样本/缺特征/非正位次必须有明确报错
  4. 正式预测入口的时间边界、唯一键与特征完整性
"""
import os
import sys
import tempfile
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from src.modeling import predict_year as py_entry  # noqa: E402
from src.modeling import rolling  # noqa: E402

CATS = ["985", "211", "双一流", "本科"]


def _panel_rows(schools, provinces, years, base=5000):
    rows = []
    for i, sid in enumerate(schools):
        for province in provinces:
            for year in years:
                rows.append({
                    "school_id": sid, "province": province, "year": year,
                    "category": CATS[i % len(CATS)],
                    "teacher_count": 2000 + 50 * i,
                    "student_count": 20000 + 500 * i,
                    "school_budget": 30.0 + i,
                    "min_rank": base + 300 * i + 100 * (year - years[0]),
                    "min_score": 600, "avg_rank": np.nan, "avg_score": np.nan,
                })
    return pd.DataFrame(rows)


class EncoderTest(unittest.TestCase):
    def setUp(self):
        self.train = pd.DataFrame({
            "category": ["985", "985", "211", "211"],
            "province": ["安徽", "广东", "安徽", "广东"],
        })

    def test_validation_subset_keeps_train_mapping(self):
        """验证子集只有「广东」时，必须编码到广东列，而不是被当成基线。"""
        val = pd.DataFrame({"category": ["985"], "province": ["广东"]})
        enc = rolling.OneHotCategoryEncoder().fit(self.train)
        X_full, unseen_full = enc.transform(self.train.iloc[[1]])
        X_sub, unseen_sub = enc.transform(val)
        self.assertFalse(unseen_full.any())
        self.assertFalse(unseen_sub.any())
        np.testing.assert_allclose(X_full, X_sub)

    def test_unseen_category_is_flagged(self):
        """训练集未出现的类别：unseen 标记为 True，编码结果等价于基线类别。"""
        enc = rolling.OneHotCategoryEncoder().fit(self.train)
        X_unseen, unseen = enc.transform(pd.DataFrame({"category": ["985"], "province": ["火星"]}))
        self.assertTrue(bool(unseen[0]))
        X_base, _ = enc.transform(pd.DataFrame({"category": ["985"], "province": ["安徽"]}))
        np.testing.assert_allclose(X_unseen, X_base)

    def test_unseen_in_train_raises(self):
        enc = rolling.OneHotCategoryEncoder().fit(self.train)
        other = self.train.copy()
        other.loc[0, "province"] = "火星"
        with self.assertRaises(ValueError):
            rolling.build_matrix(other, self.train, [], scale=False, encoder=enc)


class BacktestGuardTest(unittest.TestCase):
    def setUp(self):
        df = _panel_rows([f"S{i:03d}" for i in range(6)], ["广东", "山东"], [2022, 2023])
        df = rolling.derive_features(df)
        df["y"] = np.log(df["min_rank"])
        self.df = df

    def test_empty_year_is_skipped(self):
        out = rolling.run_backtest(self.df, years=[2030])
        self.assertTrue(out.empty)
        for col in ("persistence", "delta_ridge", "delta_hgb"):
            self.assertIn(col, out.columns)

    def test_no_history_year_skipped(self):
        out = rolling.run_backtest(self.df, years=[2022])
        self.assertTrue(out.empty)

    def test_check_rank_output_rejects_bad_values(self):
        keys = [{"school_id": "S001", "province": "广东", "year": 2023}]
        for bad in (np.nan, 0.0, -5.0, np.inf):
            with self.assertRaises(ValueError):
                rolling.check_rank_output("测试", np.array([bad]), keys)


class ExpandingWeightTest(unittest.TestCase):
    def _bt(self):
        rows = []
        for year, n in ((2023, 150), (2024, 150)):
            for i in range(n):
                rows.append({
                    "year": year, "min_rank": 1000.0,
                    "persistence": 1000.0 + (i % 5),
                    "delta_ridge": 995.0,
                    "delta_hgb": 1200.0,
                })
        return pd.DataFrame(rows)

    def test_first_year_falls_back_to_fixed(self):
        bt = self._bt()
        cols = ["persistence", "delta_ridge", "delta_hgb"]
        wmap = rolling.expanding_weights(bt, cols)
        self.assertEqual(wmap[2023][2], 0)                 # 2023 没有更早年份
        np.testing.assert_allclose(wmap[2023][0], np.array(rolling.WEIGHTS))
        self.assertEqual(wmap[2024][2], 150)               # 只用 2023 的 150 行

    def test_weights_ignore_future_years(self):
        bt = self._bt()
        cols = ["persistence", "delta_ridge", "delta_hgb"]
        base = rolling.expanding_weights(bt, cols)[2024][0]
        # 篡改 2025 及以后的数据不应改变 2024 的权重
        extra = pd.DataFrame([{"year": 2025, "min_rank": 1000.0,
                               "persistence": 5000.0, "delta_ridge": 10.0,
                               "delta_hgb": 10.0}] * 200)
        changed = rolling.expanding_weights(pd.concat([bt, extra]), cols)[2024][0]
        np.testing.assert_allclose(base, changed)


class PredictYearTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        schools = [f"S{i:03d}" for i in range(6)]
        panel = _panel_rows(schools, ["广东", "山东"], [2022, 2023, 2024, 2025, 2026])
        self.train = panel[panel["year"] <= 2025].drop(
            columns=["min_score", "avg_rank", "avg_score", "school_budget"])
        self.panel = panel
        self.train_path = os.path.join(self.tmp.name, "train.csv")
        self.panel_path = os.path.join(self.tmp.name, "panel.csv")
        self.train.to_csv(self.train_path, index=False)
        self.panel.to_csv(self.panel_path, index=False)

    def test_output_schema_and_positive_rank(self):
        out, info = py_entry.predict_year(self.train_path, self.panel_path, 2026)
        self.assertEqual(list(out.columns), ["school_id", "province", "year", "prediction"])
        self.assertTrue((out["year"] == 2026).all())
        self.assertTrue((out["prediction"] > 0).all())
        self.assertEqual(len(out), 12)
        self.assertEqual(info["excluded_rows"], 0)

    def test_target_year_labels_do_not_leak(self):
        """改动目标年份的标签，预测结果必须完全一致。"""
        base, _ = py_entry.predict_year(self.train_path, self.panel_path, 2026)
        alt = self.panel.copy()
        mask = alt["year"] == 2026
        alt.loc[mask, "min_rank"] = alt.loc[mask, "min_rank"] * 10
        alt_path = os.path.join(self.tmp.name, "panel_alt.csv")
        alt.to_csv(alt_path, index=False)
        pred_alt, _ = py_entry.predict_year(self.train_path, alt_path, 2026)
        pd.testing.assert_frame_equal(base, pred_alt)

    def test_duplicate_key_rejected(self):
        bad = pd.concat([self.panel, self.panel[self.panel["year"] == 2026].head(1)])
        bad_path = os.path.join(self.tmp.name, "panel_dup.csv")
        bad.to_csv(bad_path, index=False)
        with self.assertRaises(ValueError):
            py_entry.predict_year(self.train_path, bad_path, 2026)

    def test_missing_feature_rejected(self):
        bad = self.panel.copy()
        bad.loc[bad["year"] == 2026, "school_budget"] = np.nan
        bad_path = os.path.join(self.tmp.name, "panel_na.csv")
        bad.to_csv(bad_path, index=False)
        with self.assertRaises(ValueError):
            py_entry.predict_year(self.train_path, bad_path, 2026)

    def test_unknown_year_rejected(self):
        with self.assertRaises(ValueError):
            py_entry.predict_year(self.train_path, self.panel_path, 2031)

    def _write_panel(self, extra, name):
        panel = pd.concat([self.panel, extra], ignore_index=True)
        path = os.path.join(self.tmp.name, name)
        panel.to_csv(path, index=False)
        return path

    def test_cold_rows_keep_anchor_only(self):
        """冷启动行（无本校历史）只保留锚点，不进漂移模型。"""
        extra = _panel_rows(["S999"], ["广东", "山东"], [2026])
        path = self._write_panel(extra, "panel_cold.csv")
        out, info = py_entry.predict_year(self.train_path, path, 2026)
        self.assertEqual(info["cold_rows"], 2)
        self.assertEqual(info["warm_rows"], 12)
        self.assertEqual(info["anchor_levels"].get("cat_prov"), 2)
        for prov in ("广东", "山东"):
            hist = self.train[(self.train["category"] == "985") & (self.train["province"] == prov)]
            expect = int(round(float(hist["min_rank"].median())))
            got = int(out.loc[(out["school_id"] == "S999") & (out["province"] == prov),
                              "prediction"].iloc[0])
            self.assertEqual(got, expect)
            # 与同格的锚点完全一致，说明没有叠加任何漂移外推
            self.assertEqual(got, int(round(rolling.get_anchor(
                {"school_id": "S999", "province": prov, "category": "985"},
                rolling.anchor_tables(self.train))[0])))

    def test_unseen_category_rows_reported(self):
        """训练集未见省份的行必须在摘要里报数，不能静默当基线。"""
        extra = _panel_rows(["S000"], ["火星"], [2026])
        path = self._write_panel(extra, "panel_unseen.csv")
        out, info = py_entry.predict_year(self.train_path, path, 2026)
        self.assertEqual(info["unseen_rows"], 1)
        self.assertEqual(len(info["unseen_keys"]), 1)
        self.assertEqual(info["unseen_keys"][0]["province"], "火星")
        self.assertEqual(len(out), 13)


if __name__ == "__main__":
    unittest.main()

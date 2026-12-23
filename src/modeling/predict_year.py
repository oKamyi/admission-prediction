# -*- coding: utf-8 -*-
"""正式预测入口：已授权历史标签 + 当年特征 → 提交用 predictions.csv

与 src/modeling/rolling.py 共用同一套锚点与漂移模型，差别只在用途：
回测脚本读训练集内部各年，本脚本读「目标年份特征」并输出四列提交文件。

口径约束
--------
* 时间边界：训练与锚点只用「year < --year」的行；目标年份的 min_rank / min_score /
  avg_rank / avg_score 一律不读取（构造输入时就只取特征列），避免任何标签泄漏。
* 锚点回退（与回测一致）：同校同省最近值 -> 同校最近值 -> 类别×省份中位数 ->
  类别中位数 -> 全局中位数；不做跨省替代。
* 模型：ΔRidge(alpha=10) 与 ΔHGB 只作用于热启动行（anchor_level 为 school_province /
  school），预测 pred = 锚点 * exp(0.5 * Δ)；样本不足时该分量退回持久化。
  冷启动行（cat_prov / cat / global）只保留锚点值，不做漂移外推——这部分行未纳入
  滚动回测评估，摘要中以 cold_rows 单独报数。
* 集成：固定权重 0.35 / 0.40 / 0.25（交付口径，协议锁定）。
* 输出：school_id / province / year / prediction 四列，prediction 为有限正整数值。
* 摘要：热/冷启动行数、锚点级别分布、漂移模型状态、训练集未见类别行数（unseen_rows）。

用法
----
    python src/modeling/predict_year.py --year 2026 --out submissions/predictions_2026.csv
    python src/modeling/predict_year.py --year 2026 --check-keys-only   # 只校验输入，不出预测
"""
from __future__ import annotations

import argparse
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from rolling import (  # noqa: E402
    DAMP, DEFAULT_PANEL, DEFAULT_TRAIN, KEY, WEIGHTS,
    anchor_tables, check_rank_output, delta_predict, derive_features, get_anchor, load_data,
)

TARGET_COLS = ["school_id", "province", "year", "category", "teacher_count", "student_count",
               "school_budget"]
FEATURE_COLS = ["teacher_count", "student_count", "school_budget"]
# 目标年份只允许读这些列；标签列一律不进入模型输入
LABEL_COLS = ["min_rank", "min_score", "avg_rank", "avg_score"]
# 只有这两级锚点算热启动（有本校历史），才进漂移模型；其余为冷启动锚点
WARM_LEVELS = ("school_province", "school")


def load_target(panel_path, year):
    """读取目标年份特征行，显式剔除所有标签列。"""
    pa = pd.read_csv(panel_path)
    if "year" not in pa.columns:
        raise ValueError("面板缺少 year 列")
    years = sorted(pa["year"].unique())
    if year not in years:
        raise ValueError("面板中没有 %d 年（现有年份：%s）" % (year, years))
    tgt = pa.loc[pa["year"] == year].copy()
    if tgt.empty:
        raise ValueError("%d 年在面板中没有任何行" % year)
    miss = [c for c in TARGET_COLS if c not in tgt.columns]
    if miss:
        raise ValueError("目标年份缺少必要列：%s" % ", ".join(miss))
    used_labels = [c for c in LABEL_COLS if c in tgt.columns]
    if used_labels:
        # 只是提示：下面按 TARGET_COLS 取列，标签列不会进入特征
        print("[提示] 目标年份存在标签列 %s，已忽略（只取特征列）" % ", ".join(used_labels))
    return tgt[TARGET_COLS].copy()


def check_target(tgt, year):
    """唯一键与特征完整性校验；任何不满足都直接报错，不静默丢行。"""
    dup = tgt.duplicated(KEY, keep=False)
    if dup.any():
        bad = tgt.loc[dup, KEY].head(5).to_dict("records")
        raise ValueError("%d 年存在重复键 %d 行，例如 %s" % (year, int(dup.sum()), bad))
    na = tgt[FEATURE_COLS].isna().any(axis=1)
    if na.any():
        bad = tgt.loc[na, KEY].head(5).to_dict("records")
        raise ValueError("%d 年有 %d 行缺特征（%s），例如 %s" % (
            year, int(na.sum()), "/".join(FEATURE_COLS), bad))
    bad_val = (~np.isfinite(tgt[FEATURE_COLS].to_numpy(dtype=float))).any(axis=1)
    if bad_val.any():
        raise ValueError("%d 年有 %d 行特征非有限值" % (year, int(bad_val.sum())))


def predict_year(train_path, panel_path, year, damp=DAMP):
    """返回 (提交表, 摘要字典)。"""
    hist_all = load_data(train_path, panel_path)
    # 时间边界：只保留 year < target 的标签；目标年及以后的行一律排除并报数
    hist = hist_all[hist_all["year"] < year].copy()
    excluded = hist_all[hist_all["year"] >= year]
    if hist.empty:
        raise ValueError("没有 year < %d 的历史标签可用，无法建锚点" % year)
    if not excluded.empty:
        print("[提示] 已排除 %d 行 year >= %d 的标签（%s 年），不参与训练与锚点" % (
            len(excluded), year, sorted(excluded["year"].unique().tolist())))

    tgt = load_target(panel_path, year)
    check_target(tgt, year)
    overlap = len(tgt.merge(excluded[KEY], on=KEY, how="inner"))
    if overlap:
        print("[提示] %d 年有 %d 行与已排除的同名标签重叠，这些行的标签未被读取" % (year, overlap))

    tabs = anchor_tables(hist)
    anchors, levels = zip(*[get_anchor(r, tabs) for _, r in tgt.iterrows()])
    tgt["anchor"] = anchors
    tgt["anchor_level"] = levels
    keys = tgt[KEY].to_dict("records")
    check_rank_output("%d 年锚点" % year, tgt["anchor"].to_numpy(float), keys)

    tgt = derive_features(tgt)
    a = tgt["anchor"].to_numpy(dtype=float)
    warm = tgt["anchor_level"].isin(list(WARM_LEVELS)).to_numpy()
    # 冷启动行不进漂移模型：回测只覆盖热启动行，这部分外推没有经过评估，
    # 因此只保留锚点/冷启动估计（pred = 锚点），并在摘要里单独报数。
    p_ridge = a.copy()
    p_hgb = a.copy()
    d_ridge = d_hgb = None
    info_ridge = {"n_delta_samples": 0, "unseen_rows": 0, "unseen_keys": []}
    info_hgb = {"n_delta_samples": 0, "unseen_rows": 0, "unseen_keys": []}
    if warm.any():
        d_ridge, info_ridge = delta_predict(hist, tgt[warm], "Ridge", return_info=True)
        d_hgb, info_hgb = delta_predict(hist, tgt[warm], "HGB", return_info=True)
        if d_ridge is not None:
            p_ridge[warm] = a[warm] * np.exp(damp * d_ridge)
        if d_hgb is not None:
            p_hgb[warm] = a[warm] * np.exp(damp * d_hgb)
    pred = WEIGHTS[0] * a + WEIGHTS[1] * p_ridge + WEIGHTS[2] * p_hgb
    check_rank_output("%d 年集成预测" % year, pred, keys)

    out = pd.DataFrame({
        "school_id": tgt["school_id"].to_numpy(),
        "province": tgt["province"].to_numpy(),
        "year": int(year),
        "prediction": np.rint(pred).astype(int),
    })
    if (out["prediction"] <= 0).any():
        raise ValueError("集成预测取整后出现 <= 0 的位次")
    unseen_rows = int(max(info_ridge["unseen_rows"], info_hgb["unseen_rows"]))
    unseen_keys = info_ridge["unseen_keys"] or info_hgb["unseen_keys"]
    info = {
        "year": int(year),
        "n_rows": int(len(out)),
        "warm_rows": int(warm.sum()),
        "cold_rows": int((~warm).sum()),
        "cold_rows_policy": "anchor_only（未进漂移模型，未纳入滚动回测）",
        "anchor_levels": tgt["anchor_level"].value_counts().to_dict(),
        "delta_ridge": "on" if d_ridge is not None else "fallback_persistence",
        "delta_hgb": "on" if d_hgb is not None else "fallback_persistence",
        "n_delta_samples": int(info_ridge["n_delta_samples"]),
        "unseen_rows": unseen_rows,
        "unseen_keys": unseen_keys,
        "weights": list(WEIGHTS),
        "damp": damp,
        "history_years": sorted(hist["year"].unique().tolist()),
        "excluded_rows": int(len(excluded)),
    }
    return out, info


def main(argv=None):
    ap = argparse.ArgumentParser(description="按年生成提交用预测（只读历史标签）")
    ap.add_argument("--train", default=DEFAULT_TRAIN, help="训练集 csv（历史标签）")
    ap.add_argument("--panel", default=DEFAULT_PANEL, help="面板 csv（提供当年特征）")
    ap.add_argument("--year", type=int, required=True, help="目标年份，例 2026")
    ap.add_argument("--out", default=None, help="输出 csv 路径；缺省打印摘要")
    ap.add_argument("--check-keys-only", action="store_true", help="只做输入校验，不输出预测")
    args = ap.parse_args(argv)

    if args.check_keys_only:
        tgt = load_target(args.panel, args.year)
        check_target(tgt, args.year)
        print("%d 年输入校验通过：%d 行，键唯一，特征齐全" % (args.year, len(tgt)))
        return

    out, info = predict_year(args.train, args.panel, args.year)
    print("预测完成：%d 年 %d 行" % (info["year"], info["n_rows"]))
    print("  热启动 %d 行（进漂移模型）/ 冷启动 %d 行（%s）" % (
        info["warm_rows"], info["cold_rows"], info["cold_rows_policy"]))
    print("  锚点级别分布 %s" % info["anchor_levels"])
    print("  漂移模型 ΔRidge=%s ΔHGB=%s｜漂移样本 %d｜权重 %s｜阻尼 %.2f" % (
        info["delta_ridge"], info["delta_hgb"], info["n_delta_samples"],
        "/".join("%.2f" % w for w in info["weights"]), info["damp"]))
    if info["unseen_rows"]:
        print("  [警告] %d 行含训练集未见类别（已编码为基线），例如 %s" % (
            info["unseen_rows"], info["unseen_keys"]))
    print("  历史年份 %s" % info["history_years"])
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        out.to_csv(args.out, index=False, encoding="utf-8-sig")
        print("  已写出 %s" % args.out)
    else:
        print(out.head(10).to_string(index=False))


if __name__ == "__main__":
    main()

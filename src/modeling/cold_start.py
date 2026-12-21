# -*- coding: utf-8 -*-
"""模型模块 A：冷启动（没有历史位次的学校）—— 分级收缩 + 中位数基线 + 留一校评测

口径（与 experiments/05、07 一致）
--------------------------------
* 目标：min_rank（最低录取位次），在对数空间 log(min_rank) 上建模，预测时 exp 回位次
  再取正整数（位次是整数，最小 1）。
* 分级收缩（shrink_k3）：先算 (category, province) 单元格内 log 位次均值 mu 与样本数 n，
  再向「该类别」的 log 位次均值 cm 收缩：exp((n*mu + k*cm)/(n+k))，k 为伪样本数，默认 3。
  单元格不存在时退化为 exp(cm)；类别也不存在时退化为全局 log 均值。
* 中位数基线：训练集 (category, province) 的原始位次中位数，缺失退化到全局中位数。
* 评测：留一校（LOYO，A2 口径）——每折留出一所学校，用其余学校拟合，合并后按
  「行」算合并 MAE / 中位相对误差，按「校」算候选 vs 基线的胜负与二项检验 p 值。

用法
----
    python src/modeling/cold_start.py                       # 用默认相对路径（#33 结案归档）
    python src/modeling/cold_start.py --train <train.csv> [--panel <panel.csv>] [--k 3]
"""
from __future__ import annotations

import argparse
import os
from math import comb

import numpy as np
import pandas as pd

# 结案归档（#33）：data/evaluation/final/ 内文件与评测期 C-training-PR26-CANDIDATE 同源。
# 评测期复现可显式传 --train / --panel 指向私有训练包。
DEFAULT_TRAIN = os.path.join("data", "evaluation", "final", "train.csv")
DEFAULT_PANEL = os.path.join("data", "evaluation", "final", "panel_clean_pr26_candidate.csv")
KEY = ["school_id", "province", "year"]
K_SHRINK = 3.0


def load_data(train_path=DEFAULT_TRAIN, panel_path=None):
    """读训练集。panel 可选：只用于把 school_budget 并进来备用，收缩模型本身不用它。"""
    df = pd.read_csv(train_path).dropna(subset=["min_rank"]).copy()
    if panel_path and os.path.exists(panel_path):
        pa = pd.read_csv(panel_path)
        cols = KEY + [c for c in ["school_budget"] if c in pa.columns]
        df = df.merge(pa[cols], on=KEY, how="left", validate="one_to_one")
    return df


def fit_predict_shrink(fit, hold, k=K_SHRINK):
    """对数空间分级收缩：(category, province) 单元格均值向类别均值收缩，k 为伪样本数。"""
    lf = np.log(fit["min_rank"].to_numpy(dtype=float))
    cat_mean = pd.Series(lf).groupby(fit["category"].to_numpy()).mean()
    cell = pd.Series(lf).groupby(
        [fit["category"].to_numpy(), fit["province"].to_numpy()]
    ).agg(["mean", "size"])
    glob = float(lf.mean())
    out = np.empty(len(hold), dtype=float)
    for i, (c, p) in enumerate(
        zip(hold["category"].to_numpy(), hold["province"].to_numpy())
    ):
        cm = float(cat_mean.get(c, glob))
        if (c, p) in cell.index:
            mu = float(cell.loc[(c, p), "mean"])
            n = float(cell.loc[(c, p), "size"])
            out[i] = (n * mu + k * cm) / (n + k)
        else:
            out[i] = cm
    return np.exp(out)


def fit_predict_median(fit, hold):
    """基线：(category, province) 原始位次中位数，缺失退化到全局中位数。"""
    med = fit.groupby(["category", "province"])["min_rank"].median()
    glob = float(fit["min_rank"].median())
    return np.array(
        [float(med.get((c, p), glob)) for c, p in
         zip(hold["category"].to_numpy(), hold["province"].to_numpy())],
        dtype=float,
    )


def loyo_predict(df, predict_fn, **kw):
    """留一校（LOYO）：逐校留出，返回与 df 行序对齐的预测。"""
    pred = np.empty(len(df), dtype=float)
    for s in sorted(df["school_id"].unique()):
        m = (df["school_id"] == s).to_numpy()
        pred[m] = predict_fn(df[~m], df[m], **kw)
    return pred


def to_positive_int(pred):
    """位次是正整数：四舍五入并截断到 >= 1。"""
    return np.clip(np.rint(np.asarray(pred, dtype=float)), 1, None)


def binom_p(wins, n):
    """单侧二项检验：H0 胜率 = 0.5，返回 P(X >= wins)。"""
    return float(sum(comb(n, i) * 0.5 ** n for i in range(wins, n + 1)))


def evaluate(df, pred_cand, pred_base):
    """合并 MAE / 中位相对误差（按行），逐校胜负与二项检验（按校）。"""
    y = df["min_rank"].to_numpy(dtype=float)
    e_c = np.abs(pred_cand - y)
    e_b = np.abs(pred_base - y)
    sch = pd.DataFrame({
        "school_id": df["school_id"].to_numpy(),
        "cat": df["category"].to_numpy(),
        "e_c": e_c, "e_b": e_b,
    }).groupby(["school_id", "cat"]).agg(
        n=("e_c", "size"), mae_c=("e_c", "mean"), mae_b=("e_b", "mean")
    ).reset_index()
    sch["win"] = sch["mae_c"] < sch["mae_b"]
    wins, n_school = int(sch["win"].sum()), len(sch)
    return {
        "n_rows": len(df),
        "n_school": n_school,
        "mae_cand": float(e_c.mean()),
        "mae_base": float(e_b.mean()),
        "gain": float(1.0 - e_c.mean() / e_b.mean()),
        "mre_cand": float(np.median(e_c / y)),
        "mre_base": float(np.median(e_b / y)),
        "wins": wins,
        "losses": n_school - wins,
        "win_rate": wins / n_school,
        "binom_p": binom_p(wins, n_school),
        "by_cat": sch.groupby("cat").agg(
            schools=("win", "size"), wins=("win", "sum"))
        .assign(losses=lambda x: x["schools"] - x["wins"]),
    }


def main():
    ap = argparse.ArgumentParser(description="冷启动分级收缩 + 中位数基线 + 留一校评测")
    ap.add_argument("--train", default=DEFAULT_TRAIN, help="训练集 csv 路径（缺省 #33 归档 data/evaluation/final/train.csv）")
    ap.add_argument("--panel", default=None, help="面板 csv 路径（可选，仅用于并入 school_budget）")
    ap.add_argument("--k", type=float, default=K_SHRINK, help="收缩伪样本数 k（默认 3）")
    args = ap.parse_args()

    df = load_data(args.train, args.panel)
    print("训练集 %s | %d 行 / %d 校 | k=%g" % (
        args.train, len(df), df["school_id"].nunique(), args.k))

    pred_shrink = to_positive_int(loyo_predict(df, fit_predict_shrink, k=args.k))
    pred_base = to_positive_int(loyo_predict(df, fit_predict_median))
    m_s = evaluate(df, pred_shrink, pred_base)
    m_b = evaluate(df, pred_base, pred_shrink)

    print("留一校（LOYO）结果")
    print("  %-16s %10s %12s" % ("模型", "合并MAE", "中位相对误差"))
    print("  %-16s %10.0f %11.2f%%" % ("shrink_k%g" % args.k, m_s["mae_cand"], 100 * m_s["mre_cand"]))
    print("  %-16s %10.0f %11.2f%%" % ("median_baseline", m_b["mae_cand"], 100 * m_b["mre_cand"]))
    print("  合并 MAE 增益 %+.2f%%（%.0f vs %.0f）" % (
        100 * m_s["gain"], m_s["mae_cand"], m_s["mae_base"]))
    print("  逐校胜负 %d 胜 / %d 负（共 %d 校），胜率 %.1f%%，二项检验 p=%.4f" % (
        m_s["wins"], m_s["losses"], m_s["n_school"], 100 * m_s["win_rate"], m_s["binom_p"]))
    print("  分档胜负：")
    for c, r in m_s["by_cat"].iterrows():
        print("    %-6s %2d-%2d" % (c, int(r["wins"]), int(r["losses"])))


if __name__ == "__main__":
    main()

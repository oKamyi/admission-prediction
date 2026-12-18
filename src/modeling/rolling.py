# -*- coding: utf-8 -*-
"""模型模块 B：逐年滚动（扩张窗口）—— 锚点持久化 + 对数漂移模型 + 加权集成

口径（与 experiments/05 run_warm / 04 online 一致）
--------------------------------
* 锚点（三级回退）：上年同校同省真实位次 -> 同校最近值 -> 同类别同省份中位数
  （再退类别中位数、全局中位数）。锚点级别为 school_province / school 的行才算「热启动」，
  只有这些行进入滚动回测；冷启动行交给 src_modeling_cold_start.py。
* 漂移目标：y_delta = log(当年位次) - log(上年位次)，即对数漂移；样本为同一 (校, 省)
  相邻年份（间隔 > 2 年不构成样本）的历史行。
* 特征：log 预算 / log 教师 / log 学生 / log 生师比 / log 生均预算 / log 锚点
  （全部 log1p）+ 类别哑变量（含省份哑变量，drop_first）。
* 模型：ΔRidge(alpha=10，数值特征标准化) 与 ΔHGB(HistGBDT，max_iter=120，lr=0.05，
  max_leaf_nodes=7，min_samples_leaf=20，seed=42)。
* 预测：pred = 锚点 * exp(0.5 * Δ)，0.5 为阻尼系数（抑制漂移外推）。
* 回测：2023–2026 逐年扩张窗口（只用当年之前的数据训练）。
* 集成：0.35 * 持久化 + 0.40 * ΔRidge + 0.25 * ΔHGB（权重由全样本单纯形网格搜索得到），
  另报留一年（LOYO）重心权重下的嵌套 MAE，作为不泄露的选择口径。

用法
----
    python src_modeling_rolling.py                     # 默认相对路径
    python src_modeling_rolling.py --train <train.csv> --panel <panel.csv>
"""
from __future__ import annotations

import argparse
import os

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

DEFAULT_TRAIN = os.path.join("data", "real", "train.csv")
DEFAULT_PANEL = os.path.join("data", "real", "panel_clean_blind.csv")
KEY = ["school_id", "province", "year"]
CAT_COLS = ["category", "province"]
NUM_FEATURES = ["log_budget", "log_teacher", "log_student", "log_stu_teacher",
                "log_budget_per_student", "log_prev"]
DAMP = 0.5
SEED = 42
TEST_YEARS = [2023, 2024, 2025, 2026]
WEIGHTS = (0.35, 0.40, 0.25)  # 持久化 / ΔRidge / ΔHGB


def load_data(train_path=DEFAULT_TRAIN, panel_path=DEFAULT_PANEL):
    """训练集并入面板的 school_budget，并派生对数特征与 log 目标。"""
    tr = pd.read_csv(train_path)
    pa = pd.read_csv(panel_path)
    df = tr.merge(pa[KEY + ["school_budget"]], on=KEY, how="left", validate="one_to_one")
    assert df["school_budget"].notna().all(), "存在没有 school_budget 的行"
    df["log_budget"] = np.log1p(df["school_budget"])
    df["log_teacher"] = np.log1p(df["teacher_count"])
    df["log_student"] = np.log1p(df["student_count"])
    df["log_stu_teacher"] = np.log1p(df["student_count"] / df["teacher_count"])
    df["log_budget_per_student"] = np.log1p(df["school_budget"] / df["student_count"])
    df["y"] = np.log(df["min_rank"])
    return df


def anchor_tables(tr):
    """锚点表：上年同校同省 / 同校最近值 / 类别×省份中位数 / 类别中位数 / 全局中位数。"""
    srt = tr.sort_values("year")
    last_sp = srt.groupby(["school_id", "province"])["min_rank"].last().to_dict()
    last_s = srt.groupby("school_id")["min_rank"].last().to_dict()
    med_cp = tr.groupby(["category", "province"])["min_rank"].median().to_dict()
    med_c = tr.groupby("category")["min_rank"].median().to_dict()
    med_g = float(tr["min_rank"].median())
    return last_sp, last_s, med_cp, med_c, med_g


def get_anchor(row, tabs):
    """按三级回退取锚点，并返回锚点级别（用于区分热/冷启动）。"""
    last_sp, last_s, med_cp, med_c, med_g = tabs
    k_sp = (row["school_id"], row["province"])
    if k_sp in last_sp:
        return float(last_sp[k_sp]), "school_province"
    if row["school_id"] in last_s:
        return float(last_s[row["school_id"]]), "school"
    k_cp = (row["category"], row["province"])
    if k_cp in med_cp:
        return float(med_cp[k_cp]), "cat_prov"
    if row["category"] in med_c:
        return float(med_c[row["category"]]), "cat"
    return med_g, "global"


def build_matrix(tr, va, nums, scale):
    """类别哑变量（按训练侧列对齐）+ 数值特征（中位数填补，Ridge 时标准化）。"""
    cat_tr = pd.get_dummies(tr[CAT_COLS], drop_first=True, dtype=float)
    cols = list(cat_tr.columns)
    cat_va = pd.get_dummies(va[CAT_COLS], drop_first=True, dtype=float).reindex(
        columns=cols, fill_value=0.0)
    Xtr = pd.concat([cat_tr.reset_index(drop=True), tr[nums].reset_index(drop=True)], axis=1)
    Xva = pd.concat([cat_va.reset_index(drop=True), va[nums].reset_index(drop=True)], axis=1)
    if nums:
        med = tr[nums].median()
        Xtr[nums] = Xtr[nums].fillna(med)
        Xva[nums] = Xva[nums].fillna(med)
    if scale and nums:
        sc = StandardScaler().fit(Xtr[nums])
        Xtr = Xtr.copy()
        Xva = Xva.copy()
        Xtr[nums] = sc.transform(Xtr[nums])
        Xva[nums] = sc.transform(Xva[nums])
    return Xtr.values, Xva.values


def build_delta_train(tr):
    """构造对数漂移训练样本：同 (校, 省) 相邻年份行差分，间隔 > 2 年跳过。"""
    tr = tr.sort_values(["school_id", "province", "year"])
    recs = []
    for _, g in tr.groupby(["school_id", "province"]):
        g = g.sort_values("year")
        for i in range(1, len(g)):
            cur, prev = g.iloc[i], g.iloc[i - 1]
            if cur["year"] - prev["year"] > 2:
                continue
            recs.append({
                "y_delta": cur["y"] - prev["y"],
                "log_budget": cur["log_budget"],
                "log_teacher": cur["log_teacher"],
                "log_student": cur["log_student"],
                "log_stu_teacher": cur["log_stu_teacher"],
                "log_budget_per_student": cur["log_budget_per_student"],
                "log_prev": prev["y"],
                "category": cur["category"],
                "province": cur["province"],
            })
    return pd.DataFrame(recs)


def delta_predict(tr, va, kind="Ridge"):
    """预测对数漂移 Δ；样本不足 12 条时返回 None（调用方退回持久化）。"""
    wt = build_delta_train(tr)
    if len(wt) < 12:
        return None
    va2 = va.copy()
    va2["log_prev"] = np.log(va2["anchor"].to_numpy(dtype=float))
    Xtr, Xva = build_matrix(wt, va2, NUM_FEATURES, scale=(kind == "Ridge"))
    if kind == "Ridge":
        model = Ridge(alpha=10.0)
    else:
        model = HistGradientBoostingRegressor(
            max_iter=120, learning_rate=0.05, max_leaf_nodes=7,
            min_samples_leaf=20, random_state=SEED)
    model.fit(Xtr, wt["y_delta"].to_numpy())
    return model.predict(Xva)


def run_backtest(df, years=TEST_YEARS, damp=DAMP):
    """扩张窗口逐年回测，返回逐行预测表（持久化 / ΔRidge / ΔHGB，均带阻尼）。"""
    blocks = []
    for t in years:
        tr = df[df["year"] < t]
        va = df[df["year"] == t].copy()
        tabs = anchor_tables(tr)
        anchors, levels = zip(*[get_anchor(r, tabs) for _, r in va.iterrows()])
        va["anchor"] = anchors
        va["anchor_level"] = levels
        # 只回测有真实历史锚点的行（热启动）
        keep = ["school_id", "category", "province", "year", "min_rank", "anchor"] + NUM_FEATURES[:-1]
        warm = va[va["anchor_level"].isin(["school_province", "school"])][keep].copy()
        if warm.empty:
            continue
        a = warm["anchor"].to_numpy(dtype=float)
        d_ridge = delta_predict(tr, warm, "Ridge")
        d_hgb = delta_predict(tr, warm, "HGB")
        warm["persistence"] = a
        warm["delta_ridge"] = a * np.exp(damp * d_ridge) if d_ridge is not None else a
        warm["delta_hgb"] = a * np.exp(damp * d_hgb) if d_hgb is not None else a
        blocks.append(warm)
    return pd.concat(blocks).sort_values(["year", "school_id"]).reset_index(drop=True)


def mae(pred, true):
    return float(np.mean(np.abs(np.asarray(pred, dtype=float) - np.asarray(true, dtype=float))))


def simplex_weights(P, y, step=0.05):
    """单纯形网格搜索最优权重（三模型，权重步长 step，首个最优保留）。"""
    grid = np.arange(0.0, 1.0 + 1e-9, step)
    best_mae, best_w = np.inf, None
    for a in grid:
        for b in grid:
            c = 1.0 - a - b
            if c < -1e-9 or c > 1.0 + 1e-9:
                continue
            w = np.array([a, b, c])
            m = mae(P @ w, y)
            if m < best_mae:
                best_mae, best_w = m, w
    return best_w, float(best_mae)


def main():
    ap = argparse.ArgumentParser(description="逐年滚动回测：持久化 / ΔRidge / ΔHGB / 集成")
    ap.add_argument("--train", default=DEFAULT_TRAIN, help="训练集 csv 路径")
    ap.add_argument("--panel", default=DEFAULT_PANEL, help="面板 csv 路径（提供 school_budget）")
    args = ap.parse_args()

    df = load_data(args.train, args.panel)
    bt = run_backtest(df)
    cols = ["persistence", "delta_ridge", "delta_hgb"]
    names = {"persistence": "持久化", "delta_ridge": "ΔRidge(a=10)", "delta_hgb": "ΔHGB"}

    print("滚动回测（扩张窗口，阻尼 %.2f）| 训练集 %s | 热启动行 %d" % (
        DAMP, args.train, len(bt)))
    print("\n%-6s %5s %10s %10s %10s %10s" % (
        "年份", "n", names["persistence"], names["delta_ridge"], names["delta_hgb"], "集成"))
    y_all = bt["min_rank"].to_numpy(dtype=float)
    for t, g in bt.groupby("year"):
        ens = g[list(cols)].to_numpy(dtype=float) @ np.array(WEIGHTS)
        print("%-6d %5d %10.0f %10.0f %10.0f %10.0f" % (
            t, len(g), mae(g["persistence"], g["min_rank"]),
            mae(g["delta_ridge"], g["min_rank"]), mae(g["delta_hgb"], g["min_rank"]),
            mae(ens, g["min_rank"])))

    print("\n合并（按行）MAE")
    for c in cols:
        print("  %-14s %8.0f" % (names[c], mae(bt[c], bt["min_rank"])))
    ens = bt[list(cols)].to_numpy(dtype=float) @ np.array(WEIGHTS)
    print("  %-14s %8.0f  （固定权重 %.2f/%.2f/%.2f）" % (
        "集成", mae(ens, bt["min_rank"]), *WEIGHTS))

    # 留一年嵌套口径：权重只在其余年份上选，再预测被留出年份
    fold_maes = []
    for yr in sorted(bt["year"].unique()):
        m = (bt["year"] == yr).to_numpy()
        P = bt.loc[~m, list(cols)].to_numpy(dtype=float)
        w, _ = simplex_weights(P, y_all[~m])
        fold_maes.append(mae(bt.loc[m, list(cols)].to_numpy(dtype=float) @ w, y_all[m]))
    print("  集成（留一年嵌套）%8.0f  逐年 %s" % (
        float(np.mean(fold_maes)), " / ".join("%.0f" % x for x in fold_maes)))

    # 全样本最优权重（用于核对 0.35/0.40/0.25 的来源）
    w_full, m_full = simplex_weights(bt[list(cols)].to_numpy(dtype=float), y_all)
    print("  全样本最优权重 %s -> MAE %.0f" % (
        "/".join("%.2f" % x for x in w_full), m_full))


if __name__ == "__main__":
    main()

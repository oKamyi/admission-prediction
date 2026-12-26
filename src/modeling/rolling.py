# -*- coding: utf-8 -*-
"""模型模块 B：逐年滚动（扩张窗口）—— 锚点持久化 + 对数漂移模型 + 加权集成

口径（与 experiments/05 run_warm / 04 online 一致）
--------------------------------
* 锚点（三级回退）：上年同校同省真实位次 -> 同校最近年份中位数 -> 同类别同省份中位数
  （再退类别中位数、全局中位数）。锚点级别为 school_province / school 的行才算「热启动」，
  只有这些行进入滚动回测；其中 school 级为同校跨省回退，取值与输入行序无关。
  冷启动行交给 src/modeling/cold_start.py。
* 漂移目标：y_delta = log(当年位次) - log(上年位次)，即对数漂移；样本为同一 (校, 省)
  相邻年份（间隔 > 2 年不构成样本）的历史行。
* 特征：log 预算 / log 教师 / log 学生 / log 生师比 / log 生均预算 / log 锚点
  （全部 log1p）+ 类别哑变量（含省份哑变量，drop_first）。
* 类别编码：由训练侧拟合固定的 OneHotEncoder(handle_unknown="ignore", drop="first")，
  验证侧只做 transform，不再各自做 get_dummies；训练集未出现的类别编码为全零并单独计数，
  避免旧实现里「验证子集缺参考类别 -> 另一类别被误编码成基线」的问题。
* 模型：ΔRidge(alpha=10，数值特征标准化) 与 ΔHGB(HistGBDT，max_iter=120，lr=0.05，
  max_leaf_nodes=7，min_samples_leaf=20，seed=42)。
* 预测：pred = 锚点 * exp(0.5 * Δ)，0.5 为阻尼系数（抑制漂移外推）。
* 回测：2023–2026 逐年扩张窗口（只用当年之前的数据训练）。
* 集成：0.35 * 持久化 + 0.40 * ΔRidge + 0.25 * ΔHGB。
  权重口径分三种，分别报告、不混用：
    1) 固定权重 0.35/0.40/0.25（交付口径，按协议锁定）；
    2) 扩张窗口选权重：第 t 年只用「年份 < t」的回测结果选权重，无历史年份退回固定权重；
    3) 全样本最优权重：仅作样本内诊断，不可用于对外比较（会用到当年及以后的信息）。
  指标同时给「按行合并 MAE」与「年度宏平均 MAE」两种口径，二者不可直接互比。

用法
----
    python src/modeling/rolling.py            # 缺省读 #33 归档：train.csv + panel_clean_pr26_candidate.csv
    python src/modeling/rolling.py --train data/evaluation/final/train.csv \
        --panel data/evaluation/final/panel_clean_pr26_candidate.csv
    python src/modeling/predict_year.py --year 2026 --out submissions/predictions_2026.csv
"""
from __future__ import annotations

import argparse
import os

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.preprocessing import OneHotEncoder, StandardScaler

# 结案归档（#33）：与评测期 C-training-PR26-CANDIDATE 同源；panel 只用于并 school_budget。
# 归档含完整留出标签，仅作复现与结果分析，不得据此重新选型。
DEFAULT_TRAIN = os.path.join("data", "evaluation", "final", "train.csv")
DEFAULT_PANEL = os.path.join("data", "evaluation", "final", "panel_clean_pr26_candidate.csv")
KEY = ["school_id", "province", "year"]
CAT_COLS = ["category", "province"]
NUM_FEATURES = ["log_budget", "log_teacher", "log_student", "log_stu_teacher",
                "log_budget_per_student", "log_prev"]
DAMP = 0.5
SEED = 42
TEST_YEARS = [2023, 2024, 2025, 2026]
WEIGHTS = (0.35, 0.40, 0.25)  # 持久化 / ΔRidge / ΔHGB
MIN_DELTA_SAMPLES = 12      # 漂移模型最少训练样本
MIN_PRIOR_ROWS = 100        # 扩张窗口选权重所需的最少历史回测行数


class OneHotCategoryEncoder:
    """训练侧拟合的固定类别映射（drop="first"）。

    验证侧只做 transform：训练集出现过的类别严格对应到训练时的列；
    训练集未出现的类别由 handle_unknown="ignore" 编码为全零，并通过 unseen 标记返回，
    由调用方决定是否告警/剔除，而不是静默当成基线类别。
    """

    def __init__(self, cat_cols=CAT_COLS):
        self.cat_cols = list(cat_cols)
        self.levels = {}
        self.encoder = None

    def fit(self, df):
        self.levels = {c: set(df[c].astype(str).unique()) for c in self.cat_cols}
        try:
            self.encoder = OneHotEncoder(handle_unknown="ignore", drop="first",
                                         sparse_output=False)
        except TypeError:  # scikit-learn < 1.2
            self.encoder = OneHotEncoder(handle_unknown="ignore", drop="first", sparse=False)
        self.encoder.fit(df[self.cat_cols].astype(str))
        return self

    def transform(self, df):
        X = np.asarray(self.encoder.transform(df[self.cat_cols].astype(str)), dtype=float)
        unseen = np.zeros(len(df), dtype=bool)
        for c in self.cat_cols:
            unseen |= ~df[c].astype(str).isin(self.levels[c]).to_numpy()
        return X, unseen


def derive_features(df):
    """由原始列派生对数特征；不做任何标签相关运算。"""
    df = df.copy()
    df["log_budget"] = np.log1p(df["school_budget"])
    df["log_teacher"] = np.log1p(df["teacher_count"])
    df["log_student"] = np.log1p(df["student_count"])
    df["log_stu_teacher"] = np.log1p(df["student_count"] / df["teacher_count"])
    df["log_budget_per_student"] = np.log1p(df["school_budget"] / df["student_count"])
    return df


def load_data(train_path=DEFAULT_TRAIN, panel_path=DEFAULT_PANEL):
    """训练集并入面板的 school_budget，并派生对数特征与 log 目标。"""
    tr = pd.read_csv(train_path)
    pa = pd.read_csv(panel_path)
    miss = [c for c in ("teacher_count", "student_count") if c not in tr.columns]
    if miss:
        raise ValueError("训练集缺少原始特征列：%s" % ", ".join(miss))
    df = tr.merge(pa[KEY + ["school_budget"]], on=KEY, how="left", validate="one_to_one")
    if df["school_budget"].isna().any():
        bad = df.loc[df["school_budget"].isna(), KEY].head(10).to_dict("records")
        raise ValueError("以下行缺少 school_budget：%s" % bad)
    df = derive_features(df)
    df["y"] = np.log(df["min_rank"])
    return df


def anchor_tables(tr):
    """锚点表：上年同校同省 / 同校最近年份中位数 / 类别×省份中位数 / 类别中位数 / 全局中位数。

    同校回退取该校最近年份全部省份位次的中位数，避免「同校同年多省份取哪一条」随输入
    行序变化；排序键显式写全，保证同一份数据任意行序得到相同锚点。
    """
    srt = tr.sort_values(["school_id", "province", "year"])
    last_sp = srt.groupby(["school_id", "province"])["min_rank"].last().to_dict()
    latest_year = tr.groupby("school_id")["year"].transform("max")
    latest = tr[tr["year"] == latest_year]
    last_s = latest.groupby("school_id")["min_rank"].median().to_dict()
    med_cp = tr.groupby(["category", "province"])["min_rank"].median().to_dict()
    med_c = tr.groupby(["category"])["min_rank"].median().to_dict()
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


def build_matrix(tr, va, nums, scale, encoder=None):
    """类别哑变量（训练侧固定编码）+ 数值特征（中位数填补，Ridge 时标准化）。

    返回 (Xtr, Xva, unseen_va)；unseen_va 标记验证侧出现训练集未见类别的行。
    """
    enc = encoder if encoder is not None else OneHotCategoryEncoder().fit(tr)
    cat_tr, unseen_tr = enc.transform(tr)
    cat_va, unseen_va = enc.transform(va)
    if unseen_tr.any():
        raise ValueError("训练侧出现未拟合的类别，编码器状态异常")
    Xtr = pd.concat([pd.DataFrame(cat_tr), tr[nums].reset_index(drop=True)], axis=1)
    Xva = pd.concat([pd.DataFrame(cat_va), va[nums].reset_index(drop=True)], axis=1)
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
    return Xtr.values, Xva.values, unseen_va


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


def delta_predict(tr, va, kind="Ridge", return_info=False):
    """预测对数漂移 Δ；样本不足 MIN_DELTA_SAMPLES 条时返回 None（调用方退回持久化）。"""
    wt = build_delta_train(tr)
    if len(wt) < MIN_DELTA_SAMPLES:
        return (None, {"n_delta_samples": len(wt), "unseen_rows": 0, "unseen_keys": []}) \
            if return_info else None
    va2 = va.copy()
    va2["log_prev"] = np.log(va2["anchor"].to_numpy(dtype=float))
    Xtr, Xva, unseen = build_matrix(wt, va2, NUM_FEATURES, scale=(kind == "Ridge"))
    if kind == "Ridge":
        model = Ridge(alpha=10.0)
    else:
        model = HistGradientBoostingRegressor(
            max_iter=120, learning_rate=0.05, max_leaf_nodes=7,
            min_samples_leaf=20, random_state=SEED)
    model.fit(Xtr, wt["y_delta"].to_numpy())
    pred = model.predict(Xva)
    if return_info:
        # 未见类别行按全零基线编码：把行数与样例键带回给调用方，避免静默降级
        idx = np.where(unseen)[0][:5]
        keys = va2[KEY].iloc[idx].to_dict("records") if "school_id" in va2.columns else []
        return pred, {"n_delta_samples": len(wt), "unseen_rows": int(unseen.sum()),
                      "unseen_keys": keys}
    return pred


def check_rank_output(name, values, keys):
    """位次输出必须是有限正数（位次定义域）。"""
    a = np.asarray(values, dtype=float)
    bad = ~np.isfinite(a) | (a <= 0)
    if bad.any():
        idx = np.where(bad)[0][:5]
        detail = [str(keys[i] if hasattr(keys, "__getitem__") else "?") for i in idx]
        raise ValueError("%s 出现非有限或非正的位次预测 %d 行，例如 %s"
                         % (name, int(bad.sum()), detail))


def run_backtest(df, years=TEST_YEARS, damp=DAMP, verbose=False):
    """扩张窗口逐年回测，返回逐行预测表（持久化 / ΔRidge / ΔHGB，均带阻尼）。

    空年份直接跳过（旧实现在 zip(*[]) 处会崩溃）；预测完成后校验位次输出为有限正数。
    """
    expected = ["school_id", "category", "province", "year", "min_rank", "anchor",
                "anchor_level", "persistence", "delta_ridge", "delta_hgb"]
    blocks = []
    for t in years:
        tr = df[df["year"] < t]
        va = df[df["year"] == t].copy()
        if tr.empty:
            if verbose:
                print("  [跳过] %d 年：没有更早年份可作训练" % t)
            continue
        if va.empty:
            if verbose:
                print("  [跳过] %d 年：没有待预测行" % t)
            continue
        tabs = anchor_tables(tr)
        anchors, levels = zip(*[get_anchor(r, tabs) for _, r in va.iterrows()])
        va["anchor"] = anchors
        va["anchor_level"] = levels
        check_rank_output("%d 年锚点" % t, va["anchor"].to_numpy(float), va[KEY].to_dict("records"))
        # 只回测有真实历史锚点的行（热启动）
        keep = ["school_id", "category", "province", "year", "min_rank", "anchor"] + NUM_FEATURES[:-1]
        warm = va[va["anchor_level"].isin(["school_province", "school"])][keep].copy()
        if warm.empty:
            if verbose:
                print("  [跳过] %d 年：没有热启动行" % t)
            continue
        a = warm["anchor"].to_numpy(dtype=float)
        d_ridge = delta_predict(tr, warm, "Ridge")
        d_hgb = delta_predict(tr, warm, "HGB")
        warm["persistence"] = a
        warm["delta_ridge"] = a * np.exp(damp * d_ridge) if d_ridge is not None else a
        warm["delta_hgb"] = a * np.exp(damp * d_hgb) if d_hgb is not None else a
        keys = warm[KEY].to_dict("records")
        for c in ("persistence", "delta_ridge", "delta_hgb"):
            check_rank_output("%d 年 %s" % (t, c), warm[c].to_numpy(float), keys)
        blocks.append(warm)
    if not blocks:
        return pd.DataFrame(columns=expected)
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


def expanding_weights(bt, cols, min_prior_rows=MIN_PRIOR_ROWS, step=0.05):
    """扩张窗口选权重：第 t 年只用 year < t 的回测结果；历史不足则退回固定权重。

    返回 {年份: (权重, 依据, 参与选权重的历史行数)}。
    """
    out = {}
    for yr in sorted(bt["year"].unique()):
        prior = bt[bt["year"] < yr]
        if len(prior) < min_prior_rows:
            out[int(yr)] = (np.array(WEIGHTS, dtype=float), "fixed（历史不足）", len(prior))
            continue
        w, _ = simplex_weights(prior[list(cols)].to_numpy(float),
                               prior["min_rank"].to_numpy(float), step=step)
        out[int(yr)] = (w, "expanding", len(prior))
    return out


def macro_mae(bt, col=None, weight_map=None, cols=None, fixed_w=None):
    """年度宏平均 MAE：先算每年 MAE，再对年份取算术平均（与按行合并 MAE 不同口径）。"""
    vals = []
    for yr, g in bt.groupby("year"):
        if weight_map is not None:
            pred = g[list(cols)].to_numpy(float) @ weight_map[int(yr)][0]
        elif fixed_w is not None:
            pred = g[list(cols)].to_numpy(float) @ np.asarray(fixed_w, dtype=float)
        else:
            pred = g[col].to_numpy(float)
        vals.append(mae(pred, g["min_rank"]))
    return float(np.mean(vals)), vals


def main():
    ap = argparse.ArgumentParser(description="逐年滚动回测：持久化 / ΔRidge / ΔHGB / 集成")
    ap.add_argument("--train", default=DEFAULT_TRAIN, help="训练集 csv 路径（缺省 #33 归档）")
    ap.add_argument("--panel", default=DEFAULT_PANEL, help="面板 csv 路径（提供 school_budget；缺省 PR26 候选面板）")
    args = ap.parse_args()

    df = load_data(args.train, args.panel)
    bt = run_backtest(df, verbose=True)
    if bt.empty:
        print("回测没有任何可用年份（热启动行为空），请检查输入年份范围与锚点表。")
        return
    cols = ["persistence", "delta_ridge", "delta_hgb"]
    names = {"persistence": "持久化", "delta_ridge": "ΔRidge(a=10)", "delta_hgb": "ΔHGB"}

    print("滚动回测（扩张窗口，阻尼 %.2f）| 训练集 %s | 热启动行 %d" % (
        DAMP, args.train, len(bt)))
    print("\n%-6s %5s %10s %10s %10s %10s" % (
        "年份", "n", names["persistence"], names["delta_ridge"], names["delta_hgb"], "集成"))
    for t, g in bt.groupby("year"):
        ens = g[cols].to_numpy(dtype=float) @ np.array(WEIGHTS)
        print("%-6d %5d %10.0f %10.0f %10.0f %10.0f" % (
            t, len(g), mae(g["persistence"], g["min_rank"]),
            mae(g["delta_ridge"], g["min_rank"]), mae(g["delta_hgb"], g["min_rank"]),
            mae(ens, g["min_rank"])))

    y_all = bt["min_rank"].to_numpy(dtype=float)
    print("\n合并（按行加权）MAE")
    for c in cols:
        print("  %-22s %8.0f" % (names[c], mae(bt[c], bt["min_rank"])))
    ens_fixed = bt[cols].to_numpy(dtype=float) @ np.array(WEIGHTS)
    print("  %-22s %8.0f  （固定权重 %.2f/%.2f/%.2f，交付口径）" % (
        "集成", mae(ens_fixed, bt["min_rank"]), *WEIGHTS))

    wmap = expanding_weights(bt, cols)
    print("\n扩张窗口权重（第 t 年只用年份 < t 的回测选权重；无历史年份退回固定权重）")
    for yr in sorted(wmap):
        w, how, n_prior = wmap[yr]
        print("  %d 年：权重 %s｜依据 %s｜历史行 %d" % (
            yr, "/".join("%.2f" % x for x in w), how, n_prior))
    ens_exp = np.concatenate([
        (bt.loc[bt["year"] == yr, cols].to_numpy(float) @ wmap[int(yr)][0])
        for yr in sorted(bt["year"].unique())])
    print("  %-22s %8.0f  （扩张窗口选权重）" % ("集成", mae(ens_exp, y_all)))

    # 全样本最优权重：仅样本内诊断，不可对外比较
    w_full, m_full = simplex_weights(bt[cols].to_numpy(float), y_all)
    print("\n样本内诊断（用到当年及以后信息，不可用于对外比较）")
    print("  全样本最优权重 %s -> 按行合并 MAE %.0f" % (
        "/".join("%.2f" % x for x in w_full), m_full))

    print("\n两种口径对照（不可互比）")
    print("  %-16s %12s %12s" % ("方案", "按行合并MAE", "年度宏平均MAE"))
    for c in cols:
        pooled = mae(bt[c], bt["min_rank"])
        macro, _ = macro_mae(bt, c)
        print("  %-16s %12.0f %12.0f" % (names[c], pooled, macro))
    macro_fixed, per_year_fixed = macro_mae(bt, cols=cols, fixed_w=WEIGHTS)
    print("  %-16s %12.0f %12.0f  （逐年 %s）" % (
        "集成(固定权重)", mae(ens_fixed, y_all), macro_fixed,
        " / ".join("%.0f" % x for x in per_year_fixed)))
    macro_exp, per_year_exp = macro_mae(bt, None, wmap, cols)
    print("  %-16s %12.0f %12.0f  （逐年 %s）" % (
        "集成(扩张窗口)", mae(ens_exp, y_all), macro_exp,
        " / ".join("%.0f" % x for x in per_year_exp)))


if __name__ == "__main__":
    main()

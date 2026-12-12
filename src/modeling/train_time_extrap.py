"""C 模块 · 时间外推诊断（丙方案）

用途：把「年份外推」和「跨校泛化」两类评估彻底分开陈述。
本脚本只在**训练校**内部按年份切分，不碰 val / test，不影响冻结的划分产物。

两种协议
    static   训练 2022–2024 → 测试 2025–2026（A 提出的丙方案原始形态）
    roll2024 训练 <2024 → 测试 2024
    roll2025 训练 <2025 → 测试 2025
    roll2026 训练 <2026 → 测试 2026

必须一起看的基线（没有基线的外推数字没有意义）
    B0_persist  同校同省上一年位次直接沿用（"什么都不做"的下限）
    B0_lookup   层次×省 中位数查表（跨校基线的同口径对照）

模型
    M1_ridge    岭回归（线性，可以沿年份趋势外推）
    M2_hgb      直方图梯度提升（树模型，年份超出训练范围时只能卡在最后一个训练年的值）

复跑
    python -m src.modeling.train_time_extrap
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.modeling.train import (
    FeatureBuilder,
    SPLIT_DIR,
    OUT_DIR,
    PANEL_PATH,
    BUDGET_FEATURE,
    LABEL,
    fit_lookup,
    make_models,
    metrics,
    metrics_log,
    predict_lookup,
)

REPO_ROOT = Path(__file__).resolve().parents[2]

PROTOCOLS = {
    "static": {"train_max_year": 2024, "test_years": [2025, 2026]},
    "roll2024": {"train_max_year": 2023, "test_years": [2024]},
    "roll2025": {"train_max_year": 2024, "test_years": [2025]},
    "roll2026": {"train_max_year": 2025, "test_years": [2026]},
}


def _load_train_only() -> pd.DataFrame:
    """只读 train.csv（34 校），并把预算、cv_fold 并进来。"""
    train = pd.read_csv(SPLIT_DIR / "train.csv", encoding="utf-8-sig")
    panel = pd.read_csv(
        PANEL_PATH, usecols=["school_id", "province", "year", BUDGET_FEATURE], encoding="utf-8-sig"
    )
    train = train.merge(panel, on=["school_id", "province", "year"], how="left")
    school_split = pd.read_csv(
        SPLIT_DIR / "school_split.csv", usecols=["school_id", "cv_fold", "split"]
    )
    train = train.merge(school_split[["school_id", "cv_fold", "split"]],
                        on="school_id", how="left", suffixes=("", "_ss"))
    # 守卫：绝不能掺进 val / test 校
    holdout = pd.read_csv(SPLIT_DIR / "val.csv", usecols=["school_id"])
    holdout = set(holdout["school_id"]) | set(
        pd.read_csv(SPLIT_DIR / "test.csv", usecols=["school_id"])["school_id"]
    )
    leaked = set(train["school_id"]) & holdout
    if leaked:
        raise RuntimeError(f"训练集里出现了留出校 {sorted(leaked)}，划分产物有问题")
    return train


def _persistence_predict(hist: pd.DataFrame, future: pd.DataFrame) -> np.ndarray:
    """同校同省上一年位次；无则该校最近年份；再无则 层次×省 中位数。"""
    out = []
    for sid, prov, _, cat in zip(
        future["school_id"], future["province"], future["year"], future["category"]
    ):
        g = hist[(hist["school_id"] == sid) & (hist["province"] == prov)]
        if len(g):
            out.append(float(g.sort_values("year").iloc[-1][LABEL]))
            continue
        g2 = hist[hist["school_id"] == sid]
        if len(g2):
            out.append(float(g2.sort_values("year").iloc[-1][LABEL]))
            continue
        g3 = hist[(hist["category"] == cat) & (hist["province"] == prov)]
        out.append(float(g3[LABEL].median()) if len(g3) else float(hist[LABEL].median()))
    return np.array(out, dtype=float)


def _has_prev(hist: pd.DataFrame, fut: pd.DataFrame) -> np.ndarray:
    """该 校×省 组合在历史里是否有记录（有就直接沿用上一年，无则交给模型）。"""
    seen = set(zip(hist["school_id"], hist["province"]))
    return np.array([(s, p) in seen for s, p in zip(fut["school_id"], fut["province"])])


def _year_col(fb: "FeatureBuilder", feature_set: str) -> int:
    """base 的第 3 列固定是 year_offset（省 one-hot + 层次 one-hot 之后）。"""
    return len(fb.prov_cols) + len(fb.cat_cols)


def _prep(fb: "FeatureBuilder", df: pd.DataFrame, feature_set: str, drop_year: bool) -> np.ndarray:
    X = fb.transform(df, feature_set)
    if drop_year:
        X = np.delete(X, _year_col(fb, feature_set), axis=1)
    return X


def _fit_model(df: pd.DataFrame, feature_set: str, name: str, drop_year: bool = False):
    from sklearn.base import clone
    from sklearn.model_selection import GridSearchCV, GroupKFold

    est_proto, grid = make_models()[name]
    fb = FeatureBuilder(df)
    X = _prep(fb, df, feature_set, drop_year)
    y = np.log(df[LABEL].values.astype(float))
    est = clone(est_proto)
    if grid:
        inner = min(3, int(df["cv_fold"].nunique()))
        search = GridSearchCV(
            est, grid, cv=GroupKFold(n_splits=inner),
            scoring="neg_mean_absolute_error", n_jobs=1,
        )
        search.fit(X, y, groups=df["cv_fold"].values)
        est = search.best_estimator_
    else:
        est.fit(X, y)
    return fb, est


def _row(proto: str, model: str, fs: str, actual_rank, pred_rank, extra: dict | None = None) -> dict:
    m = metrics(actual_rank, pred_rank)
    m.update(metrics_log(actual_rank, pred_rank))
    m.update(protocol=proto, model=model, feature_set=fs)
    if extra:
        m.update(extra)
    return m


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="训练校内部的时间外推诊断")
    parser.add_argument("--features", nargs="*", default=["base", "size"])
    parser.add_argument("--models", nargs="*", default=["M1_ridge", "M2_hgb"])
    parser.add_argument("--drop-year-probe", action="store_true",
                        help="同时跑去掉 year_offset 的变体，用于诊断年份趋势外推是否是偏差来源")
    args = parser.parse_args(argv)

    data = _load_train_only()
    print("=" * 92)
    print("时间外推诊断（只在训练校内按年切分，val/test 不参与）")
    print(f"  训练校 {data['school_id'].nunique()} 校 / {len(data)} 行 / 年份 {sorted(data['year'].unique())}")
    print("!" * 92)
    print("! 注意：本协议与「按校分组 CV」不可比。前者测的是同一批学校跨年，后者测的是没见过的学校。")
    print("!" * 92)
    print()

    rows = []
    by_year_rows = []

    for proto, cfg in PROTOCOLS.items():
        hist = data[data["year"] <= cfg["train_max_year"]]
        fut = data[data["year"].isin(cfg["test_years"])]
        if len(hist) == 0 or len(fut) == 0:
            continue
        actual = fut[LABEL].values.astype(float)
        print(f"[{proto}] 训练 {len(hist)} 行（{sorted(hist['year'].unique())}）"
              f" → 测试 {len(fut)} 行（{sorted(fut['year'].unique())}）")

        # 基线
        p_persist = _persistence_predict(hist, fut)
        rows.append(_row(proto, "B0_persist", "-", actual, p_persist))
        table, glob = fit_lookup(hist)
        p_lk = predict_lookup(table, glob, fut)
        rows.append(_row(proto, "B0_lookup", "-", actual, p_lk))
        print(f"    B0_persist MAE {rows[-2]['mae']:8.0f} R2 {rows[-2]['r2']:7.3f} "
              f"R2(log) {rows[-2]['r2_log']:7.3f} | B0_lookup MAE {rows[-1]['mae']:8.0f} "
              f"R2 {rows[-1]['r2']:7.3f}")

        for fs in args.features:
            for name in args.models:
                for drop_year in ([False, True] if args.drop_year_probe else [False]):
                    fb, est = _fit_model(hist, fs, name, drop_year)
                    # Duan 平滑修正：对数空间拟合后直接 exp 会系统性低估绝对位次
                    resid = np.log(hist[LABEL].values.astype(float)) - est.predict(
                        _prep(fb, hist, fs, drop_year)
                    )
                    k = float(np.mean(np.exp(resid)))
                    pred = np.exp(est.predict(_prep(fb, fut, fs, drop_year))) * k
                    tag = f"{name}+{fs}" + ("·无年份" if drop_year else "")
                    r = _row(proto, name, fs + ("-noyear" if drop_year else ""), actual, pred)
                    r["retrans_k"] = k
                    rows.append(r)
                    print(f"    {tag:22s} MAE {r['mae']:8.0f} R2 {r['r2']:7.3f} "
                          f"R2(log) {r['r2_log']:7.3f} bias {r['bias']:+8.0f} k={k:.3f}")

                    # 混合：有上一年 → 沿用；没有 → 用模型。这才是真实部署的形态。
                    prev = _has_prev(hist, fut)
                    if prev.sum() < len(fut):
                        ph = np.where(prev, p_persist, pred)
                        rh = _row(proto, f"B1_hybrid({name})", fs + ("-noyear" if drop_year else ""),
                                  actual, ph)
                        rh["cover_rate"] = float(prev.mean())
                        rh["retrans_k"] = k
                        rows.append(rh)
                        print(f"    {'↳ B1_hybrid':22s} MAE {rh['mae']:8.0f} R2 {rh['r2']:7.3f} "
                              f"bias {rh['bias']:+8.0f}（有上一年占比 {prev.mean():.0%}）")

                    for y in cfg["test_years"]:
                        sel = fut["year"].values == y
                        if sel.sum() < 10:
                            continue
                        ry = _row(proto, name, fs + ("-noyear" if drop_year else ""),
                                  actual[sel], pred[sel])
                        ry["test_year"] = int(y)
                        by_year_rows.append(ry)
        print()

    res = pd.DataFrame(rows)
    cols = [c for c in ["protocol", "model", "feature_set", "n", "mae", "rmse", "medae", "mape",
                        "r2", "r2_log", "bias", "retrans_k", "cover_rate"] if c in res.columns]
    res = res[cols].sort_values(["protocol", "mae"])
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    res.to_csv(OUT_DIR / "time_extrap_metrics.csv", index=False, encoding="utf-8-sig")

    by_year = pd.DataFrame(by_year_rows)
    if len(by_year):
        by_year = by_year[["protocol", "test_year", "model", "feature_set", "n",
                           "mae", "r2", "r2_log", "bias"]]
        by_year.to_csv(OUT_DIR / "time_extrap_by_year.csv", index=False, encoding="utf-8-sig")

    print("=" * 92)
    print("汇总（单位：位次；B0_persist 是「什么都不做」的下限，模型必须打赢它）")
    print("=" * 92)
    hdr = f"{'协议':9s} {'模型':11s} {'特征':6s} {'n':>5s} {'MAE':>9s} {'R2':>7s} {'R2(log)':>8s} {'偏差':>9s}"
    print(hdr)
    print("-" * 92)
    for _, r in res.iterrows():
        print(f"{r['protocol']:9s} {r['model']:11s} {r['feature_set']:6s} {r['n']:5d} "
              f"{r['mae']:9.0f} {r['r2']:7.3f} {r['r2_log']:8.3f} {r['bias']:+9.0f}")
    print("-" * 92)

    # 结论用的关键对比：模型相对 B0_persist 的增益
    print()
    print("相对持久性基线（B0_persist）的 MAE 改善：")
    for proto in res["protocol"].unique():
        base = res[(res.protocol == proto) & (res.model == "B0_persist")]["mae"].iloc[0]
        sub = res[(res.protocol == proto) & (res.model != "B0_persist")].sort_values("mae")
        best = sub.iloc[0]
        d = (base - best["mae"]) / base * 100
        print(f"  {proto:9s} 基线 {base:8.0f} → 最优 {best['model']}+{best['feature_set']} "
              f"{best['mae']:8.0f}（{d:+.1f}%）")

    print()
    print(f"已写出 {OUT_DIR.relative_to(REPO_ROOT)}\\time_extrap_metrics.csv")
    if len(by_year):
        print(f"已写出 {OUT_DIR.relative_to(REPO_ROOT)}\\time_extrap_by_year.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

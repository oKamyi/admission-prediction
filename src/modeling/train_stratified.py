"""C 模块 · 分层次建模（985 / 211 / 本科 各训一个模型）与合并建模对照

动机：合并建模时一个模型要同时适配中位 5,604 的 985 校和中位 57,673 的本科校，
梯度提升被迫在尺度两端妥协。上一轮诊断显示 985 段对数误差 0.925、系统性偏后 4,156 位，
本科段只有 0.344。分层训练让每层拥有自己的尺度和斜率。

评估协议
  - 验证集 / 测试集继续冻结，不参与拟合与选型，本脚本不输出其指标
  - 统一用「留一校交叉验证」（LeaveOneGroupOut，34 折），分层与合并走同一协议，便于公平比较

复跑
    python -m src.modeling.train_stratified
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.modeling.train import (
    LABEL,
    OUT_DIR,
    SPLIT_DIR,
    FeatureBuilder,
    _freeze,
    _load_splits,
    metrics,
    metrics_log,
)

CATEGORIES = ["985", "211", "本科"]
# 本科层没有任何预算数据（12 校 0 条），故该层不用预算特征
FEATURES_BY_CATEGORY = {"985": "budg", "211": "budg", "本科": "base"}


def _models():
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.linear_model import Ridge

    return {
        "M1_ridge": lambda: Ridge(alpha=3.0),
        "M2_hgb": lambda: HistGradientBoostingRegressor(
            random_state=20261210,
            max_depth=3,
            learning_rate=0.05,
            max_iter=150,
            min_samples_leaf=10,
            l2_regularization=10.0,
        ),
    }


def _loso_predict(df: pd.DataFrame, feature_set: str, make_model) -> np.ndarray:
    """留一校交叉验证，返回每行的折外预测（位次原单位）。"""
    from sklearn.model_selection import LeaveOneGroupOut

    preds = np.full(len(df), np.nan)
    for tr_idx, te_idx in LeaveOneGroupOut().split(df, groups=df["school_id"].values):
        tr, te = df.iloc[tr_idx], df.iloc[te_idx]
        fb = FeatureBuilder(tr)
        model = make_model()
        model.fit(fb.transform(tr, feature_set), np.log(tr[LABEL].values.astype(float)))
        preds[te_idx] = np.exp(model.predict(fb.transform(te, feature_set)))
    return preds


def _score(actual: np.ndarray, pred: np.ndarray) -> dict:
    m = metrics(actual, pred)
    m.update(metrics_log(actual, pred))
    return m


def main() -> int:
    train, val, test = _load_splits()
    freeze = _freeze(SPLIT_DIR / "split_manifest.json", val, test)
    actual = train[LABEL].values.astype(float)

    print("=" * 84)
    print("分层次建模 · 留一校交叉验证（val / test 冻结）")
    print(f"  val 指纹 {freeze['val']}   test 指纹 {freeze['test']}")
    print("=" * 84)

    models = _models()
    rows = []
    per_stratum_pred: dict[tuple[str, str], np.ndarray] = {}
    pooled_pred: dict[str, np.ndarray] = {}

    # 合并建模（同一 LOSO 协议）
    for name, make_model in models.items():
        pred = _loso_predict(train, "size", make_model)
        pooled_pred[name] = pred
        m = _score(actual, pred)
        m.update(model=name, scope="合并（全部 34 校）", feature_set="size", schools=34, n=len(train))
        rows.append(m)

    # 分层次建模
    for cat in CATEGORIES:
        mask = (train["category"] == cat).values
        sub = train[mask]
        feat = FEATURES_BY_CATEGORY[cat]
        for name, make_model in models.items():
            pred = _loso_predict(sub, feat, make_model)
            per_stratum_pred[(cat, name)] = pred
            m = _score(sub[LABEL].values.astype(float), pred)
            m.update(
                model=name, scope=f"分层 · {cat}", feature_set=feat,
                schools=sub["school_id"].nunique(), n=len(sub),
            )
            rows.append(m)

    result = pd.DataFrame(rows)[
        ["scope", "model", "feature_set", "schools", "n", "mae", "rmse", "medae", "mape", "r2", "r2_log", "mae_log", "bias"]
    ]

    # 拼装：全分层 与 只把 985 分层（其余沿用合并模型）
    def assemble(strata: list[str], pooled_model: str) -> np.ndarray:
        out = pooled_pred[pooled_model].copy()
        for cat in strata:
            block = result[result["scope"] == f"分层 · {cat}"].sort_values("mae")
            best = block.iloc[0]["model"]
            mask = (train["category"] == cat).values
            out[np.where(mask)[0]] = per_stratum_pred[(cat, best)]
        return out

    combos = {
        "分层次（各层取优）": assemble(CATEGORIES, "M2_hgb"),
        "混合（985 分层，其余合并）": assemble(["985"], "M2_hgb"),
        "混合（985+211 分层，本科合并）": assemble(["985", "211"], "M2_hgb"),
    }
    combo_rows = []
    for name, pred in combos.items():
        m = _score(actual, pred)
        m.update(scope="拼装", model=name, feature_set="—", schools=34, n=len(train))
        combo_rows.append(m)
    combo_df = pd.DataFrame(combo_rows)[
        ["scope", "model", "feature_set", "schools", "n", "mae", "rmse", "medae", "mape", "r2", "r2_log", "mae_log", "bias"]
    ]

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    result.to_csv(OUT_DIR / "stratified_cv_metrics.csv", index=False, encoding="utf-8-sig")
    combo_df.to_csv(OUT_DIR / "stratified_combo_metrics.csv", index=False, encoding="utf-8-sig")

    print()
    print("留一校交叉验证结果（单位：位次）")
    print("-" * 84)
    print(f"{'范围':22s} {'模型':10s} {'校数':>4s} {'MAE':>8s} {'MedAE':>8s} {'R2':>7s} {'R2(log)':>8s} {'偏差':>8s}")
    print("-" * 84)
    for _, r in result.iterrows():
        print(
            f"{r['scope']:22s} {r['model']:10s} {r['schools']:4d} {r['mae']:8.0f} "
            f"{r['medae']:8.0f} {r['r2']:7.3f} {r['r2_log']:8.3f} {r['bias']:8.0f}"
        )
    print("-" * 84)
    for _, r in combo_df.iterrows():
        print(f"{r['model']:22s} {'—':10s} {r['schools']:4d} {r['mae']:8.0f} "
              f"{r['medae']:8.0f} {r['r2']:7.3f} {r['r2_log']:8.3f} {r['bias']:8.0f}")

    print()
    print("分层次 vs 合并（同一协议，按层次看）")
    print("-" * 84)
    for cat in CATEGORIES:
        mask = (train["category"] == cat).values
        a = actual[mask]
        pooled = metrics(a, pooled_pred["M2_hgb"][mask])
        strat = metrics(a, combos["分层次（各层取优）"][mask])
        print(f"  {cat:4s} 合并 MAE {pooled['mae']:8.0f}（偏差 {pooled['bias']:+7.0f}）"
              f"  →  分层 MAE {strat['mae']:8.0f}（偏差 {strat['bias']:+7.0f}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

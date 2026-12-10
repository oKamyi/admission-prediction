"""C 模块 · 模型拟合与训练集评估（验证集 / 测试集冻结）

本脚本只做一件事：在 train 上训练并按校分组交叉验证，量化各模型在训练侧的效果。
val / test 默认只读取指纹做冻结校验，不参与拟合、不参与选型、不出任何指标。
要查看外部评估请显式加 --eval-holdout，并清楚这是"看过一次就不能再当独立证据"。

特征集（统一目标：log(min_rank)，预测后指数还原到位次原单位）
    base : 省 one-hot + 层次 one-hot + 年份
    size : base + log(student_count)
    budg : base + log(school_budget) + 预算缺失指示位
    full : base + log(student_count) + log(school_budget) + 缺失指示位

模型
    M0_lookup   层次×省 中位数查表（无模型基线，必须被超越）
    M1_ols      线性回归（最小二乘）
    M1_ridge    岭回归（alpha 由训练侧分组 CV 选）
    M2_rf       随机森林（浅树、大叶节点，防小样本过拟合）
    M2_hgb      直方图梯度提升（sklearn 内置，强正则）

复跑
    python -m src.modeling.train
    python -m src.modeling.train --eval-holdout
"""

from __future__ import annotations

import argparse
import hashlib
import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore", category=UserWarning)

REPO_ROOT = Path(__file__).resolve().parents[2]
SPLIT_DIR = REPO_ROOT / "src" / "modeling" / "results" / "splits"
OUT_DIR = REPO_ROOT / "src" / "modeling" / "results" / "modeling"
PANEL_PATH = REPO_ROOT / "data" / "processed" / "panel_from_mongo.csv"

LABEL = "min_rank"
ONEHOT_COLS = None  # 运行时按列名前缀取
CATEGORY_ORDER = ["985", "211", "本科"]
BUDGET_FEATURE = "school_budget"


# ---------------------------------------------------------------- 数据与冻结


def _fingerprint(df: pd.DataFrame) -> str:
    blob = df.sort_values(["school_id", "province", "year"]).to_csv(index=False).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:12]


def _load_splits() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    train = pd.read_csv(SPLIT_DIR / "train.csv")
    val = pd.read_csv(SPLIT_DIR / "val.csv")
    test = pd.read_csv(SPLIT_DIR / "test.csv")

    panel = pd.read_csv(
        PANEL_PATH,
        usecols=["school_id", "province", "year", BUDGET_FEATURE],
        encoding="utf-8-sig",
    )
    keys = ["school_id", "province", "year"]
    out = []
    for df in (train, val, test):
        if BUDGET_FEATURE in df.columns:
            df = df.drop(columns=[BUDGET_FEATURE])
        merged = df.merge(panel, on=keys, how="left")
        if len(merged) != len(df):
            raise ValueError("面板合并后行数变化，主键不唯一")
        out.append(merged)
    return out[0], out[1], out[2]


def _freeze(manifest_path: Path, val: pd.DataFrame, test: pd.DataFrame) -> dict:
    """冻结校验：val / test 的指纹必须与划分产物一致，否则拒绝训练。

    指纹只按划分产物本身的列算，不受后续并表加列的影响。
    """
    raw_val = pd.read_csv(SPLIT_DIR / "val.csv")
    raw_test = pd.read_csv(SPLIT_DIR / "test.csv")
    fp = {"val": _fingerprint(raw_val), "test": _fingerprint(raw_test)}
    record = {"val": fp["val"], "test": fp["test"], "rows": {"val": len(raw_val), "test": len(raw_test)}}
    record["rows_with_budget"] = {
        "val": int(val[BUDGET_FEATURE].notna().sum()),
        "test": int(test[BUDGET_FEATURE].notna().sum()),
    }

    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        expect = manifest.get("split_fingerprints", {})
        for name in ("val", "test"):
            if name in expect and expect[name] != fp[name]:
                raise RuntimeError(
                    f"{name} 指纹与 split_manifest.json 不一致（{expect[name]} vs {fp[name]}），"
                    "说明划分产物被改动过。请先重跑 python -m src.modeling.split_data。"
                )
        record["verified_against"] = str(manifest_path.name)

    # 冻结还要保证不重叠：训练校、验证校、测试校三者互斥
    train_schools = set(pd.read_csv(SPLIT_DIR / "train.csv")["school_id"])
    if train_schools & set(val["school_id"]) or train_schools & set(test["school_id"]):
        raise RuntimeError("训练校与留出校存在交集")
    if set(val["school_id"]) & set(test["school_id"]):
        raise RuntimeError("验证校与测试校存在交集")
    record["school_overlap"] = "none"
    return record


# ---------------------------------------------------------------- 特征构造


class FeatureBuilder:
    """所有统计量只在传入的训练数据上拟合，val/test 只做 transform。"""

    def __init__(self, df: pd.DataFrame):
        self.prov_cols = sorted(c for c in df.columns if c.startswith("province_onehot_"))
        self.cat_cols = sorted(c for c in df.columns if c.startswith("category_onehot_"))
        self.year_base = int(df["year"].min())
        # 预算缺失填补：层次内中位数，全部用训练数据算
        med = (
            df.assign(_b=pd.to_numeric(df[BUDGET_FEATURE], errors="coerce"))
            .groupby("category")["_b"]
            .median()
        )
        self.budget_median_by_category = {str(k): float(v) for k, v in med.items()}
        self.budget_median_global = float(df[BUDGET_FEATURE].astype(float).median())

    def _budget(self, df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        raw = pd.to_numeric(df[BUDGET_FEATURE], errors="coerce")
        fill = df["category"].map(
            lambda c: self.budget_median_by_category.get(str(c), self.budget_median_global)
        )
        # 某些层次可能完全没有预算数据（本科就是），退回全局中位数
        fill = pd.to_numeric(fill, errors="coerce").fillna(self.budget_median_global)
        filled = raw.fillna(fill).astype(float).clip(lower=1e-6)
        missing = raw.isna().astype(float)
        return np.log(filled.values).reshape(-1, 1), missing.values.reshape(-1, 1)

    def transform(self, df: pd.DataFrame, feature_set: str) -> np.ndarray:
        parts = [
            df[self.prov_cols].values.astype(float),
            df[self.cat_cols].values.astype(float),
            (df[["year"]].values.astype(float) - self.year_base),
        ]
        size = np.log(df[["student_count"]].values.astype(float).clip(min=1))
        budget, missing = self._budget(df)
        if feature_set == "size":
            parts.append(size)
        elif feature_set == "budg":
            parts.extend([budget, missing])
        elif feature_set == "full":
            parts.extend([size, budget, missing])
        elif feature_set != "base":
            raise ValueError(f"未知特征集 {feature_set}")
        return np.hstack(parts)

    def feature_names(self, feature_set: str) -> list[str]:
        names = [*self.prov_cols, *self.cat_cols, "year_offset"]
        if feature_set in ("size", "full"):
            names.append("log_student_count")
        if feature_set in ("budg", "full"):
            names.extend(["log_school_budget", "budget_missing"])
        return names


# ---------------------------------------------------------------- 指标


def metrics(actual: np.ndarray, predicted: np.ndarray) -> dict:
    err = predicted - actual
    sse = float((err**2).sum())
    sst = float(((actual - actual.mean()) ** 2).sum())
    return {
        "n": int(len(actual)),
        "mae": float(np.abs(err).mean()),
        "rmse": float(np.sqrt((err**2).mean())),
        "medae": float(np.median(np.abs(err))),
        "r2": float(1 - sse / sst) if sst else None,
        "mape": float((np.abs(err) / actual).mean() * 100),
        "bias": float(err.mean()),
    }


def metrics_log(actual_rank: np.ndarray, pred_rank: np.ndarray) -> dict:
    """对数空间的指标，用于判断模型是在学结构还是在学噪声。"""
    a, p = np.log(actual_rank), np.log(pred_rank)
    err = p - a
    sst = float(((a - a.mean()) ** 2).sum())
    return {
        "mae_log": float(np.abs(err).mean()),
        "r2_log": float(1 - float((err**2).sum()) / sst) if sst else None,
    }


# ---------------------------------------------------------------- 模型


def make_models():
    from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
    from sklearn.linear_model import LinearRegression, Ridge

    return {
        "M1_ols": (LinearRegression(), {}),
        "M1_ridge": (Ridge(), {"alpha": [0.1, 0.3, 1.0, 3.0, 10.0, 30.0, 100.0]}),
        "M2_rf": (
            RandomForestRegressor(random_state=20261210, n_jobs=1),
            {
                "n_estimators": [200],
                "max_depth": [4, None],
                "min_samples_leaf": [10, 20],
            },
        ),
        "M2_hgb": (
            HistGradientBoostingRegressor(random_state=20261210),
            {
                "max_depth": [2, 3],
                "learning_rate": [0.05],
                "max_iter": [150],
                "min_samples_leaf": [20],
                "l2_regularization": [1.0, 10.0],
            },
        ),
    }


def fit_lookup(train_df: pd.DataFrame):
    """M0：层次×省 中位数查表。用于证明"模型确实学到了东西"。"""
    table = train_df.groupby(["category", "province"])[LABEL].median().to_dict()
    glob = float(train_df[LABEL].median())
    return table, glob


def predict_lookup(table, glob, df: pd.DataFrame) -> np.ndarray:
    return np.array(
        [table.get((c, p), glob) for c, p in zip(df["category"], df["province"])], dtype=float
    )


def _group_cv_eval(
    train: pd.DataFrame,
    feature_set: str,
    spec: tuple,
    folds: int,
) -> dict:
    """按 cv_fold 分组交叉验证：每折在折内训练数据上重拟合特征变换与模型。"""
    from sklearn.base import clone
    from sklearn.model_selection import GridSearchCV, GroupKFold

    est_proto, param_grid = spec
    groups = train["cv_fold"].values
    n_groups = int(pd.Series(groups).nunique())
    n_splits = min(folds, n_groups)
    gkf = GroupKFold(n_splits=n_splits)

    preds = np.full(len(train), np.nan)
    for tr_idx, te_idx in gkf.split(train, groups=groups):
        tr, te = train.iloc[tr_idx], train.iloc[te_idx]
        fb = FeatureBuilder(tr)
        Xtr, Xte = fb.transform(tr, feature_set), fb.transform(te, feature_set)
        ytr = np.log(tr[LABEL].values.astype(float))

        est = clone(est_proto)
        if param_grid:
            inner = min(3, int(tr["cv_fold"].nunique()))
            search = GridSearchCV(
                est,
                param_grid,
                cv=GroupKFold(n_splits=inner),
                scoring="neg_mean_absolute_error",
                n_jobs=1,
            )
            search.fit(Xtr, ytr, groups=tr["cv_fold"].values)
            est = search.best_estimator_
        else:
            est.fit(Xtr, ytr)
        preds[te_idx] = np.exp(est.predict(Xte))

    actual = train[LABEL].values.astype(float)
    res = metrics(actual, preds)
    res.update(metrics_log(actual, preds))
    res["folds"] = n_splits
    return res


def _lookup_cv_eval(train: pd.DataFrame) -> dict:
    preds = np.full(len(train), np.nan)
    for fold in sorted(train["cv_fold"].dropna().unique()):
        tr = train[train["cv_fold"] != fold]
        te = train[train["cv_fold"] == fold]
        table, glob = fit_lookup(tr)
        preds[te.index] = predict_lookup(table, glob, te)
    actual = train[LABEL].values.astype(float)
    res = metrics(actual, preds)
    res.update(metrics_log(actual, preds))
    res["folds"] = int(train["cv_fold"].nunique())
    return res


def _insample_eval(train, fb, feature_set, spec) -> dict:
    from sklearn.base import clone
    from sklearn.model_selection import GridSearchCV, GroupKFold

    est_proto, param_grid = spec
    est = clone(est_proto)
    X = fb.transform(train, feature_set)
    y = np.log(train[LABEL].values.astype(float))
    groups = train["cv_fold"].values
    if param_grid:
        inner = min(3, int(train["cv_fold"].nunique()))
        search = GridSearchCV(
            est,
            param_grid,
            cv=GroupKFold(n_splits=inner),
            scoring="neg_mean_absolute_error",
            n_jobs=1,
        )
        search.fit(X, y, groups=groups)
        est = search.best_estimator_
    else:
        est.fit(X, y)
    pred = np.exp(est.predict(X))
    actual = train[LABEL].values.astype(float)
    res = metrics(actual, pred)
    res.update(metrics_log(actual, pred))
    return res, est


# ---------------------------------------------------------------- 主流程


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="训练集拟合与分组交叉验证")
    parser.add_argument("--folds", type=int, default=5)
    parser.add_argument("--eval-holdout", action="store_true", help="额外输出 val/test 指标（会破坏独立性）")
    parser.add_argument("--features", nargs="*", default=["base", "size", "budg", "full"])
    args = parser.parse_args(argv)

    train, val, test = _load_splits()
    freeze = _freeze(SPLIT_DIR / "split_manifest.json", val, test)

    print("=" * 84)
    print("验证集 / 测试集已冻结")
    print(f"  val  {len(val):4d} 行 / {val['school_id'].nunique():2d} 校  指纹 {freeze['val']}")
    print(f"  test {len(test):4d} 行 / {test['school_id'].nunique():2d} 校  指纹 {freeze['test']}")
    print("  两集合不参与拟合、不参与调参、不参与选型；本脚本默认不输出其指标。")
    print("=" * 84)

    # cv_fold 在 school_split.csv 里（学校级），这里按校并进训练行
    school_split = pd.read_csv(SPLIT_DIR / "school_split.csv", usecols=["school_id", "cv_fold"])
    train = train.merge(school_split, on="school_id", how="left")
    train = train.dropna(subset=["cv_fold"]).copy()
    print(f"训练集：{len(train)} 行 / {train['school_id'].nunique()} 校 / 年份 {sorted(train['year'].unique())}")
    print(f"标签分布：中位 {train[LABEL].median():.0f}　p10 {train[LABEL].quantile(.1):.0f}　"
          f"p90 {train[LABEL].quantile(.9):.0f}　偏度 {train[LABEL].skew():.2f}"
          f"（取对数后 {np.log(train[LABEL]).skew():.2f}）")
    print()

    rows = []

    lk_cv = _lookup_cv_eval(train)
    lk_cv["model"], lk_cv["feature_set"], lk_cv["kind"] = "M0_lookup", "-", "cv"
    rows.append(lk_cv)
    lk_fit = metrics(
        train[LABEL].values.astype(float),
        predict_lookup(*fit_lookup(train), train),
    )
    lk_fit.update(metrics_log(
        train[LABEL].values.astype(float), predict_lookup(*fit_lookup(train), train)
    ))
    lk_fit.update(model="M0_lookup", feature_set="-", kind="insample", folds=0)
    rows.append(lk_fit)

    for feature_set in args.features:
        fb = FeatureBuilder(train)
        for name, spec in make_models().items():
            cv = _group_cv_eval(train, feature_set, spec, args.folds)
            cv.update(model=name, feature_set=feature_set, kind="cv", folds=args.folds)
            rows.append(cv)
            ins, _ = _insample_eval(train, fb, feature_set, spec)
            ins.update(model=name, feature_set=feature_set, kind="insample", folds=0)
            rows.append(ins)

    result = pd.DataFrame(rows)[
        ["model", "feature_set", "kind", "n", "folds", "mae", "rmse", "medae", "mape", "r2", "r2_log", "bias"]
    ]
    result = result.sort_values(["kind", "mae"])
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    result.to_csv(OUT_DIR / "train_cv_metrics.csv", index=False, encoding="utf-8-sig")
    freeze["train_rows"] = int(len(train))
    freeze["features_evaluated"] = args.features
    (OUT_DIR / "freeze_record.json").write_text(
        json.dumps(freeze, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("=" * 84)
    print("按校分组交叉验证（训练侧，单位：位次）")
    print("=" * 84)
    header = f"{'模型':10s} {'特征集':6s} {'MAE':>9s} {'RMSE':>9s} {'MedAE':>9s} {'MAPE':>7s} {'R2':>7s} {'R2(log)':>8s}"
    print(header)
    print("-" * 84)
    for _, r in result.iterrows():
        print(
            f"{r['model']:10s} {r['feature_set']:6s} {r['mae']:9.0f} {r['rmse']:9.0f} "
            f"{r['medae']:9.0f} {r['mape']:6.1f}% {r['r2']:7.3f} {r['r2_log']:8.3f}"
        )
    print("-" * 84)
    print(f"已写出 {OUT_DIR.relative_to(REPO_ROOT)}\\train_cv_metrics.csv")

    if args.eval_holdout:
        print()
        print("!" * 84)
        print("! 已显式打开 --eval-holdout：以下指标一经查看，val/test 不再算独立证据。")
        print("!" * 84)
        best = result.sort_values("mae").iloc[0]
        fb = FeatureBuilder(train)
        spec = make_models().get(best["model"])
        if best["model"] == "M0_lookup" or spec is None:
            table, glob = fit_lookup(train)
            for name, df in (("val", val), ("test", test)):
                p = predict_lookup(table, glob, df)
                m = metrics(df[LABEL].values.astype(float), p)
                print(f"  {name:5s} MAE {m['mae']:8.0f}  R2 {m['r2']:7.3f}")
        else:
            est, _ = _insample_eval(train, fb, best["feature_set"], spec)
            for name, df in (("val", val), ("test", test)):
                p = np.exp(est.predict(fb.transform(df, best["feature_set"])))
                m = metrics(df[LABEL].values.astype(float), p)
                print(f"  {name:5s} MAE {m['mae']:8.0f}  R2 {m['r2']:7.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

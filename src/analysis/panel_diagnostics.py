"""Reproduce B's descriptive checks and grouped CV on observed data only."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path("src/analysis/results/diagnostics")
EXTERNAL = {"S001", "S049", "S050"}
GROUP = ["school_id", "year"]


def save(frame, name):
    frame.to_csv(OUT / name, index=False, encoding="utf-8-sig", float_format="%.8g")


def changes(pool):
    keys = ["school_id", "province", "year"]
    fields = ["track", "min_rank", "source_url", "plan_count_break"]
    prev = pool[keys + fields].rename(columns={c: "previous_" + c for c in fields})
    prev["year"] += 1
    pairs = pool.merge(prev, on=keys, validate="1:1")
    same = pairs.loc[pairs.track == pairs.previous_track].copy()
    same["log_change"] = np.log(same.min_rank / same.previous_min_rank)
    groups = same.groupby(["province", "year", "track"]).log_change
    same["peers"] = groups.transform("size")
    q1 = groups.transform("quantile", q=0.25)
    q3 = groups.transform("quantile", q=0.75)
    same["lower"] = q1 - 1.5 * (q3 - q1)
    same["upper"] = q3 + 1.5 * (q3 - q1)
    valid = same.loc[(same.peers >= 10) & (q3 > q1)].copy()
    valid["flag"] = ~valid.log_change.between(valid.lower, valid.upper)
    valid["rank_change"] = valid.min_rank - valid.previous_min_rank
    valid["ratio"] = valid.min_rank / valid.previous_min_rank
    valid["priority_review"] = (valid.ratio >= 2) | (valid.ratio <= 0.5)
    cols = keys + ["school_name", "priority_review", "track", "peers", "previous_min_rank", "min_rank",
                   "rank_change", "ratio", "log_change", "lower", "upper",
                   "previous_plan_count_break", "plan_count_break", "previous_source_url", "source_url"]
    flagged = valid.loc[valid.flag, cols].sort_values("log_change", key=abs, ascending=False)
    save(flagged, "review_pairs.csv")
    save(valid.groupby(["province", "year", "track"]).flag.agg(
        checked="size", flagged="sum").reset_index(), "review_counts.csv")
    print("adjacent, same track, eligible, flagged", len(pairs), len(same), len(valid), len(flagged))


def dispersion(pool):
    rows, detail = [], []
    for scope, required in [("summer", ["rank_share"]), ("matched", ["rank_share", "over_line"]),
                            ("scores", ["over_line"])]:
        data = pool.dropna(subset=required)
        metrics = ["min_rank", *required]
        if (data[metrics] <= 0).any().any():
            raise ValueError("Nonpositive value cannot be log transformed")
        grouped = np.log(data[metrics]).groupby([data[k] for k in GROUP])
        stats = grouped.std(ddof=1)
        stats["n"] = grouped.size()
        stats["scope"] = scope
        detail.append(stats.loc[stats.n >= 2].reset_index())
        for minimum in [2, 3]:
            matched = stats.loc[stats.n >= minimum]
            eligible = data.loc[data.groupby(GROUP).year.transform("size") >= minimum]
            for metric in metrics:
                rows.append([scope, minimum, len(eligible), eligible.school_id.nunique(),
                             eligible.province.nunique(), len(matched), metric,
                             matched[metric].median(), matched[metric].pow(2).median(),
                             (matched[metric] < matched.min_rank).sum() if metric != "min_rank" else None])
    save(pd.concat(detail, ignore_index=True), "school_year_log_sd.csv")
    save(pd.DataFrame(rows, columns=["scope", "min_provinces", "rows", "schools", "provinces",
         "groups", "metric", "median_log_sd", "median_log_variance", "lower_than_rank"]),
         "dispersion.csv")


def design_matrix(df, fit):
    x = df[["year", "teacher_count", "student_count"]].astype(float)
    x = (x - x[fit].mean()) / x[fit].std().replace(0, 1)
    blocks = [np.ones((len(df), 1)), x.to_numpy()]
    for field in ["province", "category"]:
        for level in sorted(df.loc[fit, field].unique()):
            blocks.append(df[[field]].eq(level).to_numpy(dtype=float))
    design = np.column_stack(blocks)
    return design


def compare_missing(df):
    """Same log rank target, folds and rows. No observed values are overwritten."""
    y = np.log(df.min_rank.to_numpy(float))
    rows = []
    for field in ["plan_count", "school_budget"]:
        observed = df[field]
        for method in ["observed_only", "mean", "median"]:
            pred = np.full(len(df), np.nan)
            filled = 0
            for fold in range(5):
                test = df.cv_fold.eq(fold).to_numpy()
                fit = ~test
                values = observed.copy()
                if method != "observed_only":
                    if field == "plan_count":
                        # Entire school belongs to one fold. Only other observed
                        # provincial plans of that school-year are consulted.
                        estimates = df.groupby(GROUP)[field].transform(method)
                    else:
                        schools = df.loc[fit].drop_duplicates("school_id")
                        stats = schools.groupby("category")[field].agg(method)
                        estimates = df.category.map(stats)
                    values = values.fillna(estimates)
                filled += int((test & observed.isna() & values.notna()).sum())
                # Zero contribution for unknown values, not a raw count of zero.
                z = (values - values[fit].mean()) / values[fit].std()
                # A missingness dummy aliases province in one training fold.
                x = np.column_stack([design_matrix(df, fit), z.fillna(0)])
                pred[test] = x[test] @ np.linalg.lstsq(x[fit], y[fit], rcond=None)[0]
            if not np.isfinite(pred).all():
                raise ValueError("Incomplete missing-value comparison")
            score = 1 - ((pred-y)**2).sum() / ((y-y.mean())**2).sum()
            rows.append([field, method, len(df), observed.count(), filled,
                         observed.isna().sum()-filled, score])
    save(pd.DataFrame(rows, columns=["field", "method", "rows", "observed", "filled",
                                    "unresolved", "log_rank_oof_r2"]), "missing_cv.csv")


def compare_labels(pool, split):
    # Only C's 34 training schools. One fold per school, no holdout scores.
    folds = split.loc[split.split == "train", ["school_id", "cv_fold"]]
    train = pool.merge(folds, on="school_id", validate="m:1")
    if len(train) != 1133 or len(folds) != 34 or set(train.cv_fold) != set(range(5)):
        raise ValueError("Unexpected C training split")
    results = []
    for scope, labels in [("summer", ["min_rank", "rank_share"]),
                          ("matched", ["min_rank", "rank_share", "over_line"])]:
        df = train.dropna(subset=labels).reset_index(drop=True)
        if scope == "matched":
            compare_missing(df)
        y = np.log(df[labels].to_numpy(float))
        pred = np.full_like(y, np.nan)
        for fold in range(5):
            test = df.cv_fold.eq(fold).to_numpy()
            fit = ~test
            design = design_matrix(df, fit)
            coef = np.linalg.lstsq(design[fit], y[fit], rcond=None)[0]
            pred[test] = design[test] @ coef
        if not np.isfinite(pred).all():
            raise ValueError("Incomplete out-of-fold predictions")
        r2 = 1 - ((y-pred)**2).sum(axis=0) / ((y-y.mean(axis=0))**2).sum(axis=0)
        for label, score in zip(labels, r2):
            results.append([scope, len(df), df.school_id.nunique(), label, score])
    save(pd.DataFrame(results, columns=["scope", "rows", "schools", "log_target", "oof_r2"]),
         "label_cv.csv")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", type=Path, required=True)
    args = parser.parse_args()
    panel = pd.read_csv("data/processed/panel_clean.csv")
    pool = panel.loc[~panel.school_id.isin(EXTERNAL)].copy()
    pool["over_line"] = pool.min_score - pool.batch_line
    pool["rank_share"] = pool.min_rank / pool.candidates_summer
    OUT.mkdir(parents=True, exist_ok=True)
    changes(pool)
    dispersion(pool)
    compare_labels(pool, pd.read_csv(args.split))

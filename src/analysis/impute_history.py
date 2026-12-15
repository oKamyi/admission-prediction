"""Historical estimates only. Never use rank-derived scores in prediction."""
from bisect import bisect_left
from pathlib import Path
from statistics import mean, median

import pandas as pd

KEY = ["school_id", "province", "year"]
FIELDS = ["min_score", "school_budget", "candidates_total", "candidates_summer"]
HOLDOUT = {"S001", "S049", "S050"}


def interpolate(points, x, decreasing=False):
    xs = sorted(points)
    i = bisect_left(xs, x)
    if not i or i == len(xs) or x in points:
        return None
    lo, hi = xs[i-1], xs[i]
    a, b = points[lo], points[hi]
    if decreasing and a < b:
        return None
    return round(a + (b-a) * (x-lo) / (hi-lo)), f"{lo}:{a:g}|{hi}:{b:g}"


def run(panel, out):
    if panel.duplicated(KEY).any():
        raise ValueError("Duplicate panel keys")
    train = panel.loc[~panel.school_id.isin(HOLDOUT)]
    estimates = panel[KEY + ["school_name", "track", "min_rank", "batch_line"] + FIELDS].copy()
    errors = []
    for field in FIELDS:
        estimates[field + "_analysis"] = panel[field].astype(float)
        estimates[field + "_method"] = panel[field].notna().map({True: "observed", False: "missing"})
        estimates[field + "_basis"] = ""

    def fill(indices, field, value, method, basis):
        estimates.loc[indices, field + "_analysis"] = value
        estimates.loc[indices, field + "_method"] = method
        estimates.loc[indices, field + "_basis"] = basis

    for field in ["min_score", "candidates_total", "candidates_summer"]:
        score = field == "min_score"
        groups = ["province", "year", "track"] if score else "province"
        axis = "min_rank" if score else "year"
        for _, block in train.groupby(groups):
            if not block[field].isna().any():
                continue
            known = block.dropna(subset=[field]).groupby(axis)[field]
            if known.nunique().gt(1).any():
                raise ValueError(f"Conflicting {field} at identical {axis}")
            points = known.first().to_dict()
            # Hold out an entire rank or province-year, including repeated records.
            for x, actual in points.items():
                others = {k: v for k, v in points.items() if k != x}
                result = interpolate(others, x, score)
                if result:
                    errors.append((field, "linear", abs(result[0] - actual)))
            for x, rows in block[block[field].isna()].groupby(axis):
                result = interpolate(points, x, score)
                if result:
                    fill(rows.index, field, result[0], "linear", result[1])

    # Each institution gets one vote, regardless of province/year coverage.
    if train.groupby("school_id").school_budget.nunique().gt(1).any():
        raise ValueError("School budget varies within school")
    schools = train.dropna(subset=["school_budget"]).drop_duplicates("school_id")
    for category, group in schools.groupby("category"):
        values = group.school_budget.tolist()
        if len(values) < 3:
            continue
        for i, actual in enumerate(values):
            rest = values[:i] + values[i+1:]
            for name, fn in [("median", median), ("mean", mean)]:
                errors.append(("school_budget", name, abs(round(fn(rest), 2) - actual)))
        idx = train.index[train.category.eq(category) & train.school_budget.isna()]
        fill(idx, "school_budget", round(mean(values), 2), "mean", f"{category}|n={len(values)}")

    estimates["over_line_analysis"] = estimates.min_score_analysis - estimates.batch_line
    estimates["over_line_estimated"] = estimates.min_score_method.eq("linear") & estimates.batch_line.notna()
    report = pd.DataFrame(errors, columns=["field", "method", "absolute_error"])
    summary = report.groupby(["field", "method"]).absolute_error.agg(["size", "mean", "max"])
    summary.columns = ["masked_units", "mae", "max_abs_error"]
    out.mkdir(parents=True, exist_ok=True)
    summary.to_csv(out / "mask_check.csv", float_format="%.4f")
    estimates.to_csv(out / "historical_estimates.csv", index=False, encoding="utf-8-sig")
    print(summary)
    for field in FIELDS:
        print(field, estimates[field + "_method"].value_counts().to_dict())


if __name__ == "__main__":
    run(pd.read_csv("data/processed/panel_clean.csv"), Path("src/analysis/results/imputation"))

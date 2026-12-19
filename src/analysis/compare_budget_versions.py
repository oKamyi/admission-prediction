"""Compare the same fixed cold-start models on both training-side budget snapshots."""

import argparse
import csv
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path
from statistics import median

import numpy as np

KEY = ("school_id", "province", "year")


def metrics(rows):
    if not rows:
        return {"n": 0, "mae": None, "mre": None, "r2_log": None, "bias": None}
    errors = [pred - actual for pred, actual in rows]
    logs = [math.log(actual) for _, actual in rows]
    average = statistics.fmean(logs)
    sst = sum((value - average) ** 2 for value in logs)
    sse = sum((math.log(pred) - value) ** 2 for (pred, _), value in zip(rows, logs))
    return {"n": len(rows), "mae": statistics.fmean(map(abs, errors)),
            "mre": statistics.median(abs(error) / actual for error, (_, actual) in zip(errors, rows)),
            "r2_log": 1 - sse / sst if sst else None, "bias": statistics.fmean(errors)}

def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def key(row):
    return tuple(row[col] for col in KEY)


def training(train_path, panel_path):
    train = read(train_path)
    assert len({key(row) for row in train}) == len(train)
    assert all(row.get("split") == "train" and float(row["min_rank"]) > 0 for row in train)
    schools = {row["school_id"] for row in train}
    # Select only rows belonging to the training schools before using covariates.
    panel = {key(row): row for row in read(panel_path)
             if row["school_id"] in schools}
    assert len(panel) == len(train) and set(panel) == {key(row) for row in train}
    output = []
    for row in train:
        source = panel[key(row)]
        assert float(source["min_rank"]) == float(row["min_rank"])
        output.append({**row, "school_budget": float(source["school_budget"]) if source["school_budget"] else None})
    return output


def shrink(fit, hold):
    cell, category = defaultdict(list), defaultdict(list)
    for row in fit:
        log_rank = np.log(float(row["min_rank"]))
        cell[(row["category"], row["province"])].append(log_rank)
        category[row["category"]].append(log_rank)
    global_mean = np.mean([np.log(float(r["min_rank"])) for r in fit])
    predictions = []
    for row in hold:
        values = cell[(row["category"], row["province"])]
        prior = np.mean(category[row["category"]]) if category[row["category"]] else global_mean
        predictions.append(float(np.exp((sum(values) + 3 * prior) / (len(values) + 3))))
    return predictions


def ridge(fit, hold, numeric, interaction=False):
    categorical = [("category",), ("province",)]
    if interaction:
        categorical.append(("category", "province"))
    levels = [sorted({tuple(row[c] for c in group) for row in fit}) for group in categorical]
    stats = []
    for col in numeric:
        observed = [float(row[col]) for row in fit if row[col] not in (None, "")]
        fallback = median(observed)
        by_category = {c: median(values) for c in {r["category"] for r in fit}
                       if (values := [float(r[col]) for r in fit
                                      if r["category"] == c and r[col] not in (None, "")])}
        def log_value(row, column=col, group=by_category, default=fallback):
            return np.log(float(row[column]) if row[column] not in (None, "")
                          else group.get(row["category"], default))
        values = np.array([log_value(row) for row in fit])
        stats.append((log_value, values.mean(), values.std() or 1))

    def matrix(rows):
        return np.array([
            [1.0] + [float(tuple(row[c] for c in group) == level)
                     for group, choices in zip(categorical, levels) for level in choices]
            + [(getter(row) - center) / scale for getter, center, scale in stats]
            for row in rows
        ])

    x = matrix(fit)
    y = np.array([np.log(float(row["min_rank"])) for row in fit])
    penalty = np.eye(x.shape[1]) * 10
    penalty[0, 0] = 0
    coefficients = np.linalg.solve(x.T @ x + penalty, x.T @ y)
    return np.exp(matrix(hold) @ coefficients).tolist()


def evaluate(rows, split_field, model):
    predictions = []
    fold_mae = []
    for fold in sorted({row[split_field] for row in rows}):
        fit = [row for row in rows if row[split_field] != fold]
        hold = [row for row in rows if row[split_field] == fold]
        assert not {r["school_id"] for r in fit} & {r["school_id"] for r in hold}
        pred = model(fit, hold)
        pairs = [(p, float(r["min_rank"])) for p, r in zip(pred, hold)]
        fold_mae.append(metrics(pairs)["mae"])
        predictions.extend((r["school_id"], r["category"], pair) for r, pair in zip(hold, pairs))
    return {
        "pooled": metrics([pair for _, _, pair in predictions]),
        "by_category": {category: metrics([pair for _, cat, pair in predictions if cat == category])
                        for category in sorted({r["category"] for r in rows})},
        "fold_mae_mean": float(np.mean(fold_mae)),
        "fold_mae_std": float(np.std(fold_mae)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", required=True, type=Path)
    parser.add_argument("--old-panel", required=True, type=Path)
    parser.add_argument("--candidate-panel", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    versions = {"old": args.old_panel, "complete": args.candidate_panel}
    models = {"shrink_k3": shrink}
    for family, interaction in (("ridge", False), ("ridge_interaction", True)):
        for name, fields in (("base", ()), ("budget", ("school_budget",)),
                             ("size", ("teacher_count", "student_count")),
                             ("budget_size", ("school_budget", "teacher_count", "student_count"))):
            models[f"{family}_{name}"] = (
                lambda fit, hold, fields=fields, interaction=interaction: ridge(fit, hold, fields, interaction))
    report = {}
    for version, panel_path in versions.items():
        data = training(args.train, panel_path)
        report[version] = {
            "rows": len(data),
            "schools": len({r["school_id"] for r in data}),
            "budget_rows": sum(r["school_budget"] is not None for r in data),
            "budget_schools": len({r["school_id"] for r in data if r["school_budget"] is not None}),
            "results": {scheme: {name: evaluate(data, field, model) for name, model in models.items()}
                        for scheme, field in (("five_fold", "cv_fold"), ("loyo", "school_id"))},
        }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    output = args.out
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for scheme in ("five_fold", "loyo"):
        print(scheme, "model | old MAE | complete MAE | old MRE | complete MRE | old本科 MAE | complete本科 MAE")
        for name in models:
            a, b = [report[version]["results"][scheme][name] for version in versions]
            print(f"{name:29s} {a['pooled']['mae']:8.0f} {b['pooled']['mae']:8.0f} "
                  f"{a['pooled']['mre']:7.2%} {b['pooled']['mre']:7.2%} "
                  f"{a['by_category']['本科']['mae']:8.0f} {b['by_category']['本科']['mae']:8.0f}")


if __name__ == "__main__":
    main()

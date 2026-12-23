"""Reproduce B's cold-start Ridge LOYO on the supplied training CSV only."""

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
from statistics import median

import numpy as np


def read_training(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    keys = {(r["school_id"], r["province"], r["year"]) for r in rows}
    assert len(keys) == len(rows)
    assert all(row.get("split") == "train" and float(row["min_rank"]) > 0 for row in rows)
    return rows


def predict(fit, hold):
    categories = sorted({r["category"] for r in fit})
    provinces = sorted({r["province"] for r in fit})

    def matrix(rows):
        return np.array([
            [1.0] + [float(r["category"] == c) for c in categories]
            + [float(r["province"] == p) for p in provinces]
            for r in rows
        ])

    x = matrix(fit)
    y = np.array([np.log(float(r["min_rank"])) for r in fit])
    penalty = np.eye(x.shape[1]) * 10
    penalty[0, 0] = 0
    beta = np.linalg.solve(x.T @ x + penalty, x.T @ y)
    return np.exp(matrix(hold) @ beta)


def compare(rows):
    results = []
    for school in sorted({r["school_id"] for r in rows}):
        fit = [r for r in rows if r["school_id"] != school]
        hold = [r for r in rows if r["school_id"] == school]
        assert school not in {r["school_id"] for r in fit}
        groups, classes = defaultdict(list), defaultdict(list)
        for row in fit:
            actual = float(row["min_rank"])
            groups[(row["category"], row["province"])].append(actual)
            classes[row["category"]].append(actual)
        fallback = median(float(row["min_rank"]) for row in fit)
        reference = [median(groups.get((r["category"], r["province"]))
                            or classes.get(r["category"]) or [fallback]) for r in hold]
        actual = np.array([float(r["min_rank"]) for r in hold])
        ridge = predict(fit, hold)
        ridge_error = np.abs(ridge - actual)
        ref_error = np.abs(np.array(reference) - actual)
        results.append({
            "school_id": school, "category": hold[0]["category"], "n": len(hold),
            "ridge_mae": float(ridge_error.mean()), "median_baseline_mae": float(ref_error.mean()),
            "ridge_mre": float(np.median(ridge_error / actual)),
            "ridge_win": bool(ridge_error.mean() < ref_error.mean()),
        })
    return results


def summary(rows):
    n = sum(r["n"] for r in rows)
    return {"n": n, "schools": len(rows),
            "ridge_mae": sum(r["n"] * r["ridge_mae"] for r in rows) / n,
            "median_baseline_mae": sum(r["n"] * r["median_baseline_mae"] for r in rows) / n,
            "wins": sum(r["ridge_win"] for r in rows)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--train", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    schools = compare(read_training(args.train))
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / "training-loyo-by-school.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(schools[0]))
        writer.writeheader()
        writer.writerows(schools)
    report = {"overall": summary(schools),
              "by_category": {c: summary([r for r in schools if r["category"] == c])
                              for c in sorted({r["category"] for r in schools})}}
    (args.out / "training-loyo-summary.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

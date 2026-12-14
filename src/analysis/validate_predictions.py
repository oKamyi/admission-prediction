"""Independently score predictions against the frozen external records."""

import argparse
import csv
import json
import math
from pathlib import Path
from statistics import mean

KEYS = ("school_id", "province", "year")
EXTERNAL = {"S001", "S049", "S050"}


def read_values(path, column):
    values = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            key = tuple(row[name] for name in KEYS)
            if key in values:
                raise ValueError(f"Duplicate key in {path.name}: {key}")
            value = float(row[column])
            if not math.isfinite(value):
                raise ValueError(f"Non-finite {column}: {key}")
            values[key] = value
    return values


def metrics(pairs):
    actual_mean = mean(actual for actual, _ in pairs)
    errors = [predicted - actual for actual, predicted in pairs]
    squared_error = sum(error**2 for error in errors)
    total_variance = sum((actual - actual_mean)**2 for actual, _ in pairs)
    return {
        "rows": len(pairs), "mae": mean(map(abs, errors)),
        "rmse": math.sqrt(squared_error / len(errors)),
        "r2": 1 - squared_error / total_variance if total_variance else None,
        "mean_signed_error": mean(errors),
        "nonpositive_predictions": sum(predicted <= 0 for _, predicted in pairs),
    }


def evaluate(panel, predictions, output):
    labels = {
        key: value for key, value in read_values(panel, "min_rank").items()
        if key[0] in EXTERNAL
    }
    if {key[0] for key in labels} != EXTERNAL:
        raise ValueError("Reference panel must contain all three external schools")
    if any(value <= 0 for value in labels.values()):
        raise ValueError("Reference panel contains an invalid external rank")
    predicted = read_values(predictions, "prediction")
    missing, extra = labels.keys() - predicted.keys(), predicted.keys() - labels.keys()
    if missing or extra:
        raise ValueError(f"External keys differ: {len(missing)} missing, {len(extra)} unexpected")
    ordered = sorted(labels)
    with panel.open(encoding="utf-8-sig", newline="") as stream:
        proxy = {
            tuple(row[name] for name in KEYS): row["is_proxy"].strip().lower()
            for row in csv.DictReader(stream) if row["school_id"] in EXTERNAL
        }
    if not set(proxy.values()) <= {"true", "false"}:
        raise ValueError("Missing or invalid is_proxy in reference panel")
    result = {
        "by_is_proxy": {
            flag: metrics([(labels[key], predicted[key]) for key in ordered if proxy[key] == flag])
            for flag in sorted(set(proxy.values()))
        },
        "overall": metrics([(labels[key], predicted[key]) for key in ordered]),
        "by_school": {
            school: metrics([(labels[key], predicted[key]) for key in ordered if key[0] == school])
            for school in sorted(EXTERNAL)
        },
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "metrics.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    with (output / "residuals.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow([*KEYS, "actual_min_rank", "prediction", "signed_error", "is_proxy"])
        writer.writerows((*key, labels[key], predicted[key], predicted[key] - labels[key], proxy[key]) for key in ordered)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", type=Path, default=Path("data/processed/panel_clean.csv"))
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = evaluate(args.panel, args.predictions, args.output)
    print(json.dumps(result["overall"], indent=2))


if __name__ == "__main__":
    main()

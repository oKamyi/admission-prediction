"""B-only holdout preparation. Requires the split_data module from PR #22."""
import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

KEY = ["school_id", "province", "year"]
EXTERNAL = {"S001", "S049", "S050"}
MASKED = ["min_rank", "min_score", "avg_rank", "avg_score"]
INPUTS = KEY + ["category", "teacher_count", "student_count", "school_budget"]
SEED = 20261210
N_FOLDS = 5
VAL_SCHOOLS = 10


def assign(schools, splitter):
    # Keep the PR #22 stratum allocation and systematic selection unchanged.
    val, _ = splitter._assign_val(schools, VAL_SCHOOLS)
    train = schools.loc[~schools.school_id.isin(val)].copy()
    if len(val) != VAL_SCHOOLS or len(train) != 34:
        raise ValueError("Unexpected school allocation")
    folds = splitter._cv_folds(train, n_folds=N_FOLDS, seed=SEED)
    if set(folds) != set(train.school_id) or set(folds.values()) != set(range(N_FOLDS)):
        raise ValueError("Incomplete grouped cross-validation folds")
    return val, folds


def freeze(panel, features, splitter, output, rehearsal=False):
    if output.resolve().is_relative_to(Path(__file__).resolve().parents[2]):
        raise ValueError("Choose a private directory outside the repository")
    missing = set(MASKED) - set(panel.columns)
    if missing:
        raise ValueError(f"Missing panel outcome columns: {', '.join(sorted(missing))}")
    if panel.duplicated(KEY).any() or panel.min_rank.isna().any() or (panel.min_rank <= 0).any():
        raise ValueError("Invalid panel keys or labels")
    if panel.category.isna().any() or panel.groupby("school_id").category.nunique().ne(1).any():
        raise ValueError("Inconsistent category")
    if not rehearsal and (panel.school_id.isin(EXTERNAL).sum() != 114 or
                          set(panel.category) != set(splitter.CATEGORY_ORDER) or
                          panel.loc[panel.school_id.isin(EXTERNAL), "school_budget"].isna().any()):
        raise ValueError("Wait for the four-tier panel and complete external budgets")
    pool, test = features
    if (set(MASKED[1:]) | {"over_line", "rank_share"}) & set(pool.columns):
        raise ValueError("Outcome-derived fields in training export")
    if set(test.school_id) != EXTERNAL or set(pool.school_id) & EXTERNAL:
        raise ValueError("Invalid external school set")
    cols = ["min_rank", "category", "teacher_count", "student_count"]
    joined = pd.concat([pool, test], ignore_index=True)
    pd.testing.assert_frame_equal(panel.set_index(KEY)[cols].sort_index(),
                                  joined.set_index(KEY)[cols].sort_index(),
                                  check_dtype=False, check_exact=True)
    schools = splitter._school_table(pool)
    val, folds = assign(schools, splitter)
    train = pool.loc[~pool.school_id.isin(val)].copy()
    train["cv_fold"] = train.school_id.map(folds)
    if train["cv_fold"].isna().any():
        raise ValueError("Missing cv_fold for a training row")
    tables = {"train": train, "val": pool.loc[pool.school_id.isin(val)], "test": test}
    source = Path(splitter.__file__).read_bytes().replace(b"\r\n", b"\n")
    fold_version = hashlib.sha1(f"blob {len(source)}\0".encode("ascii") + source).hexdigest()
    private, handoff = output / "private", output / "for_c"
    output.mkdir(parents=True, exist_ok=False)
    private.mkdir()
    handoff.mkdir()
    manifest = {"rehearsal": rehearsal, "fold_version": fold_version,
                "seed": SEED, "n_folds": N_FOLDS, "val_schools": VAL_SCHOOLS,
                "panel_cross_check": {"stale": False, "rows": len(panel)},
                "splits": {}, "split_fingerprints": {}, "sha256": {}}
    for name, frame in tables.items():
        frame = frame.sort_values(KEY).copy()
        frame.insert(0, "split", name)
        path = private / (name + ".csv")
        frame.to_csv(path, index=False, lineterminator="\r\n")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        manifest["sha256"][name] = digest
        manifest["split_fingerprints"][name] = digest[:12]
        summary = splitter._school_table(frame)
        manifest["splits"][name] = {
            "rows": len(frame), "schools": len(summary),
            "by_year": frame.year.value_counts().sort_index().to_dict(),
            "by_category": frame.category.value_counts().to_dict(),
            "strata": (summary.category + "|" + summary.year_pattern).value_counts().to_dict()}
    # C receives training labels and the masked panel. Holdout inference runs locally.
    blind = panel[INPUTS + MASKED].copy()
    held = ~blind.school_id.isin(folds)
    blind.loc[held, MASKED] = None
    if blind.loc[held, MASKED].notna().any().any():
        raise ValueError("Unmasked holdout outcomes")
    blind.to_csv(handoff / "panel_clean_blind.csv", index=False)
    (handoff / "train.csv").write_bytes((private / "train.csv").read_bytes())
    (output / "split_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


if __name__ == "__main__":
    from src.modeling import split_data

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--panel", type=Path, default=Path("data/processed/panel_clean.csv"))
    parser.add_argument("--features", type=Path, default=Path("../B-private/features"))
    parser.add_argument("--rehearsal", action="store_true")
    args = parser.parse_args()
    source = pd.read_csv(args.panel)
    inputs = [pd.read_csv(args.features / f"features_{name}.csv", float_precision="round_trip")
              for name in ("train", "external")]
    result = freeze(source, inputs, split_data, args.output, args.rehearsal)
    print(result["split_fingerprints"], "rehearsal:", args.rehearsal)

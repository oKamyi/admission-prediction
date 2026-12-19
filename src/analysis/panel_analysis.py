"""Spark SQL analysis and training-only feature preparation for member B."""

import argparse
import csv
import json
import math
from itertools import combinations_with_replacement
from pathlib import Path

from pyspark.ml import Pipeline
from pyspark.ml.feature import OneHotEncoder, PCA, StandardScaler, StringIndexer, VectorAssembler
from pyspark.ml.functions import vector_to_array
from pyspark.sql import SparkSession, functions as F

KEYS = ("school_id", "province", "year")
TARGET = "min_rank"
HOLDOUT = ("S001", "S049", "S050")
CATEGORIES = ("province", "category")
PCA_INPUTS = ("teacher_count", "student_count")
CANDIDATE_AUDIT_COLUMNS = ("candidates_total", "candidates_summer")
AUDIT_NUMERIC = (
    "year", "teacher_count", "student_count", "plan_count",
    "school_budget", "batch_line", "over_line", *CANDIDATE_AUDIT_COLUMNS,
)


def read_panel(spark, path):
    uri = path.resolve().as_uri()
    if path.suffix.lower() == ".csv":
        panel = spark.read.option("header", True).option("inferSchema", True).csv(uri)
    else:
        panel = spark.read.parquet(uri)
    # Older exports have neither of the two comparable candidate counts.
    for name in CANDIDATE_AUDIT_COLUMNS:
        if name not in panel.columns:
            panel = panel.withColumn(name, F.lit(None))
    panel = panel.withColumn("over_line", F.col("min_score").cast("double") - F.col("batch_line"))
    for name in (*AUDIT_NUMERIC, TARGET):
        panel = panel.withColumn(name, F.col(name).cast("double"))
    return panel.withColumn("year", F.col("year").cast("int"))


def split_panel(panel):
    invalid = F.col(TARGET).isNull() | F.isnan(TARGET) | (F.col(TARGET) <= 0)
    for name in (*KEYS, "category", *PCA_INPUTS):
        invalid = invalid | F.col(name).isNull()
    if panel.where(invalid).limit(1).count():
        raise ValueError("Panel contains missing required fields or invalid ranks")
    if panel.groupBy(*KEYS).count().where("count > 1").limit(1).count():
        raise ValueError("Duplicate school_id/province/year in panel")
    held_out = F.col("school_id").isin(*HOLDOUT)
    train, external = panel.where(~held_out), panel.where(held_out)
    if {row.school_id for row in external.select("school_id").distinct().collect()} != set(HOLDOUT):
        raise ValueError("One or more required external schools are missing")
    return train, external


def fit_features(train):
    """Fit on the training side only. Refit inside each training fold during tuning."""
    indices = [f"{name}_index" for name in CATEGORIES]
    encoded = [f"{name}_ohe" for name in CATEGORIES]
    return Pipeline(stages=[
        StringIndexer(
            inputCols=list(CATEGORIES), outputCols=indices,
            handleInvalid="keep", stringOrderType="alphabetAsc",
        ),
        OneHotEncoder(inputCols=indices, outputCols=encoded, dropLast=False),
        VectorAssembler(inputCols=list(PCA_INPUTS), outputCol="school_numeric"),
        StandardScaler(
            inputCol="school_numeric", outputCol="school_scaled", withMean=True, withStd=True,
        ),
        PCA(k=len(PCA_INPUTS), inputCol="school_scaled", outputCol="school_pca"),
    ]).fit(train)


def write_rows(path, columns, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(columns)
        writer.writerows(rows)


def export_frame(path, frame):
    write_rows(path, frame.columns, (tuple(row) for row in frame.collect()))


def summarize(panel, columns):
    return panel.groupBy(*columns).agg(
        F.count("*").alias("rows"),
        F.countDistinct("school_id").alias("schools"),
        F.percentile_approx(TARGET, 0.25, 10000).alias("q25"),
        F.percentile_approx(TARGET, 0.50, 10000).alias("median"),
        F.percentile_approx(TARGET, 0.75, 10000).alias("q75"),
    ).orderBy(*columns)


def audit_correlations(train, output):
    names = (*AUDIT_NUMERIC, TARGET)
    audit = train.select(*[
        F.when(~F.isnan(name), F.col(name)).alias(name) for name in names
    ], "plan_count_imputed").cache()
    pairs = list(combinations_with_replacement(names, 2))
    expressions = []
    for index, (left, right) in enumerate(pairs):
        valid = F.col(left).isNotNull() & F.col(right).isNotNull()
        expressions.extend([
            F.count(F.when(valid, 1)).alias(f"n{index}"),
            F.corr(left, right).alias(f"r{index}"),
        ])
    stats = audit.agg(*expressions).first()
    rows = []
    for index, (left, right) in enumerate(pairs):
        value = stats[f"r{index}"]
        rows.append((left, right, stats[f"n{index}"], value if value is not None and math.isfinite(value) else None))
    write_rows(output / "pearson_train.csv", ["feature_a", "feature_b", "paired_rows", "pearson_r"], rows)
    audit.unpersist()


def export_features(frame, model, output, filename, metadata=()):
    labels = model.stages[0].labelsArray
    category_columns = []
    for name, values in zip(CATEGORIES, labels):
        vector = vector_to_array(f"{name}_ohe")
        category_columns.extend(
            vector[index].alias(f"{name}_onehot_{index}")
            for index in range(len(values) + 1)
        )
    pcs = vector_to_array("school_pca")
    export_frame(output / filename, frame.select(
        *KEYS, TARGET, "category", "plan_count_imputed",
        *PCA_INPUTS, *category_columns,
        *[pcs[index].alias(f"pc{index + 1}") for index in range(len(PCA_INPUTS))],
        *metadata,
    ).orderBy(*KEYS))


def run(spark, source, output):
    panel = read_panel(spark, source).cache()
    train, external = split_panel(panel)
    output.mkdir(parents=True, exist_ok=True)
    for columns in (("year",), ("province",), ("category",), ("province", "year"), ("category", "province", "year")):
        export_frame(output / f"rank_by_{'_'.join(columns)}.csv", summarize(panel, columns))

    previous = panel.select(
        "school_id", "province", (F.col("year") + 1).alias("year"),
        F.col(TARGET).alias("previous_rank"),
    )
    matched = panel.join(previous, list(KEYS)).withColumn("rank_change", F.col(TARGET) - F.col("previous_rank"))
    export_frame(output / "matched_year_change.csv", matched.groupBy("province", "year").agg(
        F.count("*").alias("matched_schools"),
        F.count(F.when(F.col("rank_change") < 0, 1)).alias("rank_improved"),
        F.count(F.when(F.col("rank_change") > 0, 1)).alias("rank_declined"),
        F.count(F.when(F.col("rank_change") == 0, 1)).alias("rank_unchanged"),
        F.percentile_approx("rank_change", 0.5, 10000).alias("median_rank_change"),
    ).orderBy("province", "year"))

    coverage_rows = []
    counts = {}
    for split, frame in (("train", train), ("external", external)):
        stats = frame.agg(
            F.count("*").alias("rows"),
            *[F.count(F.when(F.col(name).isNotNull() & ~F.isnan(name), 1)).alias(name) for name in AUDIT_NUMERIC],
            F.count(F.when(F.col("plan_count_imputed") == False, 1)).alias("plan_count_observed"),
        ).first()
        counts[split] = stats.rows
        coverage_rows.extend((split, name, stats[name], stats.rows) for name in (*AUDIT_NUMERIC, "plan_count_observed"))
    write_rows(output / "coverage.csv", ["split", "feature", "available", "rows"], coverage_rows)
    audit_correlations(train, output)

    model = fit_features(train)
    pca = model.stages[-1]
    variance = list(pca.explainedVariance)
    cumulative = [sum(variance[:index + 1]) for index in range(len(variance))]
    keep = next((index + 1 for index, value in enumerate(cumulative) if value >= 0.90), len(variance))
    write_rows(output / "pca_variance.csv", ["component", "explained", "cumulative", "retained"], [
        (f"pc{index + 1}", value, cumulative[index], index < keep)
        for index, value in enumerate(variance)
    ])
    write_rows(output / "pca_weights.csv", ["feature", "pc1", "pc2"], [
        (name, *[float(value) for value in pca.pc.toArray()[index]])
        for index, name in enumerate(PCA_INPUTS)
    ])
    export_features(model.transform(train), model, output, "features_train.csv")
    metadata = ("is_proxy", "confidence")
    export_features(model.transform(external), model, output, "features_external.csv", metadata)

    category_map = {
        name: [*values, None] for name, values in zip(CATEGORIES, model.stages[0].labelsArray)
    }
    common = ["year", *[
        f"{name}_onehot_{index}"
        for name, values in category_map.items()
        for index in range(len(values))
    ]]
    manifest = {
        "source": source.name, "label": TARGET, "keys": KEYS, "external_schools": HOLDOUT,
        "rows": counts, "category_labels_by_index": category_map, "pca_input": PCA_INPUTS,
        "audit_numeric": AUDIT_NUMERIC,
        "audit_note": "over_line = min_score - batch_line shares the outcome with min_rank. Audit only. Never use as a model input.",
        "external_metadata": metadata,
        "baseline_features": [*common, *PCA_INPUTS],
        "pca_features": [*common, *[f"pc{index + 1}" for index in range(keep)]],
    }
    (output / "feature_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Spark {spark.version}. Train: {counts['train']}. External: {counts['external']}. Retained PCs: {keep}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("data/processed/panel_from_mongo.parquet"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.resolve().is_relative_to(Path(__file__).resolve().parents[2]):
        parser.error("Choose an output directory outside the repository")
    spark = SparkSession.builder.appName("SDM371-B-analysis").getOrCreate()
    try:
        spark.sparkContext.setLogLevel("WARN")
        run(spark, args.input, args.output)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()

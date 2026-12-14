"""预处理环节：清洗面板数据，输出供存储与分析使用的干净数据集。

清洗口径（与 docs/data-dictionary.md 一致）：
- 去重：以 school_id + province + year 为唯一键，保留首条；
- 异常值：min_rank <= 0 或 > 1,000,000 视为异常，置为缺失；
- 缺失值：目标变量 min_rank 缺失的行直接剔除；plan_count 缺失一律留空
  （null），不再做同校均值 / 全局均值 / 常数兜底（C 2026-12-13 Issue#12
  要求：跨省同校均值会抹平省×年差异，全局常数 735 会给外部留出集注入
  假特征）；plan_count_imputed 保留为追溯标记：True=该格无真值（旧链路
  会被均值兜底），False=有真值；map 中的 plan_count_break / break_type /
  revision_review / plan_count_note 原样透传，不参与插补；
- 类别编码、标准化留到分析环节（B）处理，本脚本不做。

用法：
    python -m src.collection.clean_preprocess                 # 默认从 Kafka 消费
    python -m src.collection.clean_preprocess --source file  # 直接读 raw CSV（调试/重跑）
"""
from __future__ import annotations

import argparse
import json

import pandas as pd
from kafka import KafkaConsumer

from src.common import config

MIN_RANK_FLOOR = 1
MIN_RANK_CAP = 1_000_000

# C 2026-12-14 要求：9 行旧 map 与当前官方表重算残差使用该复核代码。
RESIDUAL_REVIEW_CODE = "old_map_vs_current_official_reparse_residual"

NUMERIC_COLS = [
    "min_rank",
    "min_score",
    "avg_score",
    "avg_rank",
    "plan_count",
    "province_segment_count",
    "candidates_total",
    "candidates_summer",
    "batch_line",
    "school_budget",
    "teacher_count",
    "student_count",
]


def load_from_kafka() -> pd.DataFrame:
    """从采集主题消费一批记录。"""
    consumer = KafkaConsumer(
        config.KAFKA_TOPIC_RAW,
        bootstrap_servers=config.KAFKA_BOOTSTRAP_SERVERS,
        value_deserializer=lambda v: json.loads(v.decode("utf-8")),
        auto_offset_reset="earliest",
        consumer_timeout_ms=10000,
        request_timeout_ms=20000,
    )
    records = [msg.value for msg in consumer]
    consumer.close()
    if not records:
        raise RuntimeError(f"主题 {config.KAFKA_TOPIC_RAW} 暂无消息，请先运行 kafka_producer.py")
    return pd.DataFrame(records)


def load_from_file() -> pd.DataFrame:
    return pd.read_csv(config.DATA_RAW_DIR / "panel_raw.csv")


def clean(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    stats: dict = {"raw_rows": len(df)}

    # 类型规整
    df["year"] = df["year"].astype(int)
    for col in NUMERIC_COLS:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    # 1) 去重
    before = len(df)
    df = df.drop_duplicates(subset=["school_id", "province", "year"], keep="first").copy()
    stats["duplicates_removed"] = before - len(df)

    # 2) 异常位次置空
    bad = df["min_rank"].notna() & (
        (df["min_rank"] <= MIN_RANK_FLOOR) | (df["min_rank"] > MIN_RANK_CAP)
    )
    df.loc[bad, "min_rank"] = pd.NA

    # 3) 目标变量缺失 → 剔除
    before = len(df)
    df = df.dropna(subset=["min_rank"]).copy()
    stats["target_missing_dropped"] = before - len(df)

    # 4) plan_count 缺失不再插补（C 2026-12-13 Issue#12）：
    #    有真值保留；缺失留空（可空整型 Int64，CSV 写出为空、JSON/Mongo 为 null）。
    #    plan_count_imputed 保留为追溯标记：True=无真值（旧链路会被兜底），
    #    False=有真值。下游 panel_analysis 以 imputed==False 统计观测数，语义不变。
    missing_plan = df["plan_count"].isna()
    df["plan_count_imputed"] = missing_plan
    df["plan_count"] = df["plan_count"].astype("Int64")
    stats["plan_count_observed"] = int((~missing_plan).sum())
    stats["plan_count_missing"] = int(missing_plan.sum())
    # 兼容旧日志键名：此处数值表示“无真值、未插补”的行数
    stats["plan_count_imputed"] = int(missing_plan.sum())

    # map 审计列必须随 clean 面板透传；Kafka 旧消息缺列时补默认值。
    if "plan_count_break" not in df.columns:
        df["plan_count_break"] = 0
    df["plan_count_break"] = (
        pd.to_numeric(df["plan_count_break"], errors="coerce")
        .fillna(0)
        .astype("Int64")
    )
    for col in ("break_type", "revision_review", "plan_count_note"):
        if col not in df.columns:
            df[col] = ""
        df[col] = df[col].fillna("").astype(str)

    stats["plan_count_break"] = int((df["plan_count_break"] == 1).sum())
    stats["revision_review_residual"] = int(
        (df["revision_review"] == RESIDUAL_REVIEW_CODE).sum()
    )

    stats["clean_rows"] = len(df)
    return df.reset_index(drop=True), stats


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", choices=["kafka", "file"], default="kafka")
    args = parser.parse_args()

    config.ensure_data_dirs()
    df = load_from_kafka() if args.source == "kafka" else load_from_file()

    clean_df, stats = clean(df)
    out_path = config.DATA_PROCESSED_DIR / "panel_clean.csv"
    clean_df.to_csv(
        out_path,
        index=False,
        encoding="utf-8-sig",
        lineterminator="\n",
    )

    print(f"[clean_preprocess] 数据源: {args.source}")
    for key, value in stats.items():
        print(f"  - {key}: {value}")
    print(f"[clean_preprocess] 输出: {out_path}")


if __name__ == "__main__":
    main()

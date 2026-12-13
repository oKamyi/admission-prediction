"""预处理环节：清洗面板数据，输出供存储与分析使用的干净数据集。

清洗口径（与 docs/data-dictionary.md 一致）：
- 去重：以 school_id + province + year 为唯一键，保留首条；
- 异常值：min_rank <= 0 或 > 1,000,000 视为异常，置为缺失；
- 缺失值：目标变量 min_rank 缺失的行直接剔除；plan_count 缺失按同校往年
  均值（兜底全局均值）填补，并打 plan_count_imputed 标记；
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

    # 4) plan_count 缺失 → 同校均值填补，打标记
    df["plan_count_imputed"] = False
    missing = df["plan_count"].isna()
    group_mean = df.groupby("school_id")["plan_count"].transform("mean")
    global_mean = df["plan_count"].mean()
    # 计划数部分省年已采真值（粤鲁浙，见 plan_count_map.csv）；仅缺失行兜底。
    # 同校 / 全局均值均为空时，用基准常数 60 兜底，避免 NaN 无法转整型；
    # 兜底行打 imputed 标记，仅作占位，供下游 B 阶段复核或删列。
    fallback_plan = float(global_mean) if pd.notna(global_mean) else 60.0
    df["plan_count"] = df["plan_count"].fillna(group_mean).fillna(global_mean).fillna(fallback_plan)
    df.loc[missing, "plan_count_imputed"] = True
    df["plan_count"] = df["plan_count"].round().astype(int)
    stats["plan_count_imputed"] = int(missing.sum())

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
    clean_df.to_csv(out_path, index=False, encoding="utf-8-sig")

    print(f"[clean_preprocess] 数据源: {args.source}")
    for key, value in stats.items():
        print(f"  - {key}: {value}")
    print(f"[clean_preprocess] 输出: {out_path}")


if __name__ == "__main__":
    main()

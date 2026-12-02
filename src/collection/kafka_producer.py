"""采集环节：读取原始面板数据，作为 Kafka 生产者分发到采集主题。

模拟真实采集过程：将 data/raw/panel_raw.csv 逐条序列化为 JSON，
发送到 Kafka 主题 admission-raw，供下游清洗环节消费。

用法（VM 内，依赖已安装）：
    python -m src.collection.kafka_producer
"""
from __future__ import annotations

import json

import pandas as pd
from kafka import KafkaProducer

from src.common import config


def to_record(row: pd.Series) -> dict:
    """转成可 JSON 序列化的字典；缺失值统一为 None。"""
    record = row.where(pd.notnull(row), None).to_dict()
    return record


def main() -> None:
    config.ensure_data_dirs()
    raw_path = config.DATA_RAW_DIR / "panel_raw.csv"
    if not raw_path.exists():
        raise FileNotFoundError(f"原始数据不存在，请先运行 generate_panel_data.py: {raw_path}")

    df = pd.read_csv(raw_path)

    producer = KafkaProducer(
        bootstrap_servers=config.KAFKA_BOOTSTRAP_SERVERS,
        value_serializer=lambda v: json.dumps(v, ensure_ascii=False).encode("utf-8"),
        acks="1",
        retries=3,
    )

    sent = 0
    for _, row in df.iterrows():
        producer.send(config.KAFKA_TOPIC_RAW, value=to_record(row))
        sent += 1

    producer.flush()
    producer.close()
    print(f"[kafka_producer] 已发送 {sent} 条记录到主题 {config.KAFKA_TOPIC_RAW}")


if __name__ == "__main__":
    main()

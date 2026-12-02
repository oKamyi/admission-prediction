"""采集环节辅助：把原始 CSV 转成一行一条 JSON 的 JSONL 文件。

背景：VM 环境下纯 Python 生产者批量投递不稳定，而 Kafka 自带命令行生产者
（Java 客户端）批量写入可靠。本脚本只做本地文件转换，不连接 Kafka；
产出的 JSONL 随后由命令行生产者喂进 admission-raw 主题，Python 消费者照常读取。

输出：data/raw/admission-raw.jsonl（每行一条 JSON 记录，缺失值为 null）。

用法（VM 内，依赖已安装）：
    python -m src.collection.csv_to_jsonl
"""
from __future__ import annotations

import json

import pandas as pd

from src.common import config


def main() -> None:
    config.ensure_data_dirs()
    raw_path = config.DATA_RAW_DIR / "panel_raw.csv"
    if not raw_path.exists():
        raise FileNotFoundError(f"原始数据不存在，请先运行 generate_panel_data.py: {raw_path}")

    df = pd.read_csv(raw_path)

    out_path = config.DATA_RAW_DIR / "admission-raw.jsonl"
    count = 0
    with open(out_path, "w", encoding="utf-8") as f:
        for _, row in df.iterrows():
            record = row.where(pd.notnull(row), None).to_dict()
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            count += 1

    print(f"[csv_to_jsonl] 转换 {count} 条记录")
    print(f"[csv_to_jsonl] 输出: {out_path}")


if __name__ == "__main__":
    main()

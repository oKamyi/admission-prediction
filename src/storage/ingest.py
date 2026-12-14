"""存储环节：将清洗后面板数据入库 MongoDB。

按唯一键 school_id + province + year 做 upsert，重复执行不会产生重复记录。

用法（VM 内，依赖已安装）：
    python -m src.storage.ingest
"""
from __future__ import annotations

import pandas as pd

from src.common import config
from src.storage.db import get_collection

UNIQUE_KEYS = ["school_id", "province", "year"]


def _to_native(value):
    """NaN/NaT -> None；numpy 标量 -> Python 原生类型（供 pymongo 编码）。"""
    if pd.isna(value):
        return None
    return value.item() if hasattr(value, "item") else value


def main() -> None:
    coll = get_collection()
    clean_path = config.DATA_PROCESSED_DIR / "panel_clean.csv"
    if not clean_path.exists():
        raise FileNotFoundError(f"清洗数据不存在，请先运行 clean_preprocess.py: {clean_path}")

    df = pd.read_csv(clean_path)
    # plan_count 含缺失时 pandas 会推断为 float64；显式转回可空整型，
    # 使非空值以 BSON int 入库（而非 2793.0 这样的 double），缺失为 null。
    if "plan_count" in df.columns:
        df["plan_count"] = pd.to_numeric(df["plan_count"], errors="coerce").astype("Int64")
    records = df.to_dict("records")

    upserted = 0
    for record in records:
        record = {k: _to_native(v) for k, v in record.items()}
        query = {key: record[key] for key in UNIQUE_KEYS}
        coll.update_one(query, {"$set": record}, upsert=True)
        upserted += 1

    total = coll.count_documents({})
    print(f"[ingest] 本次写入/更新 {upserted} 条；集合 {config.MONGO_COLLECTION} 当前共 {total} 条")


if __name__ == "__main__":
    main()

"""存储环节：从 MongoDB 导出分析环节可用的数据集（CSV / Parquet）。

用法：
    python -m src.storage.export
"""
from __future__ import annotations

import pandas as pd

from src.common import config
from src.storage.db import get_collection


def main() -> None:
    coll = get_collection()
    docs = list(coll.find({}, {"_id": 0}))
    df = pd.DataFrame(docs)

    config.ensure_data_dirs()
    csv_path = config.DATA_PROCESSED_DIR / "panel_from_mongo.csv"
    df.to_csv(csv_path, index=False, encoding="utf-8-sig")
    print(f"[export] CSV 导出: {csv_path}  行数: {len(df)}")

    parquet_path = config.DATA_PROCESSED_DIR / "panel_from_mongo.parquet"
    try:
        df.to_parquet(parquet_path, index=False)
        print(f"[export] Parquet 导出: {parquet_path}")
    except Exception as exc:  # pyarrow 未装时仅跳过 Parquet
        print(f"[export] Parquet 导出跳过（缺少 pyarrow）: {exc}")


if __name__ == "__main__":
    main()

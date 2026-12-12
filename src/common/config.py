"""项目公共配置：路径、Kafka、MongoDB、数据规模参数。

连接参数优先读取环境变量（.env），缺省值对应 VM 内单机开发环境。
"""
from __future__ import annotations

import os
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    # 未装 python-dotenv 时直接读系统环境变量，不影响运行
    pass

# 项目根目录（src/common/config.py 向上两级）
ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_RAW_DIR = ROOT_DIR / "data" / "raw"
DATA_PROCESSED_DIR = ROOT_DIR / "data" / "processed"

# Kafka
KAFKA_BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
KAFKA_TOPIC_RAW = os.getenv("KAFKA_TOPIC_RAW", "admission-raw")

# MongoDB
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB = os.getenv("MONGO_DB", "admission")
MONGO_COLLECTION = os.getenv("MONGO_COLLECTION", "panel_records")

# 数据规模
# 年份口径切到 2022–2026；2021 仅保留深圳大学锚点特例（见 real_anchors.py），
# 2019 / 2020 弃用。环境变量 YEARS 可覆盖。
YEARS = [int(y) for y in os.getenv("YEARS", "2022,2023,2024,2025,2026").split(",")]
NUM_SCHOOLS = int(os.getenv("NUM_SCHOOLS", "50"))
NUM_PROVINCES = int(os.getenv("NUM_PROVINCES", "10"))
RANDOM_SEED = int(os.getenv("RANDOM_SEED", "42"))

# 面板数据字段（与 docs/data-dictionary.md 保持一致）
RAW_FIELDS = [
    "school_id",
    "school_name",
    "province",
    "year",
    "min_rank",
    "min_score",
    "avg_score",
    "avg_rank",
    "plan_count",
    # 旧 province_candidates 已改名 province_segment_count：口径混杂（科类分数段
    # 累计/物理类考生数/夏季参考约数），仅存档备查，禁止入模。
    "province_segment_count",
    # 高考报名总数（含春季/对口/高职单招）与夏季统一高考参考人数，严格分口径，
    # 取不到留空、不估算。
    "candidates_total",
    "candidates_summer",
    "batch_line",
    "school_budget",
    "teacher_count",
    "student_count",
    "category",
]


def ensure_data_dirs() -> None:
    """确保 raw / processed 数据目录存在。"""
    DATA_RAW_DIR.mkdir(parents=True, exist_ok=True)
    DATA_PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

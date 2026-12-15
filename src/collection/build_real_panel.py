"""真实面板回灌：把真实录取台账 + 锚点校 + 省级基线对齐成下游面板 schema。

背景
----
旧 ``generate_panel_data.py`` 产出的是 50 校 × 10 省 × 6 年的仿真面板，
校别特征（预算 / 师资 / 规模）与省级环境字段均为仿真量级，不可复用。本脚本
改为读取已采集的真实台账，输出下游 ``clean_preprocess → ingest → export``
链路可直接消费的 ``data/raw/panel_raw.csv``，接口字段与旧面板保持一致。

输入
----
- ``data/real/admission_real_extended.csv``：真实录取主表（y = ``min_rank``）。
- ``data/real/school_features.csv``：校别真实特征台账（预算 / 师资 / 在校生）。
- ``src.collection.real_anchors``：三所外部验证锚点校（S001 中大 / S049 广大 /
  S050 深大）录取记录与 2024 十省省级基线；锚点校不在主表内，在此并入。

口径
----
- 粒度：一条记录 = 学校 × 省份 × 年份；唯一键 ``school_id + province + year``，
  重复保留首条（主表优先，锚点补充）。
- 只纳入 ``min_rank`` 非空的行；目标缺失格不铺仿真空行，交清洗环节剔除。
- 校别特征：台账有真值用真值，取不到留空，**不在本步做仿真填充**；
  留空的预算 / 师资 / 规模交 B 阶段决定填补或删列（策略待拍板，脚本不预设）。
- ``plan_count``（分省计划数）仅在 ``plan_count_map.csv`` 有真值时写入，
  无映射一律留空；清洗环节不再做均值/常数兜底（C 2026-12-13 Issue#12 要求），
  ``plan_count_imputed`` 仅作“该格无真值”的追溯标记。map 中的
  ``plan_count_break`` / ``break_type`` / ``revision_review`` /
  ``plan_count_note`` 随面板透传，供 C/B 区分解析断点、残差复核和来源说明。
- 省级字段：``candidates_total``（高考报名总数，含春季/对口/高职单招）、
  ``candidates_summer``（夏季统一高考/普通高考参考人数）、``batch_line``
  （本科或一段线）按 ``data/real/province_exam_stats.csv`` 回灌，取不到留空、
  不估算；旧 ``province_candidates`` 改名 ``province_segment_count``
  （口径混杂：科类分数段累计/物理类考生数/夏季参考约数），仅存档、禁止入模。
- 追溯列 ``track / source_type / confidence / source_url`` 原样保留，便于
  回溯采集口径，不参与建模。

用法（离线，不依赖 Kafka / MongoDB / pandas）：
    python -m src.collection.build_real_panel
    python -m src.collection.build_real_panel --output data/raw/panel_raw.csv
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

from src.collection import real_anchors
from src.common import config

# 面板建模字段（与 config.RAW_FIELDS 一致，下游 clean / ingest / export 读取）
PANEL_FIELDS = config.RAW_FIELDS
# 追溯列：保留采集口径，不进建模特征
# plan_count_* 来自正式 plan_count_map.csv；其中 note 可包含本地原始表/URL 与断点说明。
TRACE_FIELDS = [
    "track",
    "source_type",
    "confidence",
    "source_url",
    "is_proxy",
    "plan_count_break",
    "break_type",
    "revision_review",
    "plan_count_note",
]
OUTPUT_FIELDS = PANEL_FIELDS + TRACE_FIELDS

REAL_TABLE = config.ROOT_DIR / "data" / "real" / "admission_real_extended.csv"
FEATURE_TABLE = config.ROOT_DIR / "data" / "real" / "school_features.csv"
PLAN_MAP = config.ROOT_DIR / "data" / "real" / "plan_count_map.csv"
PROVINCE_STATS = config.ROOT_DIR / "data" / "real" / "province_exam_stats.csv"

# 锚点校在主表之外，source_type 统一标注为公开渠道锚点
ANCHOR_SOURCE_TYPE = "锚点(公开渠道)"
ANCHOR_CONFIDENCE = "精确"
# 外部验证留出的三所锚点校；其中第三方平台转载的真实投档值用 is_proxy=True 标记
ANCHOR_SCHOOL_IDS = {"S001", "S049", "S050"}


def _to_int(value: str) -> str:
    """空值原样返回；可转整数的去小数，便于下游规整。"""
    if value is None:
        return ""
    value = str(value).strip()
    if value == "" or value.lower() in ("nan", "none", "null"):
        return ""
    try:
        return str(int(round(float(value))))
    except ValueError:
        return value


def load_features() -> dict[str, dict]:
    """读取校别特征台账，按 school_id 索引。"""
    features: dict[str, dict] = {}
    if not FEATURE_TABLE.exists():
        return features
    with open(FEATURE_TABLE, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            sid = row["school_id"].strip()
            features[sid] = {
                "category": row.get("category", "").strip(),
                "school_budget": row.get("school_budget_yi", "").strip(),
                "teacher_count": row.get("teacher_count", "").strip(),
                "student_count": row.get("student_count", "").strip(),
            }
    return features


def load_plan_map() -> dict[tuple[str, str, str], dict[str, str]]:
    """读取分省计划数映射，按 (school_id, province, year) 索引。

    即使 ``plan_count`` 为空，也保留断点/复核/备注列，便于清洗后区分
    “未采集”和“已采集但被标记为解析断点/残差”。
    """
    plan: dict[tuple[str, str, str], dict[str, str]] = {}
    if not PLAN_MAP.exists():
        return plan
    with open(PLAN_MAP, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            key = (
                row["school_id"].strip(),
                row["province"].strip(),
                str(row["year"]).strip(),
            )
            plan[key] = {
                "plan_count": row.get("plan_count", "").strip(),
                "source_url": row.get("source_url", "").strip(),
                "plan_count_break": row.get("plan_count_break", "0").strip() or "0",
                "break_type": row.get("break_type", "none").strip() or "none",
                "revision_review": row.get("revision_review", "none").strip() or "none",
                "plan_count_note": row.get("plan_count_note", "").strip(),
            }
    return plan


def load_province_stats() -> dict[tuple[str, str], dict[str, str]]:
    """读取省级考生数/批次线台账，按 (province, year) 索引；无登记则留空。

    台账列：candidates_total / candidates_summer / batch_line / segment_count，
    其中 segment_count 为旧口径存档值（province_segment_count），不参与建模。
    """
    stats: dict[tuple[str, str], dict[str, str]] = {}
    if not PROVINCE_STATS.exists():
        return stats
    with open(PROVINCE_STATS, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            province = row["province"].strip()
            year = str(row["year"]).strip()
            stats[(province, year)] = {
                "province_segment_count": _to_int(row.get("segment_count", "")),
                "candidates_total": _to_int(row.get("candidates_total", "")),
                "candidates_summer": _to_int(row.get("candidates_summer", "")),
                "batch_line": _to_int(row.get("batch_line", "")),
            }
    return stats


def load_real_table() -> list[dict]:
    """读取真实录取主表，只保留位次非空行。"""
    records: list[dict] = []
    with open(REAL_TABLE, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if not str(row.get("min_rank", "")).strip():
                continue
            records.append(row)
    return records


def anchor_records() -> list[dict]:
    """把 real_anchors 中的三校录取记录转成面板行字典。"""
    out: list[dict] = []
    for rec in real_anchors.REAL_SCHOOL_RECORDS:
        sid = rec["school_id"]
        info = real_anchors.REAL_SCHOOLS.get(sid, {})
        out.append(
            {
                "school_id": sid,
                "school_name": info.get("school_name", ""),
                "category": info.get("category", ""),
                "province": rec["province"],
                "year": str(rec["year"]),
                "track": rec.get("track", ""),
                "min_score": _to_int(rec.get("min_score", "")),
                "min_rank": _to_int(rec.get("min_rank", "")),
                "source_type": rec.get("source_type") or ANCHOR_SOURCE_TYPE,
                "confidence": rec.get("confidence") or ANCHOR_CONFIDENCE,
                "source_url": rec.get("source_url", ""),
            }
        )
    return out


def baseline(province: str, year: int,
             stats: dict[tuple[str, str], dict[str, str]]) -> dict[str, str]:
    """取省级考生数/批次线；台账无登记则全部留空（不估算、不混口径）。"""
    empty = {
        "province_segment_count": "",
        "candidates_total": "",
        "candidates_summer": "",
        "batch_line": "",
    }
    return stats.get((province, str(year)), empty)


def build(records: list[dict], features: dict[str, dict],
          plan_map: dict[tuple[str, str, str], dict[str, str]],
          province_stats: dict[tuple[str, str], dict[str, str]]) -> list[dict]:
    """对齐面板 schema，回填校别特征、计划数与省级基线，按键去重。"""
    rows: list[dict] = []
    seen: set[tuple[str, str, str]] = set()

    def emit(raw: dict) -> None:
        key = (raw["school_id"], raw["province"], str(raw["year"]))
        if key in seen:
            return  # 主表优先，锚点 / 重复键不覆盖
        seen.add(key)

        feat = features.get(raw["school_id"], {})
        base = baseline(raw["province"], int(raw["year"]), province_stats)
        plan_info = plan_map.get(key, {})

        row = {
            "school_id": raw["school_id"],
            "school_name": raw.get("school_name", ""),
            "province": raw["province"],
            "year": _to_int(raw["year"]),
            "min_rank": _to_int(raw.get("min_rank", "")),
            "min_score": _to_int(raw.get("min_score", "")),
            "avg_score": "",
            "avg_rank": "",
            "plan_count": plan_info.get("plan_count", ""),  # 无映射留空；清洗不再插补
            "province_segment_count": base["province_segment_count"],
            "candidates_total": base["candidates_total"],
            "candidates_summer": base["candidates_summer"],
            "batch_line": base["batch_line"],
            "school_budget": feat.get("school_budget", ""),
            "teacher_count": _to_int(feat.get("teacher_count", "")),
            "student_count": _to_int(feat.get("student_count", "")),
            # 院校层次以校别特征台账为权威来源；台账缺失时才回退录取主表/锚点。
            "category": feat.get("category") or raw.get("category", ""),
            # 追溯列
            "track": raw.get("track", ""),
            "source_type": raw.get("source_type", ""),
            "confidence": raw.get("confidence", ""),
            "source_url": raw.get("source_url", ""),
            # 仅外部留出三校中、由第三方平台转载的真实投档锚点标 True；
            # 主表自身的第三方采集来源（掌上高考等）不标，避免与"外部代理"混淆。
            "is_proxy": (
                "True"
                if raw["school_id"] in ANCHOR_SCHOOL_IDS
                and "第三方" in (raw.get("source_type") or "")
                else "False"
            ),
            # 计划数审计列：无 map 行给默认值，保证 clean/export 列稳定。
            "plan_count_break": plan_info.get("plan_count_break", "0"),
            "break_type": plan_info.get("break_type", "none"),
            "revision_review": plan_info.get("revision_review", "none"),
            "plan_count_note": plan_info.get("plan_count_note", ""),
        }
        rows.append(row)

    # 1) 真实主表（优先）
    for raw in records:
        emit(raw)
    # 2) 锚点校补充（主表未覆盖 S001 / S049 / S050）
    for raw in anchor_records():
        emit(raw)

    return rows


def write_panel(rows: list[dict], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="真实台账回灌面板")
    parser.add_argument(
        "--output",
        default=str(config.DATA_RAW_DIR / "panel_raw.csv"),
        help="输出面板 CSV 路径",
    )
    args = parser.parse_args()

    config.ensure_data_dirs()
    features = load_features()
    plan_map = load_plan_map()
    province_stats = load_province_stats()
    records = load_real_table()
    rows = build(records, features, plan_map, province_stats)

    out_path = Path(args.output)
    write_panel(rows, out_path)

    n_schools = len({r["school_id"] for r in rows})
    anchor_schools = ANCHOR_SCHOOL_IDS
    n_anchors = sum(1 for r in rows if r["school_id"] in anchor_schools)
    n_proxy = sum(1 for r in rows if r.get("is_proxy") == "True")
    n_missing_rank = sum(1 for r in rows if not r["min_rank"])
    print(f"[build_real_panel] 面板记录: {len(rows)} 条  院校: {n_schools} 所")
    print(f"[build_real_panel] 锚点校记录: {n_anchors} 条（外部验证留出，不参与训练；"
          f"其中第三方代理 {n_proxy} 条）")
    print(f"[build_real_panel] 位次缺失行: {n_missing_rank} 条（清洗环节剔除）")
    n_plan = sum(1 for r in rows if r["plan_count"])
    print(f"[build_real_panel] 计划数有值行: {n_plan} 条（其余留空，清洗不插补）")
    print(f"[build_real_panel] 特征台账覆盖校数: {len(features)}")
    print(f"[build_real_panel] 输出: {out_path}")


if __name__ == "__main__":
    main()

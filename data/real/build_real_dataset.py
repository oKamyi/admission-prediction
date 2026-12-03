"""导出「仅真实数据」数据集。

只读取两个来源，不修改任何既有文件：
  1. src/collection/real_anchors.py —— 真实数据登记册（唯一事实来源）
  2. data/processed/panel_clean.csv —— 仅用于逐条核对面板中的取值与登记册一致

产出（均在本目录）：
  admission_real.csv         院校级真实录取记录（59 条）
  province_baseline_real.csv 省级真实基线（2024 年 10 省）

用法：python -m data.real.build_real_dataset  或  python data/real/build_real_dataset.py
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.collection import real_anchors as ra  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent

# batch_line 口径：各省入库线并非同一种线，必须随数据一起带出，否则跨省不可比
BATCH_LINE_SCOPE = {
    "广东": "本科批",
    "山东": "普通类一段线",
    "河南": "本科二批（一本线 511 未入库）",
    "四川": "本科二批（一本线 539 未入库）",
    "湖南": "本科批",
    "湖北": "本科批",
    "江苏": "本科批",
    "浙江": "普通类第一段（二段线 269 未入库）",
    "河北": "本科批",
    "安徽": "本科批",
}


def school_meta() -> dict[str, dict]:
    return {sid: dict(v) for sid, v in ra.REAL_SCHOOLS.items()}


def write_admission_real() -> int:
    meta = school_meta()
    rows = []
    for r in ra.REAL_SCHOOL_RECORDS:
        m = meta[r["school_id"]]
        rows.append(
            {
                "school_id": r["school_id"],
                "school_name": m["school_name"],
                "category": m["category"],
                "province": r["province"],
                "year": r["year"],
                "track": r["track"],
                "min_score": r["min_score"],
                "min_rank": r["min_rank"],
                "source": r["source"],
                "source_url": r["source_url"],
            }
        )
    rows.sort(key=lambda x: (x["school_id"], x["year"], x["province"]))
    path = OUT_DIR / "admission_real.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def write_province_baseline() -> int:
    rows = []
    for (province, year), v in ra.REAL_PROVINCE_BASELINES.items():
        rows.append(
            {
                "province": province,
                "year": year,
                "track": v["track"],
                "batch_line": v["batch_line"],
                "batch_line_scope": BATCH_LINE_SCOPE.get(province, ""),
                "province_candidates": v["province_candidates"],
                "source": v["source"],
                "source_url": v["source_url"],
            }
        )
    rows.sort(key=lambda x: (x["year"], x["province"]))
    path = OUT_DIR / "province_baseline_real.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def crosscheck() -> list[str]:
    """与面板底表逐条比对，确认导出值与仓库现有数据一致。"""
    import pandas as pd

    src = ROOT / "data" / "processed" / "panel_clean.csv"
    if not src.exists():
        return ["未找到 panel_clean.csv，跳过核对"]
    df = pd.read_csv(src).set_index(["school_id", "province", "year"])
    problems = []
    for r in ra.REAL_SCHOOL_RECORDS:
        k = (r["school_id"], r["province"], r["year"])
        if k not in df.index:
            problems.append(f"面板缺行：{k}")
            continue
        got = df.loc[k]
        if int(got["min_rank"]) != r["min_rank"] or int(got["min_score"]) != r["min_score"]:
            problems.append(f"取值不一致：{k} 面板={int(got['min_score'])}/{int(got['min_rank'])} 登记={r['min_score']}/{r['min_rank']}")
    for (province, year), v in ra.REAL_PROVINCE_BASELINES.items():
        sub = df.reset_index()
        sub = sub[(sub["province"] == province) & (sub["year"] == year)]
        if sub.empty:
            problems.append(f"面板缺省：{province}{year}")
            continue
        if set(sub["batch_line"].unique()) != {v["batch_line"]}:
            problems.append(f"batch_line 不一致：{province}{year}")
        if set(sub["province_candidates"].unique()) != {v["province_candidates"]}:
            problems.append(f"province_candidates 不一致：{province}{year}")
    return problems


if __name__ == "__main__":
    n1 = write_admission_real()
    n2 = write_province_baseline()
    print(f"admission_real.csv: {n1} 行")
    print(f"province_baseline_real.csv: {n2} 行")
    issues = crosscheck()
    print("与 panel_clean.csv 核对:", "全部一致" if not issues else issues)
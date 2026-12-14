#!/usr/bin/env python3
"""Add reproducible revision/break markers to A-rebuild detail CSVs.

C in Issue#12 asked for a plan_count break/revision marker so differential
models do not treat the Guangdong 2023 parser correction as a real enrollment
change. This script only annotates local audit CSVs; it does not upsert
plan_count_map.csv or panel_clean.csv.
"""
from __future__ import annotations

import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILES = [
    ROOT / "data/real/plan_count_diff_370.csv",
    ROOT / "data/real/plan_count_rebuild_A.csv",
]

NEW_FIELDS = [
    "plan_count_break",
    "break_type",
    "break_note",
    "revision_review",
]


def num(value: str):
    value = (value or "").strip()
    if value == "":
        return None
    try:
        return int(float(value))
    except ValueError:
        return None


def annotate(row: dict) -> dict:
    province = row.get("province", "")
    year = row.get("year", "")
    old = num(row.get("old_map"))
    a = num(row.get("plan_A"))
    b_like = num(row.get("plan_B_like"))
    b_minus_old = num(row.get("delta_Blike_minus_old"))
    in_panel = row.get("in_panel_observed", "1")

    row["plan_count_break"] = "0"
    row["break_type"] = "none"
    row["break_note"] = ""
    row["revision_review"] = "none"

    # Confirmed structural parser break: GD 2023 PDF concatenated history/art/
    # sport segments after the physics table. Only physics undergraduate rows
    # are valid for the panel.
    if province == "广东" and year == "2023" and old is not None and a is not None:
        row["plan_count_break"] = "1"
        row["break_type"] = "gd2023_physics_segment_contamination"
        row["break_note"] = (
            "旧解析把物理本科段后拼接的历史/艺术/体育等投档段计入；"
            f"按物理本科段重算，old={old} -> A={a}，"
            f"delta={a-old:+d}。该变化是解析错误修正，不是真实招生计划变动。"
        )
        row["revision_review"] = "confirmed_parser_correction"
        return row

    # Zhejiang: A equals old for the observed 370 keys. B-like differences are
    # caused by the old keyword exclusion rule, not a mixed-batch parser break.
    if province == "浙江" and a is not None and old is not None and a == old:
        if b_minus_old not in (None, 0):
            row["revision_review"] = (
                "zhejiang_keyword_rule_only_A_equals_old; "
                "普通平行志愿表未见专项行，若专项在单独批次表需另采"
            )
        return row

    # Remaining B-like vs old differences are old-map collection/parser
    # residuals. They are not labeled as structural breaks unless source audit
    # confirms mixed segments or another batch contamination.
    if b_minus_old not in (None, 0):
        row["revision_review"] = (
            "old_map_vs_current_official_reparse_residual; "
            "需按原始投档表/来源URL复核，暂不标记为结构性断点"
        )
        if in_panel == "0":
            row["revision_review"] += "; 该键不在370训练真值内"

    return row


def main() -> None:
    for path in FILES:
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            fields = list(reader.fieldnames or [])
            rows = list(reader)

        for field in NEW_FIELDS:
            if field not in fields:
                fields.append(field)

        counts = {"break": 0, "review": 0, "zhejiang": 0}
        for row in rows:
            annotate(row)
            if row["plan_count_break"] == "1":
                counts["break"] += 1
            if row["revision_review"] not in ("none", ""):
                counts["review"] += 1
            if row["revision_review"].startswith("zhejiang"):
                counts["zhejiang"] += 1

        with path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)

        print(f"{path.name}: {len(rows)} rows; break={counts['break']}; "
              f"review={counts['review']}; zhejiang_keyword_only={counts['zhejiang']}")


if __name__ == "__main__":
    main()

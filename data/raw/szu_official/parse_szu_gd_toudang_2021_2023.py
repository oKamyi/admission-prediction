#!/usr/bin/env python3
"""Parse SZU Guangdong physics undergraduate groups from 2021/2023 PDFs.

The 2021 file is a third-party mirror of the Guangdong Education Examinations
Authority document. The 2023 file is the local official PDF already used by
the 370-key rebuild. This script only writes an audit CSV; it does not update
plan_count_map.csv.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "data/raw/szu_official/szu_gd_2021_2023_toudang_groups.csv"

SOURCES = {
    2021: {
        "file": ROOT / "data/raw/gd/gd_2021_wuli_mirror_szpu.pdf",
        "url": "https://zhaosheng.szpu.edu.cn/__local/B/C7/7B/7946164B07A7814BDDF41116E15_2F352F74_7798BB.pdf",
        "source_type": "第三方镜像（深圳职业技术大学招生网转载广东省教育考试院原件）",
        "confidence": "中高（PDF表头/页码/计划数与深大官方新闻、学校计划页专项合计一致；非考试院域名）",
    },
    2023: {
        "file": ROOT / "data/raw/gd/gd_2023_wuli.pdf",
        "url": "https://eea.gd.gov.cn/news/content/post_4221647.html#attachment",
        "source_type": "官方（广东省教育考试院本科批次投档情况；本地PDF，官方新闻页含zip附件）",
        "confidence": "高",
    },
}

PATTERN = re.compile(
    r"10590\s*\n\s*(深圳大学(?:\([^)]*\))?)\s*\n\s*"
    r"(\d{3})\s*\n\s*(\d+)\s*\n\s*(\d+)\s*\n\s*([^\n]+)\n\s*([^\n]+)"
)


def parse_year(year: int):
    meta = SOURCES[year]
    doc = fitz.open(meta["file"])
    section = None
    rows = []

    for page_no, page in enumerate(doc, start=1):
        text = page.get_text("text")
        first_lines = "\n".join(text.splitlines()[:4])
        if "本科普通类（物理）" in first_lines or "本科普通类(物理)" in first_lines:
            section = "physics"
        elif "本科普通类（历史）" in first_lines or "本科普通类(历史)" in first_lines:
            section = "history"

        if section != "physics":
            continue

        for m in PATTERN.finditer(text):
            name_raw, group, plan, filed, score, rank = m.groups()
            name_raw = name_raw.strip()
            group_i = int(group)

            if "地方专项" in name_raw:
                category = "local_special_excluded"
                included = "0"
                basis = "PDF院校名称后缀含“地方专项”"
            elif year == 2021 and 260 <= group_i <= 272:
                # The 2021 extraction omits the suffix, but these groups sum to
                # 165 and match SZU's official local-special physics total.
                category = "local_special_excluded"
                included = "0"
                basis = "2021 PDF未保留名称后缀；专业组260-272合计165，与深大招生网地方专项物理165一致"
            else:
                category = "ordinary_physics_including_sino_foreign"
                included = "1"
                basis = "物理本科普通批；中外合作按A口径保留"

            rows.append({
                "year": year,
                "page": page_no,
                "school_code": "10590",
                "school_name_raw": name_raw,
                "group_code": group,
                "plan_count": int(plan),
                "filed_count": int(filed),
                "min_score": score.strip(),
                "min_rank": rank.strip(),
                "category": category,
                "included_in_A": included,
                "classification_basis": basis,
                "source_file": str(meta["file"].relative_to(ROOT)),
                "source_url": meta["url"],
                "source_type": meta["source_type"],
                "confidence": meta["confidence"],
            })

    # PDF page breaks can theoretically repeat a group header; keep first.
    deduped = {}
    for row in rows:
        deduped.setdefault((row["year"], row["page"], row["group_code"]), row)
    return list(deduped.values())


def main():
    all_rows = []
    for year in (2021, 2023):
        rows = parse_year(year)
        all_rows.extend(rows)
        ordinary = sum(int(r["plan_count"]) for r in rows if r["included_in_A"] == "1")
        special = sum(int(r["plan_count"]) for r in rows if r["category"] == "local_special_excluded")
        print(f"{year}: groups={len(rows)} ordinary_A={ordinary} special={special} raw={ordinary+special}")

    fields = list(all_rows[0].keys())
    with OUT.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(all_rows)
    print(f"wrote {OUT.relative_to(ROOT)} ({len(all_rows)} rows)")


if __name__ == "__main__":
    main()

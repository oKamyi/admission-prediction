# -*- coding: utf-8 -*-
"""
把山东考试院 2025 常规批第1次志愿投档表 audit 回填主表。
判重键 school_id + province + year；已存在则更新最低位次与来源，原第三方最低分保留(表内无分)。
山东表仅含最低位次、无最低分；新增校 min_score 留空。avg_score/avg_rank 留空。

用法：
    python3 src/collection/backfill_sd_2025.py            # dry-run
    python3 src/collection/backfill_sd_2025.py --apply
"""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / "data/real/admission_real_extended.csv"
AUDIT = ROOT / "data/real/_audit/shandong_2025_exam_audit.csv"

XLS_URL = "https://cdn.sdzk.cn/Floadup/file/20250719/6388855130412530367357143.xls"
PROVINCE = "山东"
YEAR = 2025
TRACK = "综合改革"

FIELDS = ["school_id", "school_name", "category", "province", "year", "track",
          "min_score", "min_rank", "avg_score", "avg_rank", "source_type",
          "confidence", "method", "source_url"]

METHOD = ("2025截面，山东省教育招生考试院普通类常规批第1次志愿投档表；表内仅最低位次、无最低分；"
          "中外合作/校企合作/异地校区已排除；多专业组取普通类位次最大组")


def main():
    apply = "--apply" in sys.argv
    rows = list(csv.DictReader(open(MAIN, encoding="utf-8")))
    meta = {r["school_id"]: (r["school_name"], r["category"]) for r in rows}
    audit = [r for r in csv.DictReader(open(AUDIT, encoding="utf-8")) if r["max_rank"]]
    index = {(r["school_id"], r["province"], r["year"]): i for i, r in enumerate(rows)}

    added, updated = [], []
    for a in audit:
        sid = a["sid"]
        name, category = meta.get(sid, (a["school"], ""))
        key = (sid, PROVINCE, str(YEAR))
        rank = a["max_rank"]
        if key in index:
            old = rows[index[key]]
            score = old["min_score"] or ""  # 保留原第三方分数(官方表无分)
            new_row = {**old, "school_name": name, "category": category,
                       "track": TRACK, "min_score": score, "min_rank": rank,
                       "source_type": "官方(省考试院)", "confidence": "精确",
                       "method": METHOD, "source_url": XLS_URL}
            updated.append((sid, name, old["min_score"], old["min_rank"], score, rank))
            if apply:
                rows[index[key]] = new_row
        else:
            new_row = {
                "school_id": sid, "school_name": name, "category": category,
                "province": PROVINCE, "year": str(YEAR), "track": TRACK,
                "min_score": "", "min_rank": rank,
                "avg_score": "", "avg_rank": "",
                "source_type": "官方(省考试院)", "confidence": "精确",
                "method": METHOD, "source_url": XLS_URL,
            }
            added.append((sid, name, rank))
            if apply:
                rows.append(new_row)

    print(f"新增 {len(added)} 条，更新 {len(updated)} 条")
    print("=" * 70)
    for sid, name, rk in added:
        print(f"[新增] {sid} {name:<14} 分空/位次{rk}")
    for sid, name, osc, ork, nsc, nrk in updated:
        flag = "一致" if ork == nrk else "更新"
        print(f"[{flag}] {sid} {name:<14} {osc}/{ork} -> {nsc}/{nrk}")

    if apply:
        with open(MAIN, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            w.writerows(rows)
        print("=" * 70)
        print(f"已写回主表，共 {len(rows)} 条")
    else:
        print("=" * 70)
        print("dry-run，未写主表；加 --apply 执行")


if __name__ == "__main__":
    main()

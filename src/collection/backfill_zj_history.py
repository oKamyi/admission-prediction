# -*- coding: utf-8 -*-
"""
把浙江考试院平行投档 PDF 历史年（2023/2024）解析结果（audit 明细）回填主表。

口径：
- 指定截面、浙江省、综合改革；取一段院校级最低（位次最大专业）。
- avg_score/avg_rank 留空：PDF 只有分专业平均分，无全校平均分，不冒充。
- 来源标“官方(省考试院)/精确”，附考试院 PDF 链接。
- 判重键 school_id + province + year；已存在则更新最低分/位次与来源。

用法：
    python3 src/collection/backfill_zj_history.py 2023
    python3 src/collection/backfill_zj_history.py 2024 --apply
"""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / "data/real/admission_real_extended.csv"

PDF_URL = {
    "2022": "https://www.zjzs.net/art/2022/7/19/art_45_7186.html",
    "2023": "https://www.zjzs.net/attach/0/8598b2f0dc0b491db72ae3715d7d6d6c.pdf",
    "2024": "https://www.zjzs.net/attach/0/295dcf296207484b8dfa397615f38bf8.pdf",
    "2025": "https://www.zjzs.net/attach/0/31bcbe901d224ebc9505f2d1c9e9a578.pdf",
    "2026": "https://www.zjzs.net/art/2026/7/21/art_155_12551.html",
}
PROVINCE = "浙江"
TRACK = "综合改革"

FIELDS = ["school_id", "school_name", "category", "province", "year", "track",
          "min_score", "min_rank", "avg_score", "avg_rank", "source_type",
          "confidence", "method", "source_url"]


def main():
    year = sys.argv[1] if len(sys.argv) > 1 else ""
    apply = "--apply" in sys.argv
    if year not in PDF_URL:
        sys.exit(f"未知年份 {year}，可选 {list(PDF_URL)}")
    audit_path = ROOT / f"data/real/_audit/zhejiang_{year}_exam_audit.csv"

    rows = list(csv.DictReader(open(MAIN, encoding="utf-8")))
    meta = {r["school_id"]: (r["school_name"], r["category"]) for r in rows}
    audit = [r for r in csv.DictReader(open(audit_path, encoding="utf-8")) if r["min_rank"]]
    index = {(r["school_id"], r["province"], r["year"]): i for i, r in enumerate(rows)}

    method = (f"{year}截面，浙江省教育考试院普通类平行投档一段院校级最低（普通批主科类）；"
              "中外合作/定向/专项/独立学院/异地校区已排除；取一段位次最大专业")

    added, updated = [], []
    for a in audit:
        sid = a["sid"]
        name, category = meta.get(sid, (a["school"], ""))
        key = (sid, PROVINCE, year)
        new_row = {
            "school_id": sid, "school_name": name, "category": category,
            "province": PROVINCE, "year": year, "track": TRACK,
            "min_score": a["min_score"], "min_rank": a["min_rank"],
            "avg_score": "", "avg_rank": "",
            "source_type": "官方(省考试院)", "confidence": "精确",
            "method": method, "source_url": PDF_URL[year],
        }
        if key in index:
            old = rows[index[key]]
            updated.append((sid, name, old["min_score"], old["min_rank"],
                            new_row["min_score"], new_row["min_rank"]))
            if apply:
                rows[index[key]] = new_row
        else:
            added.append((sid, name, new_row["min_score"], new_row["min_rank"]))
            if apply:
                rows.append(new_row)

    print(f"[{year}] 新增 {len(added)} 条，更新 {len(updated)} 条")
    print("=" * 70)
    for sid, name, sc, rk in added:
        print(f"[新增] {sid} {name:<16} {sc}/{rk}")
    for sid, name, osc, ork, nsc, nrk in updated:
        flag = "一致" if (osc == nsc and ork == nrk) else "更新"
        print(f"[{flag}] {sid} {name:<16} {osc}/{ork} -> {nsc}/{nrk}")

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

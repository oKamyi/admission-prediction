# -*- coding: utf-8 -*-
"""
把浙江考试院 2025 平行投档 PDF 解析结果（audit 明细）回填主表。

口径：
- 仅 2025 截面、浙江省、综合改革；取一段院校级最低（位次最大专业）。
- avg_score/avg_rank 本轮留空：PDF 只有分专业平均分，无全校平均分，不冒充。
- 来源标“官方(省考试院)/精确”，附考试院 PDF 链接。
- 判重键 school_id + province + year；已存在则更新最低分/位次与来源。

用法：
    python3 src/collection/backfill_zj_2025.py            # dry-run，只看 diff
    python3 src/collection/backfill_zj_2025.py --apply    # 写回主表
"""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / "data/real/admission_real_extended.csv"
AUDIT = ROOT / "data/real/_audit/zhejiang_2025_exam_audit.csv"

PDF_URL = "https://www.zjzs.net/attach/0/31bcbe901d224ebc9505f2d1c9e9a578.pdf"
PROVINCE = "浙江"
YEAR = 2025
TRACK = "综合改革"

FIELDS = ["school_id", "school_name", "category", "province", "year", "track",
          "min_score", "min_rank", "avg_score", "avg_rank", "source_type",
          "confidence", "method", "source_url"]

METHOD = ("2025截面，浙江省教育考试院普通类平行投档一段院校级最低（普通批主科类）；"
          "中外合作/定向/专项/独立学院/异地校区已排除；取一段位次最大专业")


def load_main():
    rows = list(csv.DictReader(open(MAIN, encoding="utf-8")))
    meta = {}  # sid -> (name, category)
    for r in rows:
        meta.setdefault(r["school_id"], (r["school_name"], r["category"]))
    return rows, meta


def load_audit():
    out = []
    for r in csv.DictReader(open(AUDIT, encoding="utf-8")):
        if r["min_rank"]:
            out.append(r)
    return out


def main():
    apply = "--apply" in sys.argv
    rows, meta = load_main()
    audit = load_audit()
    index = {(r["school_id"], r["province"], r["year"]): i for i, r in enumerate(rows)}

    added, updated = [], []
    for a in audit:
        sid = a["sid"]
        name, category = meta.get(sid, (a["school"], ""))
        key = (sid, PROVINCE, str(YEAR))
        new_row = {
            "school_id": sid, "school_name": name, "category": category,
            "province": PROVINCE, "year": str(YEAR), "track": TRACK,
            "min_score": a["min_score"], "min_rank": a["min_rank"],
            "avg_score": "", "avg_rank": "",
            "source_type": "官方(省考试院)", "confidence": "精确",
            "method": METHOD, "source_url": PDF_URL,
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

    print(f"新增 {len(added)} 条，更新 {len(updated)} 条")
    print("=" * 70)
    for sid, name, sc, rk in added:
        print(f"[新增] {sid} {name:<12} {sc}/{rk}")
    for sid, name, osc, ork, nsc, nrk in updated:
        flag = "一致" if (osc == nsc and ork == nrk) else "更新"
        print(f"[{flag}] {sid} {name:<12} {osc}/{ork} -> {nsc}/{nrk}")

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

# -*- coding: utf-8 -*-
"""
把广东考试院 2025 本科普通类(物理)投档表 audit 回填主表。
判重键 school_id + province + year；已存在则更新最低分/位次与来源。
avg_score/avg_rank 留空（考试院表为专业组口径，无全校平均分）。

用法：
    python3 src/collection/backfill_gd_2025.py            # dry-run
    python3 src/collection/backfill_gd_2025.py --apply
"""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / "data/real/admission_real_extended.csv"
AUDIT = ROOT / "data/real/_audit/guangdong_2025_exam_audit.csv"

PDF_URL = "https://eea.gd.gov.cn/attachment/0/585/585886/4746781.pdf"
PROVINCE = "广东"
YEAR = 2025
TRACK = "物理类"

FIELDS = ["school_id", "school_name", "category", "province", "year", "track",
          "min_score", "min_rank", "avg_score", "avg_rank", "source_type",
          "confidence", "method", "source_url"]

METHOD = ("2025截面，广东省教育考试院本科普通类(物理)院校专业组投档最低；"
          "中外合作/联合培养/国际班/专项/定向/异地校区已排除；多专业组取普通类排位最大组")


def main():
    apply = "--apply" in sys.argv
    rows = list(csv.DictReader(open(MAIN, encoding="utf-8")))
    meta = {r["school_id"]: (r["school_name"], r["category"]) for r in rows}
    audit = [r for r in csv.DictReader(open(AUDIT, encoding="utf-8")) if r["min_rank"]]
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

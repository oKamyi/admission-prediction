# -*- coding: utf-8 -*-
"""
把安徽 2026 物理科目组合本科批投档表（扫描长图 Windows 端 RapidOCR + 裁切放大读图复核）
audit 回填主表。判重键 school_id + province + year；已存在则更新最低分/位次与来源。
avg_score/avg_rank 留空（考试院表为专业组口径，无全校平均分）。

用法：
    python3 src/collection/backfill_ah_2026.py            # dry-run
    python3 src/collection/backfill_ah_2026.py --apply
"""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / "data/real/admission_real_extended.csv"
AUDIT = ROOT / "data/real/_audit/anhui_2026_exam_audit.csv"

PAGE_URL = "https://jyt.ah.gov.cn/public/7071/40796643.html"
PROVINCE = "安徽"
YEAR = 2026
TRACK = "物理类"

FIELDS = ["school_id", "school_name", "category", "province", "year", "track",
          "min_score", "min_rank", "avg_score", "avg_rank", "source_type",
          "confidence", "method", "source_url"]

METHOD = ("2026截面，安徽省教育招生考试院物理科目组合本科批院校专业组投档最低；"
          "中外合作/独立学院/异地校区/专项定向已排除；多专业组取普通类位次最大组；"
          "扫描长图经 Windows 端 RapidOCR 识别，文本层数字经裁切放大读图复核")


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
            "method": METHOD, "source_url": PAGE_URL,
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

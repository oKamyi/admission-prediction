# -*- coding: utf-8 -*-
"""
2022 截面第三方聚合位次回填（P2）。

背景：豫/鄂/湘/川/苏/冀官方汇总表无位次列，四川不公开汇总表；该批记录的
最低位次取自第三方聚合（掌上高考），最低分经校招生网 2022 普通一本/普通批
表旁证一致。统一标 source_type=第三方(掌上高考)、confidence=较高。

口径：普通批主科类普通类最低；国家/地方/高校专项、中外合作、民族班、定向、
医护/单列专业、历史/文史类、异地校区已排除；存疑单列组不臆断、留空。

判重键 school_id + province + year；已存在则不覆盖（先 dry-run 核对）。
avg_score/avg_rank 留空。

用法：
    python3 src/collection/backfill_thirdparty_2022.py            # dry-run
    python3 src/collection/backfill_thirdparty_2022.py --apply
"""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / "data/real/admission_real_extended.csv"
AUDIT = ROOT / "data/real/_audit/thirdparty_2022_pending.csv"
YEAR = "2022"

FIELDS = ["school_id", "school_name", "category", "province", "year", "track",
          "min_score", "min_rank", "avg_score", "avg_rank", "source_type",
          "confidence", "method", "source_url"]

METHOD = ("2022截面，第三方聚合(掌上高考)口径普通批主科类普通类最低；"
          "最低分经校招生网2022普通一本/普通批表旁证一致；"
          "专项/中外合作/民族班/定向/医护及单列专业/历史类已排除；位次取自第三方，"
          "与官方精确值分组使用，不同权混训")


def main():
    apply = "--apply" in sys.argv
    rows = list(csv.DictReader(open(MAIN, encoding="utf-8")))
    meta = {r["school_id"]: (r["school_name"], r["category"]) for r in rows}
    audit = [r for r in csv.DictReader(open(AUDIT, encoding="utf-8")) if r["min_rank"]]
    index = {(r["school_id"], r["province"], r["year"]): i for i, r in enumerate(rows)}

    added, updated, skipped = [], [], []
    for a in audit:
        sid = a["sid"]
        name, category = meta.get(sid, (a["school"], ""))
        key = (sid, a["province"], YEAR)
        new_row = {
            "school_id": sid, "school_name": name, "category": category,
            "province": a["province"], "year": YEAR, "track": a["track"],
            "min_score": a["min_score"], "min_rank": a["min_rank"],
            "avg_score": "", "avg_rank": "",
            "source_type": "第三方(掌上高考)", "confidence": "较高",
            "method": METHOD, "source_url": a["source_url"],
        }
        if key in index:
            old = rows[index[key]]
            skipped.append((sid, name, a["province"], old["min_score"], old["min_rank"]))
            continue
        added.append((sid, name, a["province"], a["track"], a["min_score"], a["min_rank"]))
        if apply:
            rows.append(new_row)

    print(f"新增 {len(added)} 条，已存在跳过 {len(skipped)} 条，更新 {len(updated)} 条")
    print("=" * 70)
    for sid, name, prov, trk, sc, rk in added:
        print(f"[新增] {sid} {name:<16} {prov} {trk} {sc}/{rk}")
    for sid, name, prov, osc, ork in skipped:
        print(f"[跳过] {sid} {name:<16} {prov} 已有 {osc}/{ork}")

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

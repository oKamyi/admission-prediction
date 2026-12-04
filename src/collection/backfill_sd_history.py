# -*- coding: utf-8 -*-
"""
把山东考试院普通类常规批第1次志愿投档表历史年（2023/2024）解析结果（audit）回填主表。

口径：
- 指定截面、山东省、综合改革；表内仅位次无最低分，min_score 留空（已有第三方分数保留展示）。
- 取普通类专业组位次最大值（最差录取位次）作为该校最低位次。
- avg_score/avg_rank 留空；来源标“官方(省考试院)/精确”，附考试院 xls 链接。
- 判重键 school_id + province + year；已存在则更新位次与来源，分数不覆盖。

用法：
    python3 src/collection/backfill_sd_history.py 2023
    python3 src/collection/backfill_sd_history.py 2024 --apply
"""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / "data/real/admission_real_extended.csv"

XLS_URL = {
    "2022": "https://www.sdzk.cn/Floadup/file/20220720/6379394386491280723406560.xls",
    "2023": "https://www.sdzk.cn/Floadup/file/20230719/6382538122655052185031609.xls",
    "2024": "https://www.sdzk.cn/Floadup/file/20240719/6385700532268895241675882.xls",
    "2026": "https://www.sdzk.cn/Floadup/file/20260719/6392007688153010366643145.xls",
}
PROVINCE = "山东"
TRACK = "综合改革"

FIELDS = ["school_id", "school_name", "category", "province", "year", "track",
          "min_score", "min_rank", "avg_score", "avg_rank", "source_type",
          "confidence", "method", "source_url"]


def main():
    year = sys.argv[1] if len(sys.argv) > 1 else ""
    apply = "--apply" in sys.argv
    if year not in XLS_URL:
        sys.exit(f"未知年份 {year}，可选 {list(XLS_URL)}")
    audit_path = ROOT / f"data/real/_audit/shandong_{year}_exam_audit.csv"

    rows = list(csv.DictReader(open(MAIN, encoding="utf-8")))
    meta = {r["school_id"]: (r["school_name"], r["category"]) for r in rows}
    audit = [r for r in csv.DictReader(open(audit_path, encoding="utf-8")) if r["max_rank"]]
    index = {(r["school_id"], r["province"], r["year"]): i for i, r in enumerate(rows)}

    method = (f"{year}截面，山东省教育招生考试院普通类常规批第1次志愿投档情况表；"
              "表内仅最低位次无最低分；中外合作/校企合作/联培/定向/专项/预科/异地校区已排除；"
              "取普通类位次最大专业组作为最低位次")

    added, updated = [], []
    for a in audit:
        sid = a["sid"]
        name, category = meta.get(sid, (a["school"], ""))
        rank = a["max_rank"]  # 最差位次
        key = (sid, PROVINCE, year)
        if key in index:
            old = rows[index[key]]
            kept_score = old["min_score"]  # 官方表无分，保留既有展示分
            new_row = {
                "school_id": sid, "school_name": name, "category": category,
                "province": PROVINCE, "year": year, "track": TRACK,
                "min_score": kept_score, "min_rank": rank,
                "avg_score": "", "avg_rank": "",
                "source_type": "官方(省考试院)", "confidence": "精确",
                "method": method, "source_url": XLS_URL[year],
            }
            updated.append((sid, name, old["min_score"], old["min_rank"],
                            kept_score, rank))
            if apply:
                rows[index[key]] = new_row
        else:
            added.append((sid, name, rank))
            if apply:
                rows.append({
                    "school_id": sid, "school_name": name, "category": category,
                    "province": PROVINCE, "year": year, "track": TRACK,
                    "min_score": "", "min_rank": rank,
                    "avg_score": "", "avg_rank": "",
                    "source_type": "官方(省考试院)", "confidence": "精确",
                    "method": method, "source_url": XLS_URL[year],
                })

    print(f"[{year}] 新增 {len(added)} 条，更新 {len(updated)} 条")
    print("=" * 70)
    for sid, name, rk in added:
        print(f"[新增] {sid} {name:<16} 位次 {rk}")
    for sid, name, osc, ork, nsc, nrk in updated:
        flag = "一致" if ork == nrk else "更新"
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

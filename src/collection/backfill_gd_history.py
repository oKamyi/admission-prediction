# -*- coding: utf-8 -*-
"""
把广东考试院本科普通类(物理)投档表历史年（2023/2024）解析结果（audit）回填主表。

口径：
- 指定截面、广东、物理类；专业组投档，取普通类普通组排位最大的院校级最低。
- avg_score/avg_rank 留空（专业组口径，无全校平均分）。
- 来源标“官方(省考试院)/精确”；历史年表经高校招生网/教育在线镜像转载，source_url 记镜像 PDF。
- 判重键 school_id + province + year；已存在则更新最低分/位次与来源。

用法：
    python3 src/collection/backfill_gd_history.py 2023
    python3 src/collection/backfill_gd_history.py 2024 --apply
"""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / "data/real/admission_real_extended.csv"

PDF_URL = {
    "2022": "https://eea.gd.gov.cn/attachment/0/494/494060/3975482.pdf",
    "2023": "https://zhaosheng.szpu.edu.cn/__local/C/68/48/E4C7D8A1169233D9064D51CDDE1_DD20B26D_1106F9.pdf",
    "2024": "https://www.eol.cn/m/gaokao/202407/W020240722410276031468.pdf",
    "2025": "https://eea.gd.gov.cn/attachment/0/585/585886/4746781.pdf",
    "2026": "https://eea.gd.gov.cn/attachment/0/620/620025/4926622.pdf",
}
PROVINCE = "广东"
TRACK = "物理类"

FIELDS = ["school_id", "school_name", "category", "province", "year", "track",
          "min_score", "min_rank", "avg_score", "avg_rank", "source_type",
          "confidence", "method", "source_url"]


def main():
    year = sys.argv[1] if len(sys.argv) > 1 else ""
    apply = "--apply" in sys.argv
    if year not in PDF_URL:
        sys.exit(f"未知年份 {year}，可选 {list(PDF_URL)}")
    audit_path = ROOT / f"data/real/_audit/guangdong_{year}_exam_audit.csv"

    rows = list(csv.DictReader(open(MAIN, encoding="utf-8")))
    meta = {r["school_id"]: (r["school_name"], r["category"]) for r in rows}
    audit = [r for r in csv.DictReader(open(audit_path, encoding="utf-8")) if r["min_rank"]]
    index = {(r["school_id"], r["province"], r["year"]): i for i, r in enumerate(rows)}

    method = (f"{year}截面，广东省教育考试院本科普通类(物理)院校专业组投档最低；"
              "中外合作/联合培养/国际班/专项/定向/异地校区已排除；取普通类排位最大组；"
              "历史年表经高校招生网/教育在线镜像转载")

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

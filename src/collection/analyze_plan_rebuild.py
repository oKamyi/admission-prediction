# -*- coding: utf-8 -*-
"""分析 plan_count_rebuild_A.csv：聚焦训练面板 370 个有真值键，做归因与异常清单。

用法（Mac/VM 均可，纯标准库）：
    python3 src/collection/analyze_plan_rebuild.py
"""
from __future__ import annotations
import csv
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "data/real/plan_count_rebuild_A.csv"
OUT_370 = ROOT / "data/real/plan_count_diff_370.csv"


def i(v):
    v = (v or "").strip()
    return int(float(v)) if v else None


def main():
    rows = list(csv.DictReader(open(SRC, encoding="utf-8-sig")))
    print(f"总数据行 {len(rows)}")

    obs = [r for r in rows if r["in_panel_observed"] == "1"]
    print(f"训练面板有真值键(370) {len(obs)}")

    # old 是否齐全
    missing_old = [r for r in obs if i(r["old_map"]) is None]
    print(f"其中 old_map 缺失: {len(missing_old)}")

    # status 分布
    st = defaultdict(int)
    for r in rows:
        st[r["status"]] += 1
    print("status 分布(全量):", dict(st))

    # 省年汇总
    print("\n=== 省×年（仅370）===")
    print(f"{'省':<4}{'年':<6}{'n':>3}{'old合计':>9}{'A合计':>8}{'raw':>8}"
          f"{'专项':>6}{'变动':>4}{'增':>4}{'减':>4}{'|Δ|>5%':>7}")
    by = defaultdict(list)
    for r in obs:
        by[(r["province"], r["year"])].append(r)
    for (prov, yr), rs in sorted(by.items()):
        old_s = sum(i(r["old_map"]) or 0 for r in rs)
        a_s = sum(i(r["plan_A"]) or 0 for r in rs)
        raw_s = sum(i(r["plan_raw_total"]) or 0 for r in rs)
        sp_s = sum(i(r["plan_special_removed"]) or 0 for r in rs)
        chg = [r for r in rs if (i(r["delta_A_minus_old"]) or 0) != 0]
        inc = [r for r in chg if (i(r["delta_A_minus_old"]) or 0) > 0]
        dec = [r for r in chg if (i(r["delta_A_minus_old"]) or 0) < 0]
        big = [r for r in rs if r["pct_change"] and abs(float(r["pct_change"])) > 5]
        print(f"{prov:<4}{yr:<6}{len(rs):>3}{old_s:>9}{a_s:>8}{raw_s:>8}"
              f"{sp_s:>6}{len(chg):>4}{len(inc):>4}{len(dec):>4}{len(big):>7}")

    # 总归因
    ab = sum(i(r["delta_A_minus_Blike"]) or 0 for r in obs)
    bo = sum(i(r["delta_Blike_minus_old"]) or 0 for r in obs)
    da = sum(i(r["delta_A_minus_old"]) or 0 for r in obs)
    print(f"\n370 合计: old={sum((i(r['old_map']) or 0) for r in obs)} "
          f"A={sum((i(r['plan_A']) or 0) for r in obs)} delta={da:+d}")
    print(f"  A-B_like(加回中外/定向/联合/高收费等) = {ab:+d}")
    print(f"  B_like-old(旧map残差: 漏行/混历史/来源) = {bo:+d}")

    # 下降行
    dec_rows = [r for r in obs if (i(r["delta_A_minus_old"]) or 0) < 0]
    print(f"\n=== A<old 下降行 {len(dec_rows)}（按降幅排序）===")
    for r in sorted(dec_rows, key=lambda x: float(x["pct_change"] or 0)):
        print(f"  {r['school_id']} {r['school_name'][:14]:<14} {r['province']}{r['year']} "
              f"old={r['old_map']:>4} A={r['plan_A']:>4} raw={r['plan_raw_total']:>4} "
              f"专项={r['plan_special_removed']:>3} Blike={r['plan_B_like']:>4} "
              f"Δ={r['delta_A_minus_old']:>5} ({r['pct_change']}%) "
              f"匹配={r['matched_names'][:40]}")

    # 增加最大
    inc_rows = [r for r in obs if (i(r["delta_A_minus_old"]) or 0) > 0]
    print(f"\n=== 增加最多 15 行 ===")
    for r in sorted(inc_rows, key=lambda x: -(i(x["delta_A_minus_old"]) or 0))[:15]:
        print(f"  {r['school_id']} {r['school_name'][:14]:<14} {r['province']}{r['year']} "
              f"old={r['old_map']:>4} A={r['plan_A']:>4} 加回={r['delta_A_minus_Blike']:>4} "
              f"残差={r['delta_Blike_minus_old']:>5} Δ={r['delta_A_minus_old']:>5} "
              f"({r['pct_change']}%)")

    # 专项剔除
    sp = [r for r in obs if (i(r["plan_special_removed"]) or 0) > 0]
    print(f"\n=== 370 中剔除专项的行 {len(sp)} ===")
    for r in sp:
        print(f"  {r['school_id']} {r['school_name'][:14]:<14} {r['province']}{r['year']} "
              f"raw={r['plan_raw_total']} 专项={r['plan_special_removed']} A={r['plan_A']}")

    # new_key（old 没有）
    newk = [r for r in rows if r["status"] == "new_key"]
    print(f"\n=== new_key（旧map无、本次从原始表新聚合）{len(newk)} ===")
    for r in newk:
        print(f"  {r['school_id']} {r['school_name'][:16]:<16} {r['province']}{r['year']} "
              f"A={r['plan_A']} in_panel={r['in_panel_observed']}")

    # 写 370 精简差异表
    cols = ["school_id", "school_name", "province", "year", "old_map", "plan_A",
            "plan_raw_total", "plan_special_removed", "plan_B_like",
            "delta_A_minus_old", "pct_change", "delta_A_minus_Blike",
            "delta_Blike_minus_old", "n_groups", "matched_names", "status"]
    with open(OUT_370, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in sorted(obs, key=lambda x: (x["province"], x["year"], x["school_id"])):
            w.writerow(r)
    print(f"\n已写 {OUT_370.relative_to(ROOT)}（{len(obs)} 行）")


if __name__ == "__main__":
    main()

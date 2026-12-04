# -*- coding: utf-8 -*-
"""
解析山东省教育招生考试院 2025 普通类常规批第1次志愿投档情况表(.xls)。
表内字段：专业代号及名称 / 院校代号及名称 / 投档计划数 / 最低位次（无最低分）。
口径：
- 院校全名归一化精确相等优先；否则 core 相等，排除异地校区(括号内异地词)。
- 专业组排除中外合作/校企合作/国际/联培/定向/专项/预科等特殊类型。
- 普通类专业组取位次最大值(最差录取位次)作为该校最低位次。
产出 audit：data/real/_audit/shandong_2025_exam_audit.csv
"""
import csv
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

import xlrd

ROOT = Path(__file__).resolve().parents[2]
XLS = ROOT / "data/raw/sd/sd_2025_touxdang.xls"
MAIN = ROOT / "data/real/admission_real_extended.csv"
AUDIT = ROOT / "data/real/_audit/shandong_2025_exam_audit.csv"

# 专业组特殊标注排除词
MAJ_EXCLUDE = ["中外合作", "校企合作", "国际", "联合培养", "合作办学", "定向",
               "专项", "预科", "较高收费", "俄文", "英文授课", "全英文"]
# 院校括号内异地校区排除词
CAMPUS_EXCLUDE = ["威海", "宣城", "校区", "分校", "秦皇岛", "泰州", "常州",
                  "珠海", "南通", "宿迁", "北京校区"]


def norm(s):
    return re.sub(r"\s", "", unicodedata.normalize("NFKC", str(s)))


def core(n):
    return re.sub(r"[（(].*?[)）]", "", n).strip()


def main():
    rows = list(csv.DictReader(open(MAIN, encoding="utf-8")))
    roster = {}
    for r in rows:
        roster.setdefault(r["school_id"], r["school_name"])
    roster_norm = {sid: norm(nm) for sid, nm in roster.items()}
    roster_core = {sid: core(nm) for sid, nm in roster.items()}

    book = xlrd.open_workbook(str(XLS))
    sh = book.sheet_by_index(0)

    # sid -> list of (major, school, rank)
    good = defaultdict(list)
    excl = defaultdict(int)
    code_map = {}

    for r in range(2, sh.nrows):
        major = str(sh.cell_value(r, 0)).strip()
        col = str(sh.cell_value(r, 1)).strip()
        rank_v = sh.cell_value(r, 3)
        if not rank_v:
            continue
        m = re.match(r"^([A-Z]\d+)\s*(.*)", col)
        code, name = (m.group(1), m.group(2)) if m else ("", col)
        nn, cn = norm(name), core(name)

        sid = None
        # 1) 全名精确
        for s, rn in roster_norm.items():
            if nn == rn:
                sid = s
                break
        # 2) core 匹配，排除异地校区
        if sid is None:
            for s, rc in roster_core.items():
                if core(roster[s]) == rc and cn == rc:
                    if any(w in name for w in CAMPUS_EXCLUDE):
                        continue
                    sid = s
                    break
        if sid is None:
            continue

        if any(w in major for w in MAJ_EXCLUDE):
            excl[sid] += 1
            continue
        good[sid].append((major, name, int(rank_v)))
        code_map[sid] = code

    AUDIT.parent.mkdir(parents=True, exist_ok=True)
    out = []
    for sid in sorted(roster):
        lst = good.get(sid)
        if not lst:
            out.append({"sid": sid, "school": roster[sid], "code": "",
                        "group_count": 0, "excluded": excl.get(sid, 0),
                        "min_rank": "", "max_rank": "", "note": "表内未命中普通类专业组"})
            continue
        ranks = [x[2] for x in lst]
        out.append({"sid": sid, "school": roster[sid], "code": code_map[sid],
                    "group_count": len(lst), "excluded": excl.get(sid, 0),
                    "min_rank": min(ranks), "max_rank": max(ranks), "note": ""})

    with open(AUDIT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["sid", "school", "code", "group_count",
                                          "excluded", "min_rank", "max_rank", "note"])
        w.writeheader()
        w.writerows(out)

    print(f"命中 {sum(1 for o in out if o['max_rank'])} 校，未命中 {sum(1 for o in out if not o['max_rank'])} 校")
    for o in out:
        if o["max_rank"]:
            print(f"{o['sid']} {o['school'][:14]:<14} 组{o['group_count']:>3} 排{o['excluded']:>3}  位次 {o['min_rank']}~{o['max_rank']}")
        else:
            print(f"{o['sid']} {o['school'][:14]:<14} 未命中")


if __name__ == "__main__":
    main()

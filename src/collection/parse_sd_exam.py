# -*- coding: utf-8 -*-
"""
参数化解析山东省教育招生考试院 普通类常规批第1次志愿投档情况表(.xls)。
表内字段：专业 / 院校 / 投档计划数 / 最低位次（无最低分）。
2025 为 4 列无空首列；2023/2024 为 5 列带空首列，故按表头定位院校/专业/位次列。

口径：
- 院校全名归一化精确相等优先；否则 core 相等，排除异地校区(括号内异地词)。
- 专业组排除中外合作/校企合作/国际/联培/定向/专项/预科等特殊类型。
- 普通类专业组取位次最大值(最差录取位次)作为该校最低位次。

用法：
    python3 src/collection/parse_sd_exam.py 2023
    python3 src/collection/parse_sd_exam.py 2024
产出 audit：data/real/_audit/shandong_<year>_exam_audit.csv
"""
import csv
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

import xlrd

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / "data/real/admission_real_extended.csv"

MAJ_EXCLUDE = ["中外合作", "校企合作", "国际", "联合培养", "合作办学", "定向",
               "专项", "预科", "较高收费", "俄文", "英文授课", "全英文"]
CAMPUS_EXCLUDE = ["威海", "宣城", "校区", "分校", "秦皇岛", "泰州", "常州",
                  "珠海", "南通", "宿迁", "北京校区"]

# 表内旧称/简称别名 -> sid（更名前后校名归一化不一致时使用）
ALIAS = {
    "S034": ["佛山科学技术学院", "佛山大学"],
}


def norm(s):
    return re.sub(r"\s", "", unicodedata.normalize("NFKC", str(s)))


def core(n):
    return re.sub(r"[（(].*?[)）]", "", n).strip()


def locate_cols(sh):
    """在表头行(含'院校'/'位次'关键字的行)定位专业/院校/位次列索引。"""
    for r in range(min(3, sh.nrows)):
        vals = [str(sh.cell_value(r, c)) for c in range(sh.ncols)]
        if any("位次" in v for v in vals):
            col_major = col_school = col_rank = None
            for c, v in enumerate(vals):
                if "专业" in v:
                    col_major = c
                elif "院校" in v:
                    col_school = c
                elif "位次" in v:
                    col_rank = c
            if col_school is not None and col_rank is not None:
                return r + 1, col_major, col_school, col_rank
    # 兜底：5列布局 col1/col2/col4；4列布局 col0/col1/col3
    if sh.ncols >= 5:
        return 2, 1, 2, 4
    return 2, 0, 1, 3


def main():
    year = sys.argv[1] if len(sys.argv) > 1 else "2025"
    xls = ROOT / f"data/raw/sd/sd_{year}_touxdang.xls"
    audit = ROOT / f"data/real/_audit/shandong_{year}_exam_audit.csv"

    rows = list(csv.DictReader(open(MAIN, encoding="utf-8")))
    roster = {}
    for r in rows:
        roster.setdefault(r["school_id"], r["school_name"])
    roster_norm = {sid: norm(nm) for sid, nm in roster.items()}
    roster_core = {sid: core(nm) for sid, nm in roster.items()}

    book = xlrd.open_workbook(str(xls))
    sh = book.sheet_by_index(0)
    data_start, col_major, col_school, col_rank = locate_cols(sh)

    good = defaultdict(list)
    excl = defaultdict(int)
    code_map = {}

    for r in range(data_start, sh.nrows):
        major = str(sh.cell_value(r, col_major)).strip() if col_major is not None else ""
        col = str(sh.cell_value(r, col_school)).strip()
        rank_v = sh.cell_value(r, col_rank)
        if not rank_v or not str(rank_v).strip():
            continue
        m = re.match(r"^([A-Z]\d+)\s*(.*)", col)
        code, name = (m.group(1), m.group(2)) if m else ("", col)
        nn, cn = norm(name), core(name)

        sid = None
        for s, rn in roster_norm.items():
            if nn == rn:
                sid = s
                break
        if sid is None:
            for s, aliases in ALIAS.items():
                if any(norm(a) == nn for a in aliases):
                    sid = s
                    break
        if sid is None:
            for s, rc in roster_core.items():
                # 主表名含括号（分校区/更名旧称）的校，只走全称/别名匹配，
                # 避免 core 相等把本部/其他校区误归到目标校区。
                if "（" in roster[s] or "(" in roster[s]:
                    continue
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
        good[sid].append((major, name, int(float(rank_v))))
        code_map[sid] = code

    audit.parent.mkdir(parents=True, exist_ok=True)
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

    with open(audit, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["sid", "school", "code", "group_count",
                                          "excluded", "min_rank", "max_rank", "note"])
        w.writeheader()
        w.writerows(out)

    print(f"[{year}] 命中 {sum(1 for o in out if o['max_rank'])} 校，未命中 {sum(1 for o in out if not o['max_rank'])} 校")
    for o in out:
        if o["max_rank"]:
            print(f"{o['sid']} {o['school'][:14]:<14} 组{o['group_count']:>3} 排{o['excluded']:>3}  位次 {o['min_rank']}~{o['max_rank']}")
        else:
            print(f"{o['sid']} {o['school'][:14]:<14} 未命中")


if __name__ == "__main__":
    main()

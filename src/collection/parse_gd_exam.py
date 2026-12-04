# -*- coding: utf-8 -*-
"""
解析广东省教育考试院《本科普通类(物理)投档情况》PDF（2023/2024/2025 同构），
定位本项目 33 校，抽取院校级最低（普通组里排位最大/分最低那条）的投档最低分与最低排位。

口径：
- 指定截面、广东、物理类；专业组投档，取普通类普通组排位最大的院校级最低。
- 排除：中外合作办学组、独立学院、异地校区、专项/定向/预科。
- 仅产出 audit 明细，不直接写主表。

用法：
    python3 src/collection/parse_gd_exam.py 2023
    python3 src/collection/parse_gd_exam.py 2024
    python3 src/collection/parse_gd_exam.py 2025
"""
import csv
import re
import sys
import unicodedata
import warnings
from pathlib import Path

import fitz  # pymupdf

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parents[2]

TARGETS = {
    "S002": ("华南理工大学", None), "S003": ("哈尔滨工业大学(深圳)", None),
    "S004": ("武汉大学", None), "S011": ("暨南大学", None),
    "S012": ("华南师范大学", None), "S013": ("武汉理工大学", None),
    "S014": ("华南农业大学", None), "S015": ("广州中医药大学", None),
    "S016": ("合肥工业大学", None), "S017": ("苏州大学", None),
    "S018": ("郑州大学", None), "S019": ("湖南师范大学", None),
    "S020": ("西南交通大学", None), "S021": ("安徽大学", None),
    "S022": ("南京师范大学", None), "S023": ("宁波大学", None),
    "S024": ("河北工业大学", None), "S025": ("南京理工大学", None),
    "S031": ("广东工业大学", None), "S032": ("广州医科大学", None),
    "S033": ("东莞理工学院", None), "S034": ("佛山大学", None),
    "S035": ("五邑大学", None), "S036": ("广东财经大学", None),
    "S037": ("广东外语外贸大学", None), "S038": ("汕头大学", None),
    "S039": ("广东金融学院", None), "S040": ("浙江工业大学", None),
    "S041": ("长沙理工大学", None), "S042": ("山东科技大学", None),
    "S043": ("武汉科技大学", None), "S044": ("江苏大学", None),
    "S045": ("安徽理工大学", None),
}

SCHOOL_EXCLUDE = [
    "独立学院", "民办学校", "之江学院", "京江学院",
    "泰州学院", "中北学院", "紫金学院", "珠江学院", "泰州科技学院", "现代经济管理学院",
    "东方学院", "行知学院", "红山学院", "天府学院", "浙研院", "宣城校区", "威海", "苏州校区",
    "汕尾校区", "校区",
]

# 校名别名：更名前后的旧称/括号备注，core 归一化后任一命中即匹配
ALIAS = {
    "S034": ["佛山科学技术学院"],
}

EXCL_KW = ["中外合作", "联合培养", "协同培养", "学分互认", "国际班", "国际合作",
           "粤澳", "粤台", "合作办学", "地方专项", "国家专项", "高校专项",
           "定向", "预科"]


def norm(s):
    return unicodedata.normalize("NFKC", s).strip()


def core(name):
    return re.sub(r"[（(].*?[)）]", "", name).replace(" ", "").strip()


def load_lines(pdf):
    doc = fitz.open(pdf)
    lines = []
    for p in range(doc.page_count):
        for l in doc[p].get_text().splitlines():
            t = norm(l)
            if t:
                lines.append(t)
    return lines


def parse(lines):
    recs = []
    i = 0
    num = re.compile(r"^\d+$")
    code_re = re.compile(r"^\d{5}$")
    while i < len(lines):
        if code_re.match(lines[i]):
            code = lines[i]
            if i + 6 < len(lines) and num.match(lines[i + 2]) and num.match(lines[i + 6]):
                name = lines[i + 1]
                group, plan, enrolled, score, rank = lines[i + 2:i + 7]
                recs.append({
                    "code": code, "name": name, "group": group,
                    "plan": plan, "enrolled": enrolled, "score": score, "rank": rank,
                })
                i += 7
                continue
        i += 1
    return recs


def main():
    year = sys.argv[1] if len(sys.argv) > 1 else "2025"
    pdf = ROOT / f"data/raw/gd/gd_{year}_wuli.pdf"
    audit = ROOT / f"data/real/_audit/guangdong_{year}_exam_audit.csv"

    recs = parse(load_lines(pdf))
    print(f"[{year}] 解析记录数: {len(recs)}")

    by_core = {}
    for r in recs:
        by_core.setdefault(core(r["name"]), []).append(r)

    out, summary = [], []
    for sid, (tname, code_limit) in TARGETS.items():
        tcores = [core(tname)] + [core(a) for a in ALIAS.get(sid, [])]
        hits = []
        for tc in tcores:
            for r in by_core.get(tc, []):
                if (code_limit is None or r["code"] == code_limit) and r not in hits:
                    if not any(k in r["name"] for k in SCHOOL_EXCLUDE):
                        hits.append(r)
        if not hits:
            summary.append((sid, tname, "未命中", 0, ""))
            continue
        normal = [r for r in hits if not any(k in r["name"] for k in EXCL_KW)]
        if not normal:
            summary.append((sid, tname, "命中但均为特殊类型", 0, ""))
            continue
        normal.sort(key=lambda r: int(r["rank"]))
        worst = normal[-1]
        out.append({
            "sid": sid, "school": tname, "code": worst["code"],
            "min_score": worst["score"], "min_rank": worst["rank"],
            "worst_group": worst["group"], "worst_name": worst["name"],
            "n_group": len(normal), "n_joint": len(hits) - len(normal),
        })
        summary.append((sid, tname, f"命中{len(hits)}组", len(normal),
                        f"{worst['score']}/{worst['rank']} {worst['group']}"))

    audit.parent.mkdir(parents=True, exist_ok=True)
    fields = ["sid", "school", "code", "min_score", "min_rank",
              "worst_group", "worst_name", "n_group", "n_joint"]
    with open(audit, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(out)

    print("=" * 76)
    for sid, tname, status, n, note in summary:
        print(f"{sid} {tname:<12} {status:<14} {note}")
    print("=" * 76)
    print(f"明细已写出: {audit.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

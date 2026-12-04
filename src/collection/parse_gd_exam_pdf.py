# -*- coding: utf-8 -*-
"""
解析广东省教育考试院《2025年本科普通类(物理)投档情况》PDF，定位本项目 33 校，
抽取院校级最低（普通组里排位最大/分最低那条）的投档最低分与最低排位。

口径：
- 仅 2025 截面、广东、物理类；专业组投档，取普通类普通组排位最大的院校级最低。
- 排除：中外合作办学组、独立学院、异地校区、专项/定向/预科。
- 仅产出 audit 明细，不直接写主表。

用法：python3 src/collection/parse_gd_exam_pdf.py
"""
import csv
import re
import unicodedata
import warnings
from pathlib import Path

import fitz  # pymupdf

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parents[2]
PDF = ROOT / "data/raw/gd/gd_2025_wuli.pdf"
AUDIT = ROOT / "data/real/_audit/guangdong_2025_exam_audit.csv"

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
    "独立学院", "民办学校", "应用技术学院", "科学技术学院", "之江学院", "京江学院",
    "泰州学院", "中北学院", "紫金学院", "珠江学院", "泰州科技学院", "现代经济管理学院",
    "东方学院", "行知学院", "红山学院", "天府学院", "宣城校区", "威海", "苏州校区",
    "汕尾校区", "校区",
]


def norm(s):
    return unicodedata.normalize("NFKC", s).strip()


def core(name):
    return re.sub(r"[（(].*?[)）]", "", name).replace(" ", "").strip()


def load_lines():
    doc = fitz.open(PDF)
    lines = []
    for p in range(doc.page_count):
        for l in doc[p].get_text().splitlines():
            t = norm(l)
            if t:
                lines.append(t)
    return lines


def parse(lines):
    """状态机：code(5位) / name / group / plan / enrolled / score / rank。"""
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
    recs = parse(load_lines())
    print(f"解析记录数: {len(recs)}")

    # 按校名聚合，匹配白名单
    by_core = {}
    for r in recs:
        by_core.setdefault(core(r["name"]), []).append(r)

    out, summary = [], []
    for sid, (tname, code_limit) in TARGETS.items():
        tcore = core(tname)
        hits = [r for r in by_core.get(tcore, [])
                if not any(k in r["name"] for k in SCHOOL_EXCLUDE)
                and (code_limit is None or r["code"] == code_limit)]
        if not hits:
            summary.append((sid, tname, "未命中", 0, ""))
            continue
        # 排除中外合作/联合培养/国际班/专项/定向组
        excl_kw = ["中外合作", "联合培养", "学分互认", "国际班", "国际合作",
                   "粤澳", "粤台", "合作办学", "地方专项", "国家专项", "高校专项",
                   "定向", "预科"]
        normal = [r for r in hits if not any(k in r["name"] for k in excl_kw)]
        if not normal:
            summary.append((sid, tname, "命中但均为特殊类型", 0, ""))
            continue
        normal.sort(key=lambda r: int(r["rank"]))  # 排位最大=最差在最后
        worst = normal[-1]
        out.append({
            "sid": sid, "school": tname, "code": worst["code"],
            "min_score": worst["score"], "min_rank": worst["rank"],
            "worst_group": worst["group"], "worst_name": worst["name"],
            "n_group": len(normal), "n_joint": len(hits) - len(normal),
        })
        summary.append((sid, tname, f"命中{len(hits)}组", len(normal),
                        f"{worst['score']}/{worst['rank']} {worst['group']}"))

    AUDIT.parent.mkdir(parents=True, exist_ok=True)
    with open(AUDIT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()) if out else
                           ["sid", "school", "code", "min_score", "min_rank",
                            "worst_group", "worst_name", "n_group", "n_joint"])
        w.writeheader()
        w.writerows(out)

    print("=" * 76)
    for sid, tname, status, n, note in summary:
        print(f"{sid} {tname:<12} {status:<14} {note}")
    print("=" * 76)
    print(f"明细已写出: {AUDIT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

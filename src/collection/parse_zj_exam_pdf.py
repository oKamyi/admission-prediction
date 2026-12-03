# -*- coding: utf-8 -*-
"""
解析浙江省教育考试院《2025年普通高校招生投档及专业录取情况》PDF，
从普通类平行投档一、二段表中定位本项目 33 校，抽取一段最低分/最低位次/平均分。

口径：
- 仅取普通类平行投档“一段”列；二段为缺额补录，不纳入。
- 院校级最低 = 该校在浙普通批普通类所有有效专业里位次最大（分最低）的那条。
- 排除：中外合作/国际班/定向/专项/只招性别/艺术体育；独立学院、异地校区在院校层排除。
- 本脚本只产出待核对明细（audit CSV），不直接写主表；人工复核后再回填。

用法：
    python3 src/collection/parse_zj_exam_pdf.py
"""
import csv
import re
import unicodedata
import warnings
from pathlib import Path

import fitz  # pymupdf

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parents[2]
PDF = ROOT / "data/raw/zy/zhejiang_2025.pdf"
AUDIT = ROOT / "data/real/_audit/zhejiang_2025_exam_audit.csv"

# 普通类平行投档页范围（p11 标题页起，p348 止；p7-10 提前批，p349 艺术，p396 体育）
PAGE_START, PAGE_END = 11, 348

# 33 校白名单：sid -> (主名, 限定代码或 None)
TARGETS = {
    "S002": ("华南理工大学", None),
    "S003": ("哈尔滨工业大学(深圳)", "4460"),
    "S004": ("武汉大学", None),
    "S011": ("暨南大学", None),
    "S012": ("华南师范大学", None),
    "S013": ("武汉理工大学", None),
    "S014": ("华南农业大学", None),
    "S015": ("广州中医药大学", None),
    "S016": ("合肥工业大学", None),
    "S017": ("苏州大学", None),
    "S018": ("郑州大学", None),
    "S019": ("湖南师范大学", None),
    "S020": ("西南交通大学", None),
    "S021": ("安徽大学", None),
    "S022": ("南京师范大学", None),
    "S023": ("宁波大学", None),
    "S024": ("河北工业大学", None),
    "S025": ("南京理工大学", None),
    "S031": ("广东工业大学", None),
    "S032": ("广州医科大学", None),
    "S033": ("东莞理工学院", None),
    "S034": ("佛山大学", None),
    "S035": ("五邑大学", None),
    "S036": ("广东财经大学", None),
    "S037": ("广东外语外贸大学", None),
    "S038": ("汕头大学", None),
    "S039": ("广东金融学院", None),
    "S040": ("浙江工业大学", None),
    "S041": ("长沙理工大学", None),
    "S042": ("山东科技大学", None),
    "S043": ("武汉科技大学", None),
    "S044": ("江苏大学", None),
    "S045": ("安徽理工大学", None),
}

# 院校层排除：独立学院 / 民办 / 异地校区 / 分校区
SCHOOL_EXCLUDE = [
    "独立学院", "民办学校", "应用技术学院", "科学技术学院", "之江学院", "京江学院",
    "泰州学院", "中北学院", "紫金学院", "珠江学院", "泰州科技学院", "现代经济管理学院",
    "东方学院", "行知学院", "红山学院", "天府学院", "浙研院", "宣城校区", "威海",
    "苏州校区", "保定校区", "秦皇岛校区", "分校区",
]

# 专业层排除关键词
MAJOR_EXCLUDE = [
    "中外合作", "国际班", "国际合作", "定向", "专项", "只招男生", "只招女生",
    "艺术类", "体育类", "民族班", "预科",
]

# 列 x 区间（依据 p12 实测表头坐标）
COL = {
    "plan": (305, 335),   # 人数
    "years": (336, 360),  # 学制
    "avg": (361, 385),    # 平均分
    "min1": (386, 408),   # 一段最低分
    "rank1": (409, 435),  # 一段位次
    "min2": (436, 455),   # 二段最低分（不取）
    "rank2": (456, 485),  # 二段位次（不取）
}


def norm(s: str) -> str:
    return unicodedata.normalize("NFKC", s).strip()


def core_name(name: str) -> str:
    return re.sub(r"[（(].*?[)）]", "", name).replace(" ", "").strip()


def in_col(x0: float, x1: float) -> str:
    for k, (lo, hi) in COL.items():
        if lo <= x0 < hi:
            return k
    return ""


def parse_school_line(text: str):
    """院校行：4位代码开头 + 校名原文。不拆地点括号，避免多层括号解析失败。"""
    m = re.match(r"^(\d{4})\s*(.*)$", text)
    if m:
        return m.group(1), m.group(2).strip(), ""
    return None


def row_spans(page):
    """按 y 坐标跨行聚合整页 span（fitz 会把同一视觉行的数字拆到不同 line）。
    返回 [(y, name, subject, cells)]。"""
    all_spans = []
    d = page.get_text("dict")
    for b in d["blocks"]:
        for line in b.get("lines", []):
            for s in line["spans"]:
                t = norm(s["text"])
                if t:
                    all_spans.append((round(s["bbox"][1], 1),
                                      round(s["bbox"][0], 1), s["bbox"][2], t))
    all_spans.sort(key=lambda r: (r[0], r[1]))
    buckets = []
    for y, x0, x1, t in all_spans:
        if buckets and abs(y - buckets[-1][0]) <= 4:
            buckets[-1][1].append((x0, x1, t))
        else:
            buckets.append((y, [(x0, x1, t)]))

    rows = []
    for y, items in buckets:
        items.sort(key=lambda r: r[0])
        name, subject, cells = [], [], {}
        for x0, x1, t in items:
            col = in_col(x0, x1)
            if col:
                cells.setdefault(col, []).append(t)
            elif x0 < 230:
                name.append(t)
            else:
                subject.append(t)
        rows.append((y, "".join(name), "".join(subject), cells))
    return rows


def collect():
    doc = fitz.open(PDF)
    schools = {}  # code -> {name, loc, majors:[{major, avg, min1, rank1, excluded, reason}]}
    cur = None
    for pno in range(PAGE_START, min(PAGE_END + 1, doc.page_count)):
        for y, name, subject, cells in row_spans(doc[pno]):
            if not name:
                continue
            sch = parse_school_line(name)
            if sch:
                code, full, loc = sch
                cur = {"code": code, "name": full, "loc": loc, "majors": []}
                schools.setdefault(code, cur)
                continue
            # 专业行
            if cur is None:
                continue
            def num(col):
                v = "".join(cells.get(col, []))
                return v if v else ""
            major = name
            excluded = any(k in major for k in MAJOR_EXCLUDE)
            reason = ""
            if excluded:
                reason = next(k for k in MAJOR_EXCLUDE if k in major)
            cur["majors"].append({
                "major": major, "subject": subject,
                "avg": num("avg"), "min1": num("min1"), "rank1": num("rank1"),
                "excluded": excluded, "reason": reason,
            })
    return schools


def match_target(schools):
    """返回 sid -> list[school dict]。"""
    by_core = {}
    for sch in schools.values():
        by_core.setdefault(core_name(sch["name"]), []).append(sch)
    result = {}
    for sid, (tname, code_limit) in TARGETS.items():
        tcore = core_name(tname)
        hits = []
        for sch in by_core.get(tcore, []):
            full = sch["name"]
            if code_limit and sch["code"] != code_limit:
                continue
            if any(k in full for k in SCHOOL_EXCLUDE):
                continue
            hits.append(sch)
        result[sid] = hits
    return result


def main():
    schools = collect()
    matched = match_target(schools)
    AUDIT.parent.mkdir(parents=True, exist_ok=True)

    out_rows = []
    summary = []
    for sid, (tname, _) in TARGETS.items():
        hits = matched[sid]
        if not hits:
            summary.append((sid, tname, "未命中", 0, ""))
            continue
        # 合并同 code 多段 majors
        majors = []
        for sch in hits:
            majors += sch["majors"]
        valid = [m for m in majors if not m["excluded"] and m["rank1"]]
        valid.sort(key=lambda m: int(m["rank1"]))  # 位次最大=分最低在最后
        if valid:
            worst = valid[-1]
            out_rows.append({
                "sid": sid, "school": tname, "code": hits[0]["code"],
                "avg_score": worst["avg"], "min_score": worst["min1"],
                "min_rank": worst["rank1"], "worst_major": worst["major"],
                "n_major": len(majors), "n_valid": len(valid),
                "n_excluded": sum(1 for m in majors if m["excluded"]),
            })
            summary.append((sid, tname, f"命中{len(hits)}校", len(valid),
                            f"{worst['min1']}/{worst['rank1']} {worst['major']}"))
        else:
            summary.append((sid, tname, f"命中{len(hits)}校", 0, "无有效一段专业"))

    with open(AUDIT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()) if out_rows else
                           ["sid", "school", "code", "avg_score", "min_score",
                            "min_rank", "worst_major", "n_major", "n_valid", "n_excluded"])
        w.writeheader()
        w.writerows(out_rows)

    print(f"解析院校数: {len(schools)}")
    print("=" * 78)
    for sid, tname, status, n, note in summary:
        print(f"{sid} {tname:<12} {status:<10} 有效专业{n:<3} {note}")
    print("=" * 78)
    print(f"明细已写出: {AUDIT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""
分省计划数(plan_count)聚合：从本地留存的投档原始表抽取"计划数"列，
按 校 + 省 + 年 聚合普通类采纳组计划总数，落成映射表回灌面板。

口径（与录取面板一致）
- 粒度：一条映射 = school_id + province + year，计划数为该校在该省该年
  普通类所有采纳专业组计划数之和。
- 剔除：中外合作 / 校企合作 / 国际 / 联合培养 / 合作办学 / 定向 / 专项 /
  预科 / 较高收费 / 全英文等特殊类型组；异地校区(括号内异地词)不并入本部。
- 取不到原始表或未命中的校省年：留空，不估算。

数据源（本轮仅本地三省）
- 山东：data/raw/sd/sd_YYYY_touxdang.xls（2022-2025 有计划数，2026 无）
- 浙江：data/raw/zy/zhejiang_YYYY.xls（2022、2026）；PDF 年份待补解析
- 广东：data/raw/gd/gd_YYYY_wuli.pdf（待补 PDF 表格对齐解析）

用法（离线，纯标准库 + xlrd）：
    python3 -m src.collection.collect_plan_count            # dry-run
    python3 -m src.collection.collect_plan_count --apply    # 写映射表
"""
from __future__ import annotations

import csv
import re
import unicodedata
import warnings
from collections import defaultdict
from pathlib import Path

import xlrd
import fitz  # pymupdf

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / "data/real/admission_real_extended.csv"
MAP_OUT = ROOT / "data/real/plan_count_map.csv"

# 专业组特殊标注排除词（精确短语；不用裸"国际"，避免误伤国际经济与贸易/汉语国际教育）
MAJ_EXCLUDE = ["中外合作", "校企合作", "合作办学", "联合培养", "定向",
               "专项", "预科", "较高收费", "俄文", "英文授课", "全英文",
               "地方专项", "国家专项", "高校专项", "文物全科", "面向",
               "国际班", "国际联合", "国际合作"]
# 院校括号内异地校区排除词
CAMPUS_EXCLUDE = ["威海", "宣城", "校区", "分校", "秦皇岛", "泰州", "常州",
                  "珠海", "南通", "宿迁", "北京校区", "哈尔滨校区"]

# 原始表 -> (省, 年份, 文件, 格式)
SOURCES = [
    ("山东", 2022, ROOT / "data/raw/sd/sd_2022_touxdang.xls", "xls"),
    ("山东", 2023, ROOT / "data/raw/sd/sd_2023_touxdang.xls", "xls"),
    ("山东", 2024, ROOT / "data/raw/sd/sd_2024_touxdang.xls", "xls"),
    ("山东", 2025, ROOT / "data/raw/sd/sd_2025_touxdang.xls", "xls"),
    ("浙江", 2022, ROOT / "data/raw/zy/zhejiang_2022.xls", "xls"),
    ("浙江", 2026, ROOT / "data/raw/zy/zhejiang_2026.xls", "xls"),
    ("广东", 2022, ROOT / "data/raw/gd/gd_2022_wuli.pdf", "pdf"),
    ("广东", 2023, ROOT / "data/raw/gd/gd_2023_wuli.pdf", "pdf"),
    ("广东", 2024, ROOT / "data/raw/gd/gd_2024_wuli.pdf", "pdf"),
    ("广东", 2025, ROOT / "data/raw/gd/gd_2025_wuli.pdf", "pdf"),
    ("广东", 2026, ROOT / "data/raw/gd/gd_2026_wuli.pdf", "pdf"),
]

# 广东院校层排除：独立学院 / 民办 / 异地校区
GD_SCHOOL_EXCLUDE = [
    "独立学院", "民办", "应用技术学院", "科学技术学院", "之江学院", "京江学院",
    "泰州学院", "中北学院", "紫金学院", "珠江学院", "东方学院", "行知学院",
    "红山学院", "宣城校区", "威海", "苏州校区", "汕尾校区", "分校区", "校区",
]


def norm(s: str) -> str:
    return re.sub(r"\s", "", unicodedata.normalize("NFKC", str(s)))


def core(n: str) -> str:
    return re.sub(r"[（(].*?[)）]", "", n).strip()


def load_roster() -> dict[str, str]:
    rows = list(csv.DictReader(open(MAIN, encoding="utf-8-sig")))
    return {r["school_id"]: r["school_name"] for r in rows}


def match_sid(name: str, roster: dict[str, str],
              roster_norm: dict[str, str], roster_core: dict[str, str]):
    """院校名归一匹配，返回 sid；未命中返回 None。

    校名含括号的为校区/分校（如哈尔滨工业大学(深圳)），只走全名精确匹配，
    不做 core 模糊回落，避免把本部 / 威海校区并入。
    """
    nn, cn = norm(name), core(name)
    for s, rn in roster_norm.items():
        if nn == rn:
            return s
    for s, rc in roster_core.items():
        if "(" in roster[s] or "（" in roster[s]:
            continue
        if core(roster[s]) == rc and cn == rc:
            if any(w in name for w in CAMPUS_EXCLUDE):
                continue
            return s
    return None


def locate_cols(header: list[str]) -> dict[str, int]:
    """按表头关键字定位列索引。"""
    idx = {"school": None, "major": None, "plan": None}
    for c, h in enumerate(header):
        hh = str(h)
        if idx["school"] is None and ("院校" in hh or "学校名称" in hh):
            idx["school"] = c
        elif idx["major"] is None and "专业" in hh:
            idx["major"] = c
        elif idx["plan"] is None and "计划" in hh:
            idx["plan"] = c
    return idx


def num(v) -> float:
    try:
        return float(str(v).replace(",", "").strip())
    except (ValueError, AttributeError):
        return 0.0


def parse_xls(path: Path, province: str, year: int, roster,
              roster_norm, roster_core):
    """解析单个 xls，返回 {(sid, province, year): plan_sum} 及命中/剔除统计。"""
    book = xlrd.open_workbook(str(path))
    sh = book.sheet_by_index(0)
    header = [str(sh.cell_value(r, c)).strip()
              for r in range(min(4, sh.nrows))
              for c in [0]][:0]  # placeholder
    # 找表头行
    head_row = 0
    for r in range(min(4, sh.nrows)):
        vals = [str(sh.cell_value(r, c)).strip() for c in range(sh.ncols)]
        if any(("院校" in v or "学校名称" in v) for v in vals):
            head_row, header = r, vals
            break
    cols = locate_cols(header)
    if cols["school"] is None or cols["plan"] is None:
        print(f"[跳过] {path.name} 表头未定位到院校/计划列: {header}")
        return {}, {"hit": 0, "excl": 0}

    agg: dict[tuple[str, str, str], float] = defaultdict(float)
    excl = 0
    for r in range(head_row + 1, sh.nrows):
        name = str(sh.cell_value(r, cols["school"])).strip()
        major = str(sh.cell_value(r, cols["major"])).strip() if cols["major"] is not None else ""
        if not name:
            continue
        m = re.match(r"^([A-Z]\d+)\s*(.*)", name)
        if m and not re.search(r"[\u4e00-\u9fa5]", m.group(1)):
            name = m.group(2) or name
        sid = match_sid(name, roster, roster_norm, roster_core)
        if sid is None:
            continue
        if any(w in major for w in MAJ_EXCLUDE) or any(w in name for w in MAJ_EXCLUDE):
            excl += 1
            continue
        agg[(sid, province, str(year))] += num(sh.cell_value(r, cols["plan"]))
    hit = len(agg)
    return dict(agg), {"hit": hit, "excl": excl}


def parse_gd_pdf(path: Path, province: str, year: int, roster: dict[str, str],
                 roster_norm: dict[str, str], roster_core: dict[str, str]):
    """解析广东物理类投档 PDF：状态机按 code(5位)/校名/组/计划/投档/分/位次 七行抽取。"""
    doc = fitz.open(str(path))
    lines: list[str] = []
    for p in range(doc.page_count):
        for l in doc[p].get_text().splitlines():
            t = norm(l)
            if t:
                lines.append(t)
    doc.close()

    recs: list[tuple[str, str, str]] = []
    code_re = re.compile(r"^\d{5}$")
    num_re = re.compile(r"^\d+$")
    i = 0
    while i < len(lines):
        if code_re.match(lines[i]) and i + 6 < len(lines) and num_re.match(lines[i + 3]):
            name, group, plan = lines[i + 1], lines[i + 2], lines[i + 3]
            recs.append((name, group, plan))
            i += 7
            continue
        i += 1

    agg: dict[tuple[str, str, str], float] = defaultdict(float)
    excl = 0
    for name, group, plan in recs:
        sid = match_sid(name, roster, roster_norm, roster_core)
        if sid is None:
            continue
        if any(w in name for w in GD_SCHOOL_EXCLUDE):
            continue
        if any(w in group for w in MAJ_EXCLUDE) or any(w in name for w in MAJ_EXCLUDE):
            excl += 1
            continue
        agg[(sid, province, str(year))] += num(plan)
    return dict(agg), {"hit": len(agg), "excl": excl}


def main() -> None:
    apply = "--apply" in __import__("sys").argv
    roster = load_roster()
    roster_norm = {s: norm(n) for s, n in roster.items()}
    roster_core = {s: core(n) for s, n in roster.items()}

    agg: dict[tuple[str, str, str], float] = {}
    for province, year, path, fmt in SOURCES:
        if not path.exists():
            print(f"[缺文件] {path}")
            continue
        if fmt == "pdf":
            part, stat = parse_gd_pdf(path, province, year, roster, roster_norm, roster_core)
        else:
            part, stat = parse_xls(path, province, year, roster, roster_norm, roster_core)
        agg.update(part)
        print(f"[{province} {year}] 命中 {stat['hit']} 校，剔除特殊组 {stat['excl']}")

    # 对照主表该三省应有记录
    main_rows = list(csv.DictReader(open(MAIN, encoding="utf-8-sig")))
    expect = {(r["school_id"], r["province"], r["year"]) for r in main_rows
              if r["province"] in ("山东", "浙江", "广东")}
    covered = {k for k in agg}
    missing = sorted(expect - covered)

    print("=" * 70)
    print(f"聚合映射 {len(agg)} 条；主表粤鲁浙记录 {len(expect)} 条，未覆盖 {len(missing)} 条")
    for k, v in sorted(agg.items()):
        print(f"  {k[0]} {k[1]} {k[2]} plan={int(round(v))}")

    if apply:
        MAP_OUT.parent.mkdir(parents=True, exist_ok=True)
        with open(MAP_OUT, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["school_id", "province", "year", "plan_count", "source_url"])
            for (sid, prov, yr), v in sorted(agg.items()):
                w.writerow([sid, prov, yr, int(round(v)), ""])
        print("=" * 70)
        print(f"已写映射表: {MAP_OUT}（{len(agg)} 条）")
    else:
        print("=" * 70)
        print("dry-run，未写映射表；加 --apply 执行")


if __name__ == "__main__":
    main()

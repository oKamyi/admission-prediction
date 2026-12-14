# -*- coding: utf-8 -*-
"""训练侧 plan_count 按 C 拍板的「投档表全量口径 A」重建。

口径（C 在 Issue#12 2026-12-13 拍板，覆盖旧 B 口径）：
- 粒度：school_id + province + year；普通类（物理/首选物理）本科批/常规批
  全部专业组（山东/浙江为专业平行志愿，等价为全部招生专业行）计划数之和。
- 仅整表剔除：国家/地方/高校专项计划（专业名或院校名含“专项”）。
- 保留：中外合作办学、校企/联合培养、高收费、异地校区专业等，不按专业名剔除。
- 提前批、艺术体育、文史类整表不计（本脚本输入仅为物理/普通类本科批/常规批表）。
- 独立招生代码的异地校区（如哈工大(深圳)）按全名匹配到对应 school_id，
  不并入本部；这是招生单位区分，不是专业名层面的校区剔除。

同时内部计算一份旧 B 口径（剔除中外/定向/联合培养/高收费等）用于复现旧
plan_count_map.csv，验证解析正确性；A 与 B 的差即口径变化。

输入：
- data/raw/gd/gd_YYYY_wuli.pdf（pdftotext -raw 解析，规避竖排水印错位）
- data/raw/sd/sd_YYYY_touxdang.xls（2022-2025）
- data/raw/zy/zhejiang_YYYY.xls（2022、2026）
- data/real/plan_count_map.csv（旧 B 汇总，463 行）
- data/raw/panel_raw.csv（school_id/school_name、370 个有真值键）

输出（默认 dry-run，不覆盖 map）：
- data/real/plan_count_rebuild_A.csv：逐校省年 A/B/旧值/差异/审计
- 控制台：锚点校验、370 行差异分布、省年 >5% 占比、未匹配/复现不一致清单

用法（VM，venv 含 xlrd）：
    python -m src.collection.rebuild_plan_counts_a --province 广东 --year 2024
    python -m src.collection.rebuild_plan_counts_a            # 全量 dry-run
    python -m src.collection.rebuild_plan_counts_a --apply     # 仅写 A 结果 CSV
"""
from __future__ import annotations

import argparse
import csv
import re
import subprocess
import unicodedata
import warnings
from collections import defaultdict
from pathlib import Path

import xlrd

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parents[2]
PANEL = ROOT / "data/raw/panel_raw.csv"
OLD_MAP = ROOT / "data/real/plan_count_map.csv"
OUT_CSV = ROOT / "data/real/plan_count_rebuild_A.csv"

# 仅专项剔除（A 口径）。裸“专项”覆盖国家/地方/高校专项。
SPECIAL_KW = ["专项"]

# 旧 B 口径额外剔除词（仅用于复现旧 map、解释差异，不参与 A 聚合）。
B_EXTRA_EXCLUDE = [
    "中外合作", "校企合作", "合作办学", "联合培养", "定向", "预科",
    "较高收费", "俄文", "英文授课", "全英文", "国际班", "国际联合",
    "国际合作", "文物全科",
]

# 院校括号内异地独立校区：匹配阶段不并入本部（招生代码层面区分）。
CAMPUS_EXCLUDE = [
    "威海", "宣城", "秦皇岛", "泰州", "常州", "南通", "宿迁",
    "北京校区", "哈尔滨校区",
]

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

# 已知锚点（用于解析正确性自检；S050 为外部校，不进 370 训练集）。
# 深大2024 官方 PDF 逐组：普通23组(含中外243=180)=3141，地方专项5组=195，raw=3336；
# 旧浏览器台账 3100/3295 漏计41，以 PDF 为准（待更正外部校台账）。
ANCHORS = {
    ("S050", "广东", 2024): {"A": 3141, "special": 195, "raw": 3336},
    ("S002", "广东", 2024): {"A": 2809},
    ("S002", "山东", 2024): {"A": 77},
}


def norm(s: str) -> str:
    return re.sub(r"\s", "", unicodedata.normalize("NFKC", str(s)))


def core(n: str) -> str:
    return re.sub(r"[（(].*?[)）]", "", n).strip()


def num(v) -> float:
    try:
        return float(str(v).replace(",", "").strip())
    except (ValueError, AttributeError):
        return 0.0


def load_panel():
    rows = list(csv.DictReader(open(PANEL, encoding="utf-8-sig")))
    name = {r["school_id"]: r["school_name"] for r in rows}
    observed = set()
    for r in rows:
        if (r.get("plan_count") or "").strip():
            observed.add((r["school_id"], r["province"], r["year"]))
    return name, observed


def load_old_map():
    out = {}
    if OLD_MAP.exists():
        for r in csv.DictReader(open(OLD_MAP, encoding="utf-8-sig")):
            out[(r["school_id"], r["province"], r["year"])] = int(float(r["plan_count"]))
    return out


def build_matcher(name: dict):
    roster_norm = {s: norm(n) for s, n in name.items()}
    roster_core = {s: core(n) for s, n in name.items()}

    def match_sid(raw_name: str):
        """返回 sid；带括号的校区/异地独立招生单位只走全名精确，不做 core 回落。"""
        nn, cn = norm(raw_name), core(raw_name)
        for s, rn in roster_norm.items():
            if nn == rn:
                return s
        for s, rc in roster_core.items():
            if "(" in name[s] or "（" in name[s]:
                continue  # 哈工大(深圳)等：不与本部 core 匹配
            if rc == cn:
                if any(w in raw_name for w in CAMPUS_EXCLUDE):
                    continue
                return s
        return None

    return match_sid


def locate_cols(header):
    """按表头关键字定位列。

    山东 2022/24 为“专业代号及名称”，2023 为“专业”，2025 为“专业代号及名称”；
    浙江为“专业代号”(代号列) + “专业名称”(名称列)，不能把代号列误当名称列。
    """
    idx = {"school": None, "major": None, "plan": None}
    for c, h in enumerate(header):
        hh = str(h).strip()
        is_major_name = (
            "专业名称" in hh
            or "专业代号及名称" in hh
            or hh == "专业"
        )
        if idx["school"] is None and ("院校" in hh or "学校名称" in hh):
            idx["school"] = c
        elif idx["major"] is None and is_major_name:
            idx["major"] = c
        elif idx["plan"] is None and "计划" in hh:
            idx["plan"] = c
    return idx


def is_special(*texts) -> bool:
    return any(k in t for t in texts for k in SPECIAL_KW)


def is_b_extra(*texts) -> bool:
    return any(k in t for t in texts for k in B_EXTRA_EXCLUDE)


def parse_xls(path: Path, province: str, year: int, match_sid):
    """返回 {(sid,prov,year): dict(raw,special,A,B,groups,names,codes)}。"""
    book = xlrd.open_workbook(str(path))
    sh = book.sheet_by_index(0)
    head_row, header = 0, [str(sh.cell_value(0, c)) for c in range(sh.ncols)]
    for r in range(min(4, sh.nrows)):
        vals = [str(sh.cell_value(r, c)).strip() for c in range(sh.ncols)]
        if any(("院校" in v or "学校名称" in v) for v in vals):
            head_row, header = r, vals
            break
    cols = locate_cols(header)
    if cols["school"] is None or cols["plan"] is None:
        print(f"[跳过] {path.name} 表头未定位: {header}")
        return {}, []

    agg = defaultdict(lambda: {"raw": 0.0, "special": 0.0, "A": 0.0, "B": 0.0,
                               "groups": 0, "names": set(), "codes": set()})
    unmatched_count = 0
    for r in range(head_row + 1, sh.nrows):
        school = str(sh.cell_value(r, cols["school"])).strip()
        major = str(sh.cell_value(r, cols["major"])).strip() if cols["major"] is not None else ""
        if not school:
            continue
        code = ""
        m = re.match(r"^([A-Za-z]?\d+)\s*(.*)$", school)
        if m and re.search(r"[\u4e00-\u9fa5]", m.group(2)):
            code, school = m.group(1), m.group(2).strip()
        sid = match_sid(school)
        if sid is None:
            unmatched_count += 1
            continue
        plan = num(sh.cell_value(r, cols["plan"]))
        key = (sid, province, str(year))
        a = agg[key]
        a["raw"] += plan
        a["groups"] += 1
        a["names"].add(school)
        if code:
            a["codes"].add(code)
        if is_special(school, major):
            a["special"] += plan
        else:
            a["A"] += plan
            # 旧 B 口径：非专项且不含额外排除词才计入
            if not is_b_extra(school, major):
                a["B"] += plan
    return dict(agg), unmatched_count


def parse_gd_pdf(path: Path, province: str, year: int, match_sid):
    """pdftotext -raw：一行一条“代码 校名 组 计划 投档人数 ...”。

    同一 PDF 可能在物理类之后拼接历史类（如 gd_2023），必须按批次标题分段，
    只累计“本科普通类（物理）”段；遇到历史/提前/专科/艺术体育标题即切出。
    """
    txt = subprocess.run(
        ["pdftotext", "-raw", str(path), "-"],
        capture_output=True, text=True, check=True,
    ).stdout
    line_re = re.compile(
        r"^\s*(\d{5})\s+(.+?)\s+(\d{3})\s+(\d+)\s+(\d+)(?:\s|$)"
    )
    agg = defaultdict(lambda: {"raw": 0.0, "special": 0.0, "A": 0.0, "B": 0.0,
                               "groups": 0, "names": set(), "codes": set()})
    unmatched_count = 0
    track = None  # physics / history / other
    titles = []
    for line in txt.splitlines():
        stripped = line.strip()
        if ("投档情况" in stripped or "本科普通类" in stripped
                or "普通类（物理）" in stripped or "普通类(物理)" in stripped):
            if "物理" in stripped and "历史" not in stripped:
                track = "physics"
            elif "历史" in stripped:
                track = "history"
            else:
                track = "other"
            titles.append(stripped[:70])
            continue
        if track != "physics":
            continue
        mt = line_re.match(line)
        if not mt:
            continue
        code, school, group, plan, _vote = mt.groups()
        school = school.strip()
        sid = match_sid(school)
        if sid is None:
            unmatched_count += 1
            continue
        plan = float(plan)
        key = (sid, province, str(year))
        a = agg[key]
        a["raw"] += plan
        a["groups"] += 1
        a["names"].add(school)
        a["codes"].add(code)
        if is_special(school):
            a["special"] += plan
        else:
            a["A"] += plan
            if not is_b_extra(school):
                a["B"] += plan
    print(f"  [gd {province}{year}] 批次分段: {titles}")
    return dict(agg), unmatched_count


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--province")
    ap.add_argument("--year", type=int)
    ap.add_argument("--apply", action="store_true", help="写 plan_count_rebuild_A.csv")
    args = ap.parse_args()

    name, observed = load_panel()
    old_map = load_old_map()
    match_sid = build_matcher(name)

    sources = [s for s in SOURCES
               if (not args.province or s[0] == args.province)
               and (not args.year or s[1] == args.year)]

    agg = {}
    unmatched_total = 0
    for province, year, path, fmt in sources:
        if not path.exists():
            print(f"[缺文件] {path}")
            continue
        if fmt == "pdf":
            part, un_count = parse_gd_pdf(path, province, year, match_sid)
        else:
            part, un_count = parse_xls(path, province, year, match_sid)
        for k, v in part.items():
            if k in agg:
                for fld in ("raw", "special", "A", "B", "groups"):
                    agg[k][fld] += v[fld]
                agg[k]["names"] |= v["names"]
                agg[k]["codes"] |= v["codes"]
            else:
                agg[k] = v
        unmatched_total += un_count
        print(f"[{province} {year}] 命中 {len(part)} 校；其他校原始行 {un_count}（正常忽略）")

    # 组装逐行结果（以旧 map 463 键为骨架；新增键也保留）。
    keys = sorted(set(old_map) | set(agg))
    rows = []
    for key in keys:
        sid, prov, yr = key
        a = agg.get(key)
        old = old_map.get(key)
        raw = int(round(a["raw"])) if a else 0
        special = int(round(a["special"])) if a else 0
        new_a = int(round(a["A"])) if a else None
        b_like = int(round(a["B"])) if a else None
        delta = (new_a - old) if (new_a is not None and old is not None) else None
        pct = (delta / old * 100) if (delta is not None and old) else None
        d_ab = (new_a - b_like) if (new_a is not None and b_like is not None) else None
        d_bo = (b_like - old) if (b_like is not None and old is not None) else None
        in_panel = key in observed
        status = "ok"
        if a is None:
            status = "no_raw_match"
        elif old is None:
            status = "new_key"
        elif b_like is not None and b_like != old:
            status = "b_repro_mismatch"
        rows.append({
            "school_id": sid, "province": prov, "year": yr,
            "school_name": name.get(sid, ""),
            "matched_names": " | ".join(sorted(a["names"])) if a else "",
            "matched_codes": "|".join(sorted(a["codes"])) if a else "",
            "n_groups": a["groups"] if a else 0,
            "plan_raw_total": raw,
            "plan_special_removed": special,
            "plan_A": new_a if new_a is not None else "",
            "plan_B_like": b_like if b_like is not None else "",
            "old_map": old if old is not None else "",
            "delta_A_minus_old": delta if delta is not None else "",
            "delta_A_minus_Blike": d_ab if d_ab is not None else "",
            "delta_Blike_minus_old": d_bo if d_bo is not None else "",
            "pct_change": f"{pct:.2f}" if pct is not None else "",
            "in_panel_observed": int(in_panel),
            "status": status,
        })

    if args.apply:
        with open(OUT_CSV, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        print(f"已写 {OUT_CSV}（{len(rows)} 行）")

    # ---------- 汇总 ----------
    print("\n" + "=" * 72)
    print("锚点自检（A 口径）")
    for (sid, prov, yr), exp in ANCHORS.items():
        a = agg.get((sid, prov, str(yr)))
        if not a:
            print(f"  [缺] {sid} {prov}{yr} 未聚合到")
            continue
        got = int(round(a["A"]))
        ok = all(got == exp[k] for k in ("A",) if k in exp)
        extra = ""
        if "special" in exp:
            extra = f" special={int(round(a['special']))} (期望 {exp['special']})"
        if "raw" in exp:
            extra += f" raw={int(round(a['raw']))} (期望 {exp['raw']})"
        print(f"  {'OK ' if ok else 'FAIL'} {sid} {prov}{yr}: A={got}{extra}")

    obs_rows = [r for r in rows if r["in_panel_observed"] == 1]
    changed = [r for r in obs_rows if r["delta_A_minus_old"] not in ("", 0)]
    print(f"\n训练面板有真值键 {len(obs_rows)}；A 与旧 map 不同 {len(changed)} 行")
    if changed:
        pcts = [float(r["pct_change"]) for r in changed if r["pct_change"] != ""]
        print(f"  变动幅度: 最大 +{max(pcts):.1f}% / 最小 {min(pcts):.1f}%")
        inc = [r for r in changed if float(r["delta_A_minus_old"]) > 0]
        dec = [r for r in changed if float(r["delta_A_minus_old"]) < 0]
        print(f"  增加 {len(inc)} 行 / 减少 {len(dec)} 行")
    ab_sum = sum(int(r["delta_A_minus_Blike"]) for r in obs_rows
                 if r["delta_A_minus_Blike"] != "")
    bo_sum = sum(int(r["delta_Blike_minus_old"]) for r in obs_rows
                 if r["delta_Blike_minus_old"] != "")
    print(f"  口径分解(370合计): A-B_like={ab_sum:+d}（加回中外/定向/联合/高收费等）；"
          f"B_like-old={bo_sum:+d}（旧map与当前解析残差，可能旧采集漏行/来源不同）")

    print("\n省×年 变动>5% 占比（C 阈值：超 10% 需查缺页/混批次）")
    by_py = defaultdict(list)
    for r in obs_rows:
        by_py[(r["province"], r["year"])].append(r)
    for (prov, yr), rs in sorted(by_py.items()):
        big = [r for r in rs if r["pct_change"] != "" and abs(float(r["pct_change"])) > 5]
        flag = "  <== 超10%需核查" if len(big) / len(rs) > 0.10 else ""
        print(f"  {prov}{yr}: n={len(rs)} 变动={sum(1 for r in rs if r['delta_A_minus_old'] not in ('',0))} "
              f"|Δ|>5%={len(big)} ({len(big)/len(rs)*100:.0f}%){flag}")

    mismatch = [r for r in rows if r["status"] == "b_repro_mismatch"]
    print(f"\n旧map与当前B规则不同 {len(mismatch)} 行（旧map来源混杂/可能漏采，"
          f"非解析错误；A 以官方投档表重算为准），前20：")
    for r in mismatch[:20]:
        print(f"  {r['school_id']} {r['province']}{r['year']} B_like={r['plan_B_like']} "
              f"old={r['old_map']} raw={r['plan_raw_total']} special={r['plan_special_removed']}")

    no_match = [r for r in rows if r["status"] == "no_raw_match"]
    print(f"未匹配原始表 {len(no_match)} 键")
    for r in no_match[:20]:
        print(f"  {r['school_id']} {r['school_name']} {r['province']}{r['year']}")

    print(f"\n其他院校原始行未匹配（独立学院/省外其他校，正常忽略）共 {unmatched_total} 行；"
          f"目标校是否漏匹配请看上方“未匹配原始表”与 CSV 的 status/matched_names。")


if __name__ == "__main__":
    main()

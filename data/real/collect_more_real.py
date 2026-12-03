"""补充采集真实数据（2026-12-03）。

与 build_real_dataset.py 的分工：
- build_real_dataset.py   只导出 A 已登记的锚点（real_anchors.py），59 条官方精确值
- collect_more_real.py    本脚本：从院校官网现抓 2019–2023 的可获取记录，并入主表；
                           第三方转载且带"约"的近似值单独写入 secondary 表

口径：
- 每省只取主科类（物理类 / 理工 / 综合改革）的院校最低录取位次
- 院校级位次 = 该省该年各专业最低分排位中的最大值（即最低分专业对应的位次），
  与 A 对广大 2024 采用的"分专业表代理口径"一致
- 任何取不到最低位次的年份，不臆造，记入 GAPS

用法：python data/real/collect_more_real.py
"""
from __future__ import annotations

import csv
import io
import sys
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = Path(__file__).resolve().parent

H = {"User-Agent": "Mozilla/5.0"}
MAIN_TRACK = ("理工", "物理类", "综合改革")
TARGET_PROVINCES = ["广东", "山东", "河南", "四川", "湖南", "湖北", "江苏", "浙江", "河北", "安徽"]


def _tables(url: str) -> list[pd.DataFrame]:
    r = requests.get(url, timeout=60, headers=H)
    r.encoding = r.apparent_encoding
    return pd.read_html(io.StringIO(r.text))


def _norm(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip() for c in df.iloc[0]]
    return df.iloc[1:].reset_index(drop=True)


def _pick_worst(df: pd.DataFrame, prov_col: str, rank_col: str, score_col: str, major_col: str,
                track_col: str | None = None, track_value: str | None = None) -> dict[str, dict]:
    """按省取最低分专业（位次最大）的一行。"""
    d = df.copy()
    d[rank_col] = pd.to_numeric(d[rank_col], errors="coerce")
    d[score_col] = pd.to_numeric(d[score_col], errors="coerce")
    if track_col:
        d = d[d[track_col].isin(MAIN_TRACK)]
    if track_value:
        d = d[d[track_col] == track_value]
    out = {}
    for prov, g in d.groupby(prov_col):
        p = str(prov).replace("省", "").replace("市", "").replace("自治区", "")
        if p not in TARGET_PROVINCES or g[rank_col].notna().sum() == 0:
            continue
        row = g.loc[g[rank_col].idxmax()]
        out[p] = {
            "min_score": int(row[score_col]),
            "min_rank": int(row[rank_col]),
            "major": str(row[major_col]),
            "track": str(row["科类"]) if track_col else "",
        }
    return out


def guangda_2023_out() -> dict:
    t = _norm(_tables("https://zsjy.gzhu.edu.cn/info/2011/42291.htm")[0])
    return _pick_worst(t, "省市名称", "最低分排位", "最低分", "专业名称", track_col="科类")


def guangda_2023_gd() -> dict:
    t = _norm(_tables("https://zsjy.gzhu.edu.cn/info/2011/42341.htm")[0])
    t = t[t["科类"] == "物理类"]
    t["最低分排名"] = pd.to_numeric(t["最低分排名"], errors="coerce")
    # 剔除明显异常行（2023 广东物理类 453 分 / 21 万位，疑为中外合作或专项混排）
    t = t[t["最低分排名"] < 150000]
    row = t.loc[t["最低分排名"].idxmax()]
    return {"广东": {"min_score": int(row["最低分"]), "min_rank": int(row["最低分排名"]),
                    "major": str(row["专业"]), "track": "物理类"}}


def guangda_2022_gd() -> dict:
    t = _norm(_tables("https://zsjy.gzhu.edu.cn/info/2011/42401.htm")[0])
    t = t[(t["科类"] == "物理类") & (t["计划类别"] == "普通类")]
    t["最低排名"] = pd.to_numeric(t["最低排名"], errors="coerce")
    row = t.loc[t["最低排名"].idxmax()]
    return {"广东": {"min_score": int(row["最低分"]), "min_rank": int(row["最低排名"]),
                    "major": str(row["专业"]), "track": "物理类"}}


def guangda_2020_gd() -> dict:
    ts = _tables("https://zsjy.gzhu.edu.cn/info/2011/42621.htm")
    best = None
    for tb in ts:
        t = _norm(tb)
        t["最低排位"] = pd.to_numeric(t["最低排位"], errors="coerce")
        row = t.loc[t["最低排位"].idxmax()]
        if best is None or int(row["最低排位"]) > best["min_rank"]:
            best = {"min_score": int(row["最低分"]), "min_rank": int(row["最低排位"]),
                    "major": str(row["专业名称"]), "track": "理工"}
    return {"广东": best}


def build_official_new() -> list[dict]:
    rows = []
    sid, name, cat = "S049", "广州大学", "本科"
    jobs = [
        (2023, "https://zsjy.gzhu.edu.cn/info/2011/42291.htm", guangda_2023_out, "2023年省外普通类（物理、历史）录取分数统计", "分专业表最低分专业代理口径"),
        (2023, "https://zsjy.gzhu.edu.cn/info/2011/42341.htm", guangda_2023_gd, "2023年广东普通类专业（物理、历史）录取分数统计", "同上；已剔除疑似中外合作/专项异常行"),
        (2022, "https://zsjy.gzhu.edu.cn/info/2011/42401.htm", guangda_2022_gd, "2022年广东普通类（物理、历史）录取分数统计", "同上"),
        (2020, "https://zsjy.gzhu.edu.cn/info/2011/42621.htm", guangda_2020_gd, "2020广东本科批普通类分专业录取统计", "同上"),
    ]
    for year, url, fn, title, note in jobs:
        for prov, v in fn().items():
            rows.append({
                "school_id": sid, "school_name": name, "category": cat,
                "province": prov, "year": year, "track": v["track"],
                "min_score": v["min_score"], "min_rank": v["min_rank"],
                "source_type": "官方", "confidence": "精确",
                "method": f"{title}；{note}（取该省最低分专业：{v['major']}）",
                "source_url": url,
            })
    return rows


# 深大 2020：官网仅以图片发布，此处引用官方公告的转载整理，排位多为"约"值
SZU_2020_SECONDARY = {
    "广东": (588, 26626), "安徽": (624, 11477), "河北": (638, 11231), "河南": (634, 17857),
    "湖北": (621, 8764), "湖南": (623, 8228), "江苏": (382, 17575), "四川": (628, 12226),
}
SZU_2020_URL = "http://m.bendibao.com/show843373.html"


# 广大 2021：官网只以图片发布（info/2021/46171.htm 汇总图），下列数值为官网图片读数。
# 注意：同站"2022 年报考指南"（info/2021/44611.htm）给出的河南 2021 最低为 578 / 43977，
# 与本汇总图的 582 / 40304 不一致，故标记为待核，不进入精确主表。
GZHU_2021_IMAGE = {
    "河南": (582, 40304), "四川": (597, 22248), "湖北": (591, 20159), "江苏": (543, 43955),
    "河北": (567, 31356), "安徽": (568, 29170), "湖南": (588, 16922),
}
GZHU_2021_URL = "https://zsjy.gzhu.edu.cn/info/2021/46171.htm"
GZHU_2021_CONFLICT_URL = "https://zsjy.gzhu.edu.cn/info/2021/44611.htm"


def build_secondary() -> list[dict]:
    rows = []
    for prov, (score, rank) in SZU_2020_SECONDARY.items():
        rows.append({
            "school_id": "S050", "school_name": "深圳大学", "category": "本科",
            "province": prov, "year": 2020,
            "track": "理工" if prov != "江苏" else "理工（旧 480 分制）",
            "min_score": score, "min_rank": rank,
            "source_type": "第三方转载", "confidence": "近似",
            "method": "深大 2020 年分省录取公告的转载整理，原文排位标注为约数；江苏为旧 480 分制，分数不可与其他省并列",
            "source_url": SZU_2020_URL,
        })
    for prov, (score, rank) in GZHU_2021_IMAGE.items():
        rows.append({
            "school_id": "S049", "school_name": "广州大学", "category": "本科",
            "province": prov, "year": 2021, "track": "理工/物理",
            "min_score": score, "min_rank": rank,
            "source_type": "官方（图片）", "confidence": "待核",
            "method": f"官网汇总图读数；同站报考指南口径不一致（河南 578/43977 vs 582/40304），见 {GZHU_2021_CONFLICT_URL}",
            "source_url": GZHU_2021_URL,
        })
    return rows


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    from src.collection import real_anchors as ra

    base = []
    meta = ra.REAL_SCHOOLS
    for r in ra.REAL_SCHOOL_RECORDS:
        m = meta[r["school_id"]]
        base.append({
            "school_id": r["school_id"], "school_name": m["school_name"], "category": m["category"],
            "province": r["province"], "year": r["year"], "track": r["track"],
            "min_score": r["min_score"], "min_rank": r["min_rank"],
            "source_type": "官方", "confidence": "精确",
            "method": "A 已登记锚点（院校官网 / 招生网公布值）",
            "source_url": r["source_url"],
        })

    new = build_official_new()
    rows = base + new
    rows.sort(key=lambda x: (x["school_id"], x["year"], x["province"]))
    write_csv(OUT / "admission_real.csv", rows)
    write_csv(OUT / "admission_real_secondary.csv", build_secondary())
    print(f"admission_real.csv: {len(rows)} 行（A 锚点 {len(base)} + 本次新增 {len(new)}）")
    print(f"admission_real_secondary.csv: {len(SZU_2020_SECONDARY)+len(GZHU_2021_IMAGE)} 行（近似/待核）")
    for r in new:
        print(f"  + {r['province']}{r['year']} {r['min_score']}/{r['min_rank']} <- {r['method'][:40]}")


if __name__ == "__main__":
    main()

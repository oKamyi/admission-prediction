# -*- coding: utf-8 -*-
"""
解析浙江省教育考试院《普通类第一段平行投档分数线表》xls（2022 文字型表格），
定位本项目 33 校，抽取一段院校级最低分/最低位次。

表列：学校代号 / 学校名称 / 专业代号 / 专业名称 / 计划数 / 分数线 / 位次。

口径：
- 仅取普通类一段；院校级最低 = 普通类有效专业里位次最大（分最低）那条。
- 排除：中外合作/国际班/定向/专项/只招性别/艺术体育/民族班/预科；独立学院、异地校区校层排除。
- 含括号地名的校区校（如哈深）只按全称+地名匹配，避免被本部/威海 core 误并。
- 仅产出 audit 明细，不直接写主表。

用法：
    python3 src/collection/parse_zj_xls.py 2022
"""
import csv
import re
import sys
import unicodedata
from pathlib import Path

import xlrd

ROOT = Path(__file__).resolve().parents[2]

TARGETS = {
    "S002": "华南理工大学", "S003": "哈尔滨工业大学(深圳)", "S004": "武汉大学",
    "S011": "暨南大学", "S012": "华南师范大学", "S013": "武汉理工大学",
    "S014": "华南农业大学", "S015": "广州中医药大学", "S016": "合肥工业大学",
    "S017": "苏州大学", "S018": "郑州大学", "S019": "湖南师范大学",
    "S020": "西南交通大学", "S021": "安徽大学", "S022": "南京师范大学",
    "S023": "宁波大学", "S024": "河北工业大学", "S025": "南京理工大学",
    "S031": "广东工业大学", "S032": "广州医科大学", "S033": "东莞理工学院",
    "S034": "佛山大学", "S035": "五邑大学", "S036": "广东财经大学",
    "S037": "广东外语外贸大学", "S038": "汕头大学", "S039": "广东金融学院",
    "S040": "浙江工业大学", "S041": "长沙理工大学", "S042": "山东科技大学",
    "S043": "武汉科技大学", "S044": "江苏大学", "S045": "安徽理工大学",
}

# 更名旧称别名
ALIAS = {"S034": ["佛山科学技术学院"]}

SCHOOL_EXCLUDE = [
    "独立学院", "民办学校", "之江学院", "京江学院", "泰州学院", "中北学院",
    "紫金学院", "珠江学院", "泰州科技学院", "现代经济管理学院", "东方学院",
    "行知学院", "红山学院", "天府学院", "浙研院", "宣城校区", "威海",
    "苏州校区", "保定校区", "秦皇岛校区", "分校区", "职业技术学院",
]

MAJOR_EXCLUDE = [
    "中外合作", "国际班", "国际合作", "定向", "专项", "只招男生", "只招女生",
    "艺术类", "体育类", "民族班", "预科", "合作办学",
]


def norm(s):
    return unicodedata.normalize("NFKC", str(s)).replace(" ", "").strip()


def core(name):
    return re.sub(r"[（(].*?[)）]", "", name).strip()


def loc_of(name):
    """取目标名括号内的地名/限定词，如 哈尔滨工业大学(深圳) -> 深圳。"""
    m = re.search(r"[（(]([^（）()]+)[)）]", name)
    return m.group(1).strip() if m else ""


def main():
    year = sys.argv[1] if len(sys.argv) > 1 else "2022"
    xls = ROOT / f"data/raw/zy/zhejiang_{year}.xls"
    audit = ROOT / f"data/real/_audit/zhejiang_{year}_exam_audit.csv"

    book = xlrd.open_workbook(str(xls))
    sh = book.sheet_by_index(0)

    # 按校名聚合专业
    schools = {}
    for r in range(1, sh.nrows):
        code = str(sh.cell_value(r, 0)).strip()
        name = str(sh.cell_value(r, 1)).strip()
        major = str(sh.cell_value(r, 3)).strip()
        score = str(sh.cell_value(r, 5)).strip()
        rank = str(sh.cell_value(r, 6)).strip()
        if not name or not rank:
            continue
        schools.setdefault(name, {"code": code, "majors": []})
        def _int(v):
            v = str(v).strip()
            try:
                return str(int(float(v)))
            except (ValueError, TypeError):
                return v
        schools[name]["majors"].append({"major": major, "score": _int(score), "rank": _int(rank)})

    out_rows, summary = [], []
    for sid, tname in TARGETS.items():
        tcore = core(tname)
        tloc = loc_of(tname)
        aliases = ALIAS.get(sid, [])
        hits = []
        for name, sch in schools.items():
            if any(k in name for k in SCHOOL_EXCLUDE):
                continue
            ncore = core(name)
            if tloc:
                # 校区校：core 相等且表内名含目标地名
                if ncore == tcore and tloc in name:
                    hits.append(sch)
            elif ncore == tcore or any(core(a) == ncore for a in aliases):
                hits.append(sch)
        if not hits:
            summary.append((sid, tname, "未命中", 0, ""))
            continue

        majors = []
        for sch in hits:
            majors += sch["majors"]
        valid = [m for m in majors if not any(k in m["major"] for k in MAJOR_EXCLUDE) and m["rank"]]
        valid.sort(key=lambda m: int(float(m["rank"])))
        if valid:
            worst = valid[-1]
            out_rows.append({
                "sid": sid, "school": tname, "code": hits[0]["code"],
                "avg_score": "", "min_score": worst["score"], "min_rank": worst["rank"],
                "worst_major": worst["major"], "n_major": len(majors),
                "n_valid": len(valid),
                "n_excluded": sum(1 for m in majors if any(k in m["major"] for k in MAJOR_EXCLUDE)),
            })
            summary.append((sid, tname, f"命中{len(hits)}校", len(valid),
                            f"{worst['score']}/{worst['rank']} {worst['major']}"))
        else:
            summary.append((sid, tname, "命中但无有效一段专业", 0, ""))

    audit.parent.mkdir(parents=True, exist_ok=True)
    fields = ["sid", "school", "code", "avg_score", "min_score", "min_rank",
              "worst_major", "n_major", "n_valid", "n_excluded"]
    with open(audit, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(out_rows)

    print(f"[{year}] 表内院校数: {len(schools)}")
    print("=" * 78)
    for sid, tname, status, n, note in summary:
        print(f"{sid} {tname:<12} {status:<16} 有效专业{n:<3} {note}")
    print("=" * 78)
    print(f"明细已写出: {audit.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

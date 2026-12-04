# -*- coding: utf-8 -*-
"""
安徽 2026 物理科目组合本科批投档表（17 张扫描长图）RapidOCR 解析草稿。

背景：该表为无文字层扫描件、带蓝色斜水印，Mac 侧不部署 OCR 重型环境；
本脚本需在装有 rapidocr-onnxruntime / onnxruntime / opencv-python / pillow 的
Windows OCR 环境运行（DESKTOP-0PKTT2L）。仅产出草稿 audit 与原始行，
命中目标校的分数/位次必须再裁切放大读图复核，确认后人工抄入
data/real/_audit/anhui_2026_exam_audit.csv，再由 backfill_ah_2026.py 回填主表。

口径：
- 院校级最低 = 普通类专业组中位次(rank)最大（最靠后/分最低）的那条；
- 排除：中外合作/联合培养/国际班/合作办学/国家专项/地方专项/高校专项/定向/预科/异地校区；
- 独立学院后缀、大学/学院后缀不一致的行不并入主校；未投档行（--）跳过。

用法（OCR 环境）：
    python3 src/collection/fetch_ah_2026_images.py   # 先下载原图
    python3 src/collection/parse_ah_2026_ocr.py
"""
import csv
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
IMGDIR = ROOT / "data/real/_raw/ah_2026/imgs"
OUTDIR = ROOT / "data/real/_raw/ah_2026"

# sid -> (展示名, 别名列表, 必须包含词, 校区排除词)
TARGETS = {
    "S002": ("华南理工大学", [], "", []),
    "S003": ("哈尔滨工业大学(深圳)", ["哈工大(深圳)"], "深圳", ["威海", "秦皇岛", "本部"]),
    "S004": ("武汉大学", [], "", []),
    "S011": ("暨南大学", [], "", []),
    "S012": ("华南师范大学", [], "", []),
    "S013": ("武汉理工大学", [], "", []),
    "S014": ("华南农业大学", [], "", []),
    "S015": ("广州中医药大学", [], "", []),
    "S016": ("合肥工业大学", [], "", ["宣城校区", "宣城"]),
    "S017": ("苏州大学", [], "", []),
    "S018": ("郑州大学", [], "", []),
    "S019": ("湖南师范大学", [], "", []),
    "S020": ("西南交通大学", [], "", ["峨眉", "唐山"]),
    "S021": ("安徽大学", [], "", []),
    "S022": ("南京师范大学", [], "", []),
    "S023": ("宁波大学", [], "", []),
    "S024": ("河北工业大学", [], "", []),
    "S025": ("南京理工大学", [], "", []),
    "S031": ("广东工业大学", [], "", []),
    "S032": ("广州医科大学", [], "", []),
    "S033": ("东莞理工学院", [], "", []),
    "S034": ("佛山大学", ["佛山科学技术学院"], "", []),
    "S035": ("五邑大学", [], "", []),
    "S036": ("广东财经大学", [], "", []),
    "S037": ("广东外语外贸大学", [], "", []),
    "S038": ("汕头大学", [], "", []),
    "S039": ("广东金融学院", [], "", []),
    "S040": ("浙江工业大学", [], "", []),
    "S041": ("长沙理工大学", [], "", []),
    "S042": ("山东科技大学", [], "", []),
    "S043": ("武汉科技大学", [], "", []),
    "S044": ("江苏大学", [], "", []),
    "S045": ("安徽理工大学", [], "", []),
}

EXCL_KW = ["中外合作", "联合培养", "国际班", "国际合作", "合作办学", "学分互认",
           "国家专项", "地方专项", "高校专项", "定向", "预科", "民族班"]

# 独立学院 / 民办学院后缀（出现即视为非主校）
COLLEGE_SUFFIX_EXCL = ["科学技术学院", "应用技术学院", "中北学院", "泰州学院", "紫金学院",
    "金城学院", "通达学院", "康达学院", "金审学院", "浦江学院", "红山学院", "仁济学院",
    "海源学院", "东昌学院", "四方学院", "锦江学院", "天平学院", "贤达", "天华学院",
    "杏林学院", "海华学院", "医疗学院", "临床医学院", "现代经济管理学院", "镐京学院",
    "海都学院", "师园学院", "津桥学院", "珠江学院", "宝德学院", "滨江学院",
    "信息工程学院", "邮电与信息工程学院", "科技学院", "外国语学院", "商务学院",
    "工商学院", "城市学院", "工程学院", "文理学院", "传媒学院", "美术学院"]

# 列 x 分界（原图 888 宽，实测）
X_CODE = 70
X_NAME = 280
X_MAJOR = 700
X_PLAN = 760
X_SCORE = 805


def norm(s):
    return unicodedata.normalize("NFKC", s).strip()


def core(name):
    return re.sub(r"[（(].*?[)）]", "", name).replace(" ", "").strip()


def match_target(name, major):
    n = norm(name)
    nc = core(n)
    for sid, (disp, aliases, must, campus_excl) in TARGETS.items():
        if must and must not in n:
            continue
        if any(c in n for c in campus_excl):
            continue
        if any(k in major for k in EXCL_KW):
            return sid, False, "排除专业组"
        cands = [core(disp)] + [core(a) for a in aliases]
        if any(suf in n for suf in COLLEGE_SUFFIX_EXCL):
            continue
        # 大学/学院后缀一致性：主校为“大学”，行名不得是“学院”结尾
        if disp.endswith("大学") and nc.endswith("学院"):
            continue
        if nc in cands:
            return sid, True, ""
    return None, False, ""


def blocks_to_rows(blocks):
    """按 y 聚类成行，行内按 x 排序，返回每行 block 列表。"""
    blocks.sort(key=lambda b: b["y"])
    rows = []
    for b in blocks:
        if rows and abs(b["y"] - rows[-1][0]) <= 8:
            rows[-1][1].append(b)
            rows[-1] = (rows[-1][0], rows[-1][1])
        else:
            rows.append((b["y"], [b]))
    out = []
    for _, bs in rows:
        bs.sort(key=lambda b: b["x0"])
        out.append(bs)
    return out


def split_row(bs):
    rec = {"code": "", "name": "", "major": "", "plan": "", "score": "", "rank": "", "text": ""}
    for b in bs:
        t = norm(b["text"])
        if not t:
            continue
        rec["text"] += " " + t
        if b["x1"] <= X_CODE and re.fullmatch(r"\d{4}", t):
            rec["code"] = t
        elif b["x0"] < X_NAME and b["x1"] <= X_MAJOR:
            rec["name"] = (rec["name"] + t) if rec["name"] else t
        elif b["x0"] >= X_CODE and b["x0"] < X_MAJOR:
            rec["major"] += t
        elif b["x0"] >= X_MAJOR and b["x0"] < X_PLAN:
            rec["plan"] = rec["plan"] or t
        elif b["x0"] >= X_PLAN and b["x0"] < X_SCORE:
            rec["score"] = rec["score"] or t
        elif b["x0"] >= X_SCORE:
            rec["rank"] = t
    return rec


def main():
    try:
        from rapidocr_onnxruntime import RapidOCR
    except ImportError:
        raise SystemExit(
            "未安装 rapidocr-onnxruntime；请在装有 OCR 依赖的 Windows 环境运行本脚本，"
            "Mac 侧不部署 OCR 重型环境。"
        )

    OUTDIR.mkdir(parents=True, exist_ok=True)
    ocr = RapidOCR()
    groups = {}
    all_rows = []

    imgs = sorted(IMGDIR.glob("ah26_*.jpg"))
    if not imgs:
        raise SystemExit(f"未在 {IMGDIR} 找到 ah26_*.jpg，请先运行 fetch_ah_2026_images.py")

    for img in imgs:
        result, _ = ocr(str(img))
        if not result:
            continue
        blocks = []
        for box, text, score in result:
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            blocks.append({
                "x0": min(xs), "x1": max(xs), "y": round((min(ys) + max(ys)) / 2, 1),
                "text": text, "score": round(float(score), 3),
            })
        for bs in blocks_to_rows(blocks):
            rec = split_row(bs)
            rec["img"] = img.name
            rec["y"] = bs[0]["y"]
            all_rows.append(rec)
            if len(rec["name"]) < 4:
                continue
            sid, ok, note = match_target(rec["name"], rec["major"])
            if sid:
                rec["sid"] = sid
                rec["note"] = note
                rec["ok"] = ok
                groups.setdefault(sid, []).append(rec)

    with open(OUTDIR / "raw_lines.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["img", "y", "code", "name", "major", "plan", "score", "rank"])
        w.writeheader()
        for r in all_rows:
            w.writerow({k: r.get(k, "") for k in w.fieldnames})

    rows_out = []
    for sid, recs in groups.items():
        disp = TARGETS[sid][0]
        valid = [r for r in recs if r["ok"]]
        if valid:
            best = max(valid, key=lambda r: int(re.sub(r"\D", "", r["rank"]) or 0))
            rows_out.append({
                "sid": sid, "school": disp, "code": best["code"],
                "group": best["major"], "min_score": re.sub(r"\D", "", best["score"]),
                "min_rank": re.sub(r"\D", "", best["rank"]),
                "note": best["note"], "img": best["img"], "y": best["y"],
                "alt_groups": len(valid),
            })
        else:
            rows_out.append({
                "sid": sid, "school": disp, "code": "", "group": "",
                "min_score": "", "min_rank": "", "note": "仅命中排除组/未投档",
                "img": "", "y": "", "alt_groups": 0,
            })

    rows_out.sort(key=lambda r: r["sid"])
    with open(OUTDIR / "ah2026_audit_draft.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["sid", "school", "code", "group", "min_score",
                                           "min_rank", "note", "img", "y", "alt_groups"])
        w.writeheader()
        w.writerows(rows_out)

    hit = [r for r in rows_out if r["min_rank"]]
    miss = [r for r in rows_out if not r["min_rank"]]
    print(f"目标 {len(TARGETS)} 校；命中 {len(hit)}；未命中/排除 {len(miss)}")
    print("=" * 72)
    for r in hit:
        print(f"[命中] {r['sid']} {r['school']:<16} {r['min_score']}/{r['min_rank']}  "
              f"{r['img']} y={r['y']} 组={r['alt_groups']}")
    print("-" * 72)
    for r in miss:
        print(f"[未中] {r['sid']} {r['school']:<16} {r['note']}")
    missing = [sid for sid in TARGETS if sid not in groups]
    if missing:
        print("-" * 72)
        print("OCR 全文未出现校名：", ", ".join(f"{s} {TARGETS[s][0]}" for s in missing))
    print("=" * 72)
    print("草稿已写入 data/real/_raw/ah_2026/；命中行须裁切放大读图复核后再抄入 _audit。")


if __name__ == "__main__":
    main()

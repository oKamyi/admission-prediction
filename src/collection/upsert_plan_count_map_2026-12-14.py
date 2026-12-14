"""2026-12-14 一次性 upsert：370 个训练键 A 口径 + 深大广东 2022–2026。

C（xinlanzi）已在 PR#17 review / Issue#12 评论中批准：
1. 370 个训练键写入 ``plan_count_rebuild_A.csv`` 的 A 口径值；
2. ``plan_count_map.csv`` 增加断点、复核和备注列；
3. 深大广东只新增 2022–2026 五格，2021 保持 null、不写入 map；
4. 9 行旧 map 与当前官方表重算残差写入 ``revision_review``，其余为 ``none``。

默认 dry-run；确认输出后加 ``--apply`` 才会覆盖正式 map。脚本不做 commit/push。
"""
from __future__ import annotations

import argparse
import csv
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAP_PATH = ROOT / "data" / "real" / "plan_count_map.csv"
STAGING_PATH = ROOT / "data" / "real" / "plan_count_upsert_370_staging_2026-12-14.csv"
REBUILD_PATH = ROOT / "data" / "real" / "plan_count_rebuild_A.csv"

OLD_FIELDS = ["school_id", "province", "year", "plan_count", "source_url"]
NEW_FIELDS = OLD_FIELDS + [
    "plan_count_break",
    "break_type",
    "revision_review",
    "plan_count_note",
]

RESIDUAL_CODE = "old_map_vs_current_official_reparse_residual"
GD2023_CODE = "gd2023_physics_segment_contamination"

# C 2026-12-14 批准的深大广东五格。2021 第三方镜像值不进 map。
SZU_GD_2022_2026 = [
    {
        "year": "2022",
        "plan_count": "3163",
        "raw_total": "3333",
        "special_removed": "170",
        "cooperative": "190",
        "source_file": "data/raw/gd/gd_2022_wuli.pdf",
        "source_url": "",
        "source_note": "本地广东物理类投档表 PDF；公开来源 URL 未登记。",
        "extra_note": "",
    },
    {
        "year": "2023",
        "plan_count": "3098",
        "raw_total": "3293",
        "special_removed": "195",
        "cooperative": "180",
        "source_file": "data/raw/gd/gd_2023_wuli.pdf",
        "source_url": "https://eea.gd.gov.cn/news/content/post_4221647.html",
        "source_note": "广东省教育考试院本科批次投档情况新闻页；页内 zip 为原始附件。",
        "extra_note": "旧解析把物理本科段后拼接的历史/艺术/体育段计入，已按物理本科段修正。",
    },
    {
        "year": "2024",
        "plan_count": "3141",
        "raw_total": "3336",
        "special_removed": "195",
        "cooperative": "180",
        "source_file": "data/raw/gd/gd_2024_wuli.pdf",
        "source_url": "https://gaokao.eol.cn/guang_dong/dongtai/202407/W020240722410276031468.pdf",
        "source_note": "第三方镜像：中国教育在线转载广东省教育考试院物理类投档表；原始域名非考试院。",
        "extra_note": "",
    },
    {
        "year": "2025",
        "plan_count": "3287",
        "raw_total": "3485",
        "special_removed": "198",
        "cooperative": "180",
        "source_file": "data/raw/gd/gd_2025_wuli.pdf",
        "source_url": "https://eea.gd.gov.cn/attachment/0/585/585886/4746781.pdf",
        "source_note": "广东省教育考试院官方物理类投档表。",
        "extra_note": "旧口头/浏览器值 3064 未按 A 口径加回中外合作等本科批专业组，已作废。",
    },
    {
        "year": "2026",
        "plan_count": "3351",
        "raw_total": "3561",
        "special_removed": "210",
        "cooperative": "180",
        "source_file": "data/raw/gd/gd_2026_wuli.pdf",
        "source_url": "https://eea.gd.gov.cn/attachment/0/620/620025/4926622.pdf",
        "source_note": "广东省教育考试院官方物理类投档表。",
        "extra_note": "旧口头/浏览器值 3136 未按 A 口径加回中外合作等本科批专业组，已作废。",
    },
]


def key(row: dict[str, str]) -> tuple[str, str, str]:
    return row["school_id"].strip(), row["province"].strip(), str(row["year"]).strip()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def review_code(value: str) -> str:
    """C 要求正式 map 只保留 9 行残差代码；其他审计说明不进 revision_review。"""
    value = (value or "").strip()
    if value.startswith(RESIDUAL_CODE):
        return RESIDUAL_CODE
    return "none"


def build_370_note(staging: dict[str, str], rebuild: dict[str, str]) -> str:
    special = (rebuild.get("plan_special_removed") or "0").strip() or "0"
    parts = [
        f"本科批物理类全量；专项计划整表剔除（剔除 {special}）",
    ]
    source_file = (staging.get("source_file") or "").strip()
    source_url = (staging.get("source_url") or "").strip()
    if source_file:
        parts.append(f"本地原始表：{source_file}")
    if source_url:
        parts.append(f"来源URL：{source_url}")
    break_note = (staging.get("break_note") or "").strip()
    if break_note:
        parts.append(break_note)
    review_long = (staging.get("revision_review") or "").strip()
    if review_long.startswith(RESIDUAL_CODE):
        parts.append("旧 map 与当前官方表重算存在残差，需按原始投档表/来源 URL 复核。")
    elif review_long.startswith("zhejiang_keyword_rule"):
        # 浙江关键词规则说明保留在 note；正式 revision_review 仍为 none。
        parts.append(review_long)
    # confirmed_parser_correction 已由 break_note 表达，不重复写入 note。
    return "；".join(parts)


def build_szu_note(item: dict[str, str]) -> str:
    parts = [
        "本科批物理类全量",
        f"含中外合作 {item['cooperative']}",
        f"地方专项 {item['special_removed']} 整组剔除",
        f"raw={item['raw_total']}",
        f"本地原始表：{item['source_file']}",
    ]
    if item["source_url"]:
        parts.append(f"来源URL：{item['source_url']}")
    if item["source_note"]:
        parts.append(item["source_note"])
    if item["extra_note"]:
        parts.append(item["extra_note"])
    return "；".join(parts)


def validate_source_files(rows: list[dict[str, str]], label: str) -> list[str]:
    missing: list[str] = []
    for row in rows:
        rel = (row.get("source_file") or "").strip()
        if rel and not (ROOT / rel).exists():
            missing.append(f"{label} {key(row)}: {rel}")
    return missing


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="实际写入 map；默认仅 dry-run")
    args = parser.parse_args()

    if not MAP_PATH.exists():
        raise SystemExit(f"缺少正式 map：{MAP_PATH}")
    if not STAGING_PATH.exists() or not REBUILD_PATH.exists():
        raise SystemExit("缺少 370 staging 或 rebuild 审计表")

    original_bytes = MAP_PATH.read_bytes()
    original_md5 = hashlib.md5(original_bytes).hexdigest()
    # 原 map 为 CRLF；最小 diff 原则下保留原换行，不做无意义的全文件换行转换。
    line_terminator = "\r\n" if b"\r\n" in original_bytes else "\n"
    map_rows = read_csv(MAP_PATH)
    staging_rows = read_csv(STAGING_PATH)
    rebuild_rows = read_csv(REBUILD_PATH)

    if map_rows and list(map_rows[0].keys()) != OLD_FIELDS:
        raise SystemExit(
            "正式 map 字段不是预期的 5 列；为避免覆盖已有断点列，脚本停止："
            f"{list(map_rows[0].keys())}"
        )
    if len(staging_rows) != 370:
        raise SystemExit(f"staging 应为 370 行，实际 {len(staging_rows)}")

    rebuild_by_key = {key(r): r for r in rebuild_rows}
    staging_by_key: dict[tuple[str, str, str], dict[str, str]] = {}
    for row in staging_rows:
        k = key(row)
        if k in staging_by_key:
            raise SystemExit(f"staging 键重复：{k}")
        staging_by_key[k] = row

    map_by_key = {key(r): r for r in map_rows}
    if len(map_by_key) != len(map_rows):
        raise SystemExit("正式 map 存在重复键，停止 upsert")

    errors: list[str] = []
    updated: list[tuple[dict[str, str], dict[str, str]]] = []
    for k, st in staging_by_key.items():
        if k not in map_by_key:
            errors.append(f"370 键不在正式 map：{k}")
            continue
        cur = map_by_key[k]
        if cur["plan_count"].strip() != st["old_plan_count"].strip():
            errors.append(
                f"旧值不一致 {k}: map={cur['plan_count']} staging={st['old_plan_count']}"
            )
        if not st["new_plan_count"].strip().isdigit():
            errors.append(f"新值非整数 {k}: {st['new_plan_count']}")
        updated.append((cur, st))

    szu_inserted: list[dict[str, str]] = []
    for item in SZU_GD_2022_2026:
        k = ("S050", "广东", item["year"])
        if k in map_by_key:
            errors.append(f"深大目标键已存在，脚本不覆盖：{k} -> {map_by_key[k]['plan_count']}")
            continue
        szu_inserted.append(item)

    missing_files = validate_source_files(staging_rows, "staging")
    missing_files += validate_source_files(
        [{"source_file": x["source_file"]} for x in SZU_GD_2022_2026], "SZU"
    )
    errors.extend(missing_files)

    if errors:
        print("校验失败，未写入：")
        for e in errors:
            print(" -", e)
        raise SystemExit(1)

    # 先给所有既有行补默认列；随后只更新 370 个训练键。
    for row in map_rows:
        row.setdefault("plan_count_break", "0")
        row.setdefault("break_type", "none")
        row.setdefault("revision_review", "none")
        row.setdefault("plan_count_note", "")

    total_old = total_new = 0
    break_count = review_count = 0
    for cur, st in updated:
        k = key(cur)
        rebuild = rebuild_by_key.get(k, {})
        old = int(st["old_plan_count"])
        new = int(st["new_plan_count"])
        total_old += old
        total_new += new
        break_flag = "1" if st.get("plan_count_break") == "1" else "0"
        break_type = st.get("break_type", "none") if break_flag == "1" else "none"
        review = review_code(st.get("revision_review", ""))
        cur["plan_count"] = str(new)
        if not cur.get("source_url", "").strip() and st.get("source_url", "").strip():
            cur["source_url"] = st["source_url"].strip()
        cur["plan_count_break"] = break_flag
        cur["break_type"] = break_type
        cur["revision_review"] = review
        cur["plan_count_note"] = build_370_note(st, rebuild)
        break_count += break_flag == "1"
        review_count += review == RESIDUAL_CODE

    for item in szu_inserted:
        map_rows.append(
            {
                "school_id": "S050",
                "province": "广东",
                "year": item["year"],
                "plan_count": item["plan_count"],
                "source_url": item["source_url"],
                "plan_count_break": "0",
                "break_type": "none",
                "revision_review": "none",
                "plan_count_note": build_szu_note(item),
            }
        )

    map_rows.sort(key=key)

    print(f"原 map：{len(map_by_key)} 行，MD5={original_md5}")
    print(f"更新 370 键：old={total_old} new={total_new} delta={total_new-total_old:+d}")
    print(f"断点：{break_count}；残差复核：{review_count}")
    print(f"新增深大广东：{len(szu_inserted)} 行 -> "
          + ", ".join(f"{x['year']}={x['plan_count']}" for x in szu_inserted))
    print(f"upsert 后：{len(map_rows)} 行")

    if not args.apply:
        print("\nDry-run 完成，未写文件。确认后加 --apply。")
        return

    with MAP_PATH.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=NEW_FIELDS,
                                lineterminator=line_terminator)
        writer.writeheader()
        writer.writerows(map_rows)

    new_md5 = md5(MAP_PATH)
    print(f"已写入：{MAP_PATH}")
    print(f"新 MD5：{new_md5}")


if __name__ == "__main__":
    main()

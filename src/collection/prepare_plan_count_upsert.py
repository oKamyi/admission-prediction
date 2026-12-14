#!/usr/bin/env python3
"""Prepare the one-shot 370-key plan_count upsert staging file.

This script is deliberately dry-run only: it never overwrites
data/real/plan_count_map.csv or data/processed/panel_clean.csv. C required a
single upsert after the 370 rebuild and the SZU Guangdong six-cell evidence
are ready. SZU 2021/2023 remain unresolved, so this staging file contains only
the 370 training keys and excludes external SZU rows.
"""
from __future__ import annotations

import csv
import hashlib
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PANEL_CLEAN = ROOT / "data/processed/panel_clean.csv"
OLD_MAP = ROOT / "data/real/plan_count_map.csv"
DIFF_370 = ROOT / "data/real/plan_count_diff_370.csv"
OUT = ROOT / "data/real/plan_count_upsert_370_staging_2026-12-14.csv"

SOURCE_FILES = {
    ("广东", "2022"): "data/raw/gd/gd_2022_wuli.pdf",
    ("广东", "2023"): "data/raw/gd/gd_2023_wuli.pdf",
    ("广东", "2024"): "data/raw/gd/gd_2024_wuli.pdf",
    ("广东", "2025"): "data/raw/gd/gd_2025_wuli.pdf",
    ("广东", "2026"): "data/raw/gd/gd_2026_wuli.pdf",
    ("山东", "2022"): "data/raw/sd/sd_2022_touxdang.xls",
    ("山东", "2023"): "data/raw/sd/sd_2023_touxdang.xls",
    ("山东", "2024"): "data/raw/sd/sd_2024_touxdang.xls",
    ("山东", "2025"): "data/raw/sd/sd_2025_touxdang.xls",
    ("浙江", "2022"): "data/raw/zy/zhejiang_2022.xls",
    ("浙江", "2026"): "data/raw/zy/zhejiang_2026.xls",
}

# Only URLs already verified in docs/data-sources.md are filled here. Other
# years retain the local source file and an empty URL until the official URL
# is recovered; do not fabricate URLs.
SOURCE_URLS = {
    ("广东", "2025"): "https://eea.gd.gov.cn/attachment/0/585/585886/4746781.pdf",
    ("广东", "2026"): "https://eea.gd.gov.cn/attachment/0/620/620025/4926622.pdf",
}

FIELDS = [
    "school_id", "province", "year", "school_name",
    "old_plan_count", "new_plan_count", "delta", "pct_change",
    "source_file", "source_url",
    "plan_count_break", "break_type", "break_note",
    "revision_review", "status",
]


def read_csv(path: Path):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def main() -> None:
    panel = read_csv(PANEL_CLEAN)
    old_map = read_csv(OLD_MAP)
    diff = read_csv(DIFF_370)

    observed = {
        (r["school_id"], r["province"], r["year"])
        for r in panel
        if (r.get("plan_count") or "").strip()
    }
    map_index = {
        (r["school_id"], r["province"], r["year"]): r
        for r in old_map
    }
    diff_index = {
        (r["school_id"], r["province"], r["year"]): r
        for r in diff
    }

    if len(observed) != 370:
        raise SystemExit(f"panel_clean observed plan_count={len(observed)}, expected 370")
    if set(diff_index) != observed:
        missing = sorted(observed - set(diff_index))
        extra = sorted(set(diff_index) - observed)
        raise SystemExit(f"370 key mismatch; missing={missing[:5]} extra={extra[:5]}")
    if any(k not in map_index for k in observed):
        raise SystemExit("Some observed keys are absent from plan_count_map.csv")

    rows = []
    by_py = defaultdict(lambda: {"n": 0, "old": 0, "new": 0, "break": 0})
    for key in sorted(observed):
        d = diff_index[key]
        old = int(d["old_map"])
        new = int(d["plan_A"])
        prov, year = key[1], key[2]
        source_file = SOURCE_FILES.get((prov, year), "")
        source_url = SOURCE_URLS.get((prov, year), "")
        if not source_file or not (ROOT / source_file).exists():
            raise SystemExit(f"Missing local source for {key}: {source_file}")

        rows.append({
            "school_id": key[0],
            "province": prov,
            "year": year,
            "school_name": d.get("school_name", ""),
            "old_plan_count": old,
            "new_plan_count": new,
            "delta": new - old,
            "pct_change": d.get("pct_change", ""),
            "source_file": source_file,
            "source_url": source_url,
            "plan_count_break": d.get("plan_count_break", "0"),
            "break_type": d.get("break_type", "none"),
            "break_note": d.get("break_note", ""),
            "revision_review": d.get("revision_review", "none"),
            "status": d.get("status", ""),
        })
        agg = by_py[(prov, year)]
        agg["n"] += 1
        agg["old"] += old
        agg["new"] += new
        agg["break"] += int(d.get("plan_count_break", "0"))

    with OUT.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    print(f"old map MD5: {md5(OLD_MAP)}")
    print(f"panel_clean MD5: {md5(PANEL_CLEAN)}")
    print(f"staging: {OUT.relative_to(ROOT)} ({len(rows)} rows)")
    print(f"old total={sum(r['old_plan_count'] for r in rows)} "
          f"new total={sum(r['new_plan_count'] for r in rows)} "
          f"delta={sum(r['delta'] for r in rows):+d}")
    print("by province-year:")
    for (prov, year), agg in sorted(by_py.items()):
        print(f"  {prov}{year}: n={agg['n']} old={agg['old']} new={agg['new']} "
              f"delta={agg['new']-agg['old']:+d} breaks={agg['break']}")
    missing_url = sum(1 for r in rows if not r["source_url"])
    print(f"rows without verified remote URL: {missing_url} "
          "(local source_file is present; do not fabricate URL)")
    print("Not applied: plan_count_map.csv and panel_clean.csv remain unchanged.")
    print("Excluded pending SZU Guangdong 2021/2023 evidence: S050 Guangdong six cells.")


if __name__ == "__main__":
    main()

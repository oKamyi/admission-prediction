"""C 模块 · 训练 / 验证 / 测试集划分

输入：B 交付的特征表（../B-private/features/features_train.csv、features_external.csv）
输出：../B-private/splits/ 下的三份行级数据 + 学校级划分表 + manifest

划分原则
--------
1. 测试集固定为 B 留出的三所外部验证校（S001 中山、S049 广大、S050 深大），共 114 条，
   任何环节都不参与预处理拟合、特征选择、调参与训练。
2. 验证集只能在 44 所训练校里按整校留出，不能按行随机抽。
   同一所学校的记录共享 teacher_count、student_count、category、pc1，按行随机切会让
   同校记录同时出现在两侧，验证集分数会系统性偏高。
3. 留出校按 (院校层次 × 年份覆盖形态) 分层，同一层内按中位位次等距抽取，
   保证验证集在各层次、各年份形态、各位次区间上都有代表。
4. 训练校内部再给一份 5 折分组编号（GroupKFold 等价，按校整组切、按层次分层），
   供调参阶段交叉验证；验证集只用于选定模型后一次性评分，避免在 10 所学校上反复调参。

复跑：
    python -m src.modeling.split_data
    python -m src.modeling.split_data --val-size 12 --seed 20261210
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
FEATURES_DIR = REPO_ROOT.parent / "B-private" / "features"
DEFAULT_OUT = REPO_ROOT.parent / "B-private" / "splits"
PANEL_PATH = REPO_ROOT / "data" / "processed" / "panel_from_mongo.csv"

CATEGORY_ORDER = ["985", "211", "双一流", "本科"]


def _category_order(schools: pd.DataFrame) -> list[str]:
    """按 CATEGORY_ORDER 排序；层次里出现未登记的取值时排到最后，绝不静默跳过。"""
    present = [str(c) for c in schools["category"].dropna().unique()]
    known = [c for c in CATEGORY_ORDER if c in present]
    unknown = sorted(c for c in present if c not in CATEGORY_ORDER)
    return [*known, *unknown]


def _load_inputs(features_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    train_pool = pd.read_csv(features_dir / "features_train.csv")
    test = pd.read_csv(features_dir / "features_external.csv")
    for name, df in (("train", train_pool), ("external", test)):
        keys = ["school_id", "province", "year"]
        dup = int(df.duplicated(keys).sum())
        if dup:
            raise ValueError(f"{name} 存在 {dup} 个重复主键，先回到 B 的交接文档核对")
        if df["min_rank"].isna().any():
            raise ValueError(f"{name} 的 min_rank 有缺失")
    overlap = set(train_pool["school_id"]) & set(test["school_id"])
    if overlap:
        raise ValueError(f"训练池与测试集学校冲突：{sorted(overlap)}")
    return train_pool, test


def _school_table(df: pd.DataFrame) -> pd.DataFrame:
    """一行一所学校。年级特征在同校内恒定，这里直接取首值做核对。"""
    grouped = df.groupby("school_id")
    table = pd.DataFrame(
        {
            "school_id": sorted(df["school_id"].unique()),
        }
    ).set_index("school_id")
    table["category"] = grouped["category"].first()
    table["n_rows"] = grouped["min_rank"].size()
    table["n_provinces"] = grouped["province"].nunique()
    table["n_years"] = grouped["year"].nunique()
    table["years"] = grouped["year"].apply(lambda s: ",".join(map(str, sorted(s.unique()))))
    table["median_min_rank"] = grouped["min_rank"].median()
    table["teacher_count"] = grouped["teacher_count"].first()
    table["student_count"] = grouped["student_count"].first()
    table["year_pattern"] = table["n_years"].map(lambda n: "single" if n == 1 else "multi")
    return table.reset_index()


def _allocate(strata: list[tuple[str, str, int]], target: int) -> dict[tuple[str, str], int]:
    """按层内学校数的比例分配留出名额，再用最大余数法补齐到 target。

    份额不足 1 的层若有 2 所以上学校，给 1 个名额，保证年份形态不被整层忽略。
    """
    total = sum(n for _, _, n in strata)
    exact = {key: target * n / total for key, _, n in strata}
    alloc = {key: int(v) for key, v in exact.items()}
    # 至少 1 所，且留足训练侧
    for key, _, n in strata:
        if n >= 2 and alloc[key] == 0:
            alloc[key] = 1
    # 名额超了就从小层往大层收
    while sum(alloc.values()) > target:
        candidates = [k for k, _, n in strata if alloc[k] > 1]
        if not candidates:
            candidates = [k for k, _, n in strata if alloc[k] >= 1]
        drop = max(candidates, key=lambda k: (alloc[k], -exact[k]))
        alloc[drop] -= 1
    # 名额不足按余数补
    remainders = sorted(
        ((exact[k] - int(exact[k]), k) for k, _, n in strata if alloc[k] < n - 1),
        reverse=True,
    )
    idx = 0
    while sum(alloc.values()) < target and remainders:
        _, key = remainders[idx % len(remainders)]
        n = next(nn for kk, _, nn in strata if kk == key)
        if alloc[key] < n - 1:
            alloc[key] += 1
        idx += 1
        if idx > 10 * len(remainders):
            break
    return alloc


def _systematic_pick(ordered_ids: list[str], k: int) -> list[str]:
    """按等距位置抽取 k 个，覆盖该层位次分布的整个区间。"""
    n = len(ordered_ids)
    if k <= 0:
        return []
    if k >= n:
        return list(ordered_ids)
    picked = []
    for i in range(k):
        pos = int(round((i + 0.5) * n / k))
        pos = min(max(pos, 0), n - 1)
        if ordered_ids[pos] not in picked:
            picked.append(ordered_ids[pos])
    if len(picked) < k:
        for sid in ordered_ids:
            if len(picked) >= k:
                break
            if sid not in picked:
                picked.append(sid)
    return picked


def _assign_val(schools: pd.DataFrame, target: int) -> tuple[set[str], dict]:
    schools = schools.copy()
    schools["stratum"] = schools["category"].astype(str) + "|" + schools["year_pattern"]

    strata = []
    for (cat, pattern), block in schools.groupby(["category", "year_pattern"], sort=False):
        strata.append((f"{cat}|{pattern}", cat, len(block)))
    strata.sort(key=lambda x: (CATEGORY_ORDER.index(x[1]) if x[1] in CATEGORY_ORDER else 99, x[0]))

    alloc = _allocate(strata, target)

    val_ids: list[str] = []
    detail = {}
    for key, _, _ in strata:
        block = schools[schools["stratum"] == key].sort_values("median_min_rank")
        k = alloc.get(key, 0)
        picked = _systematic_pick(block["school_id"].tolist(), k)
        val_ids.extend(picked)
        detail[key] = {
            "schools_total": len(block),
            "val_count": len(picked),
            "val_schools": picked,
            "val_median_min_rank": sorted(
                block[block["school_id"].isin(picked)]["median_min_rank"].round(0).astype(int).tolist()
            ),
        }
    return set(val_ids), detail


def _cv_folds(schools: pd.DataFrame, n_folds: int, seed: int) -> dict[str, int]:
    """训练校按层次分层、按校整组切折，等价 GroupKFold。"""
    folds: dict[str, int] = {}
    rng = pd.Series(schools["school_id"].tolist()).sample(frac=1, random_state=seed).tolist()
    offset = 0
    for cat in _category_order(schools):
        ids = [
            sid
            for sid in rng
            if schools.set_index("school_id").loc[sid, "category"] == cat
        ]
        for i, sid in enumerate(ids):
            folds[sid] = (offset + i) % n_folds
        offset = (offset + len(ids)) % n_folds
    missing = set(schools["school_id"]) - set(folds)
    if missing:
        raise ValueError(f"有 {len(missing)} 所训练校没有分到折号：{sorted(missing)}")
    return folds


def _fingerprint(df: pd.DataFrame) -> str:
    blob = df.sort_values(["school_id", "province", "year"]).to_csv(index=False).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:12]


def _panel_cross_check(train_pool: pd.DataFrame, test: pd.DataFrame) -> dict:
    """用 A 的面板表核对 B 的特征导出是否滞后。

    A 补采数据后，仓库里的 panel 会先更新，B 的 features_*.csv 需要重跑才跟上。
    这里只比对行数，不改任何数据：一旦两侧不一致，说明本次划分是基于旧导出的。
    """
    if not PANEL_PATH.exists():
        return {"checked": False, "reason": f"未找到 {PANEL_PATH.name}"}

    panel = pd.read_csv(
        PANEL_PATH, usecols=["school_id", "year", "province", "min_rank"], encoding="utf-8-sig"
    )
    anchors = set(test["school_id"].unique())
    panel_ext = panel[panel["school_id"].isin(anchors)]
    panel_train = panel[~panel["school_id"].isin(anchors)]

    return {
        "checked": True,
        "panel_rows": int(len(panel)),
        "panel_external_rows": int(len(panel_ext)),
        "panel_train_rows": int(len(panel_train)),
        "export_external_rows": int(len(test)),
        "export_train_rows": int(len(train_pool)),
        "export_external_years": sorted(int(y) for y in test["year"].unique()),
        "panel_external_years": sorted(int(y) for y in panel_ext["year"].unique()),
        "stale": bool(len(panel_ext) != len(test) or len(panel_train) != len(train_pool)),
    }


def _describe(df: pd.DataFrame, label: str) -> dict:
    return {
        "rows": int(len(df)),
        "schools": int(df["school_id"].nunique()),
        "provinces": int(df["province"].nunique()),
        "years": sorted(int(y) for y in df["year"].unique()),
        "rows_per_year": {str(int(k)): int(v) for k, v in df["year"].value_counts().sort_index().items()},
        "rows_by_category": {str(k): int(v) for k, v in df["category"].value_counts().items()},
        "median_min_rank": float(df["min_rank"].median()),
        "min_rank_q25": float(df["min_rank"].quantile(0.25)),
        "min_rank_q75": float(df["min_rank"].quantile(0.75)),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="划分训练 / 验证 / 测试集")
    parser.add_argument("--features-dir", type=Path, default=FEATURES_DIR)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--val-size", type=int, default=10, help="验证集留出的学校数")
    parser.add_argument("--folds", type=int, default=5, help="训练校内部的交叉验证折数")
    parser.add_argument("--seed", type=int, default=20261210)
    args = parser.parse_args(argv)

    train_pool, test = _load_inputs(args.features_dir)
    panel_check = _panel_cross_check(train_pool, test)
    schools = _school_table(train_pool)

    val_ids, alloc_detail = _assign_val(schools, args.val_size)
    if not (0 < len(val_ids) < len(schools)):
        raise RuntimeError(f"验证集学校数异常：{len(val_ids)} / {len(schools)}")

    schools["split"] = schools["school_id"].map(lambda s: "val" if s in val_ids else "train")
    folds = _cv_folds(schools[schools["split"] == "train"], args.folds, args.seed)
    schools["cv_fold"] = schools["school_id"].map(folds).astype("Int64")

    split_of = dict(zip(schools["school_id"], schools["split"]))
    split_of.update({sid: "test" for sid in test["school_id"].unique()})

    train_rows = train_pool[train_pool["school_id"].map(split_of) == "train"].copy()
    val_rows = train_pool[train_pool["school_id"].map(split_of) == "val"].copy()
    test_rows = test.copy()
    for df, name in ((train_rows, "train"), (val_rows, "val"), (test_rows, "test")):
        df.insert(0, "split", name)

    out = args.output
    if out.resolve().is_relative_to(REPO_ROOT):
        parser.error("Use a private output directory outside the repository")
    out.mkdir(parents=True, exist_ok=True)
    train_rows.to_csv(out / "train.csv", index=False)
    val_rows.to_csv(out / "val.csv", index=False)
    test_rows.to_csv(out / "test.csv", index=False)

    school_view = schools.copy()
    test_schools = _school_table(test)
    test_schools["split"] = "test"
    test_schools["cv_fold"] = pd.NA
    school_view = pd.concat([school_view, test_schools], ignore_index=True)
    order = {"train": 0, "val": 1, "test": 2}
    school_view["_o"] = school_view["split"].map(order)
    school_view = school_view.sort_values(["_o", "category", "median_min_rank"]).drop(columns="_o")
    school_view.to_csv(out / "school_split.csv", index=False)

    manifest = {
        "generated_by": "src/modeling/split_data.py",
        "source_files": {
            "train_pool": str(args.features_dir / "features_train.csv"),
            "test": str(args.features_dir / "features_external.csv"),
            "upstream_commit": "c896470",
        },
        "config": {
            "val_schools_target": args.val_size,
            "cv_folds": args.folds,
            "seed": args.seed,
            "stratify_by": ["category", "year_pattern"],
            "selection_rule": "层内按学校中位最低位次排序后等距抽取",
        },
        "label": "min_rank",
        "keys": ["school_id", "province", "year"],
        "splits": {
            "train": _describe(train_rows, "train"),
            "val": _describe(val_rows, "val"),
            "test": _describe(test_rows, "test"),
        },
        "split_fingerprints": {
            "train": _fingerprint(train_rows),
            "val": _fingerprint(val_rows),
            "test": _fingerprint(test_rows),
        },
        "stratum_allocation": alloc_detail,
        "val_school_ids": sorted(val_ids),
        "test_school_ids": sorted(test["school_id"].unique().tolist()),
        "panel_cross_check": panel_check,
        "notes": [
            "测试集三校（中大/广大/深大）全程不参与预处理拟合、特征筛选与调参。",
            "标准化与 PCA 只能用 train.csv 拟合，val / test 只做 transform。",
            "调参请在训练校内部按 cv_fold 做分组交叉验证，验证集只用于选定模型后一次性评分。",
        ],
    }
    (out / "split_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("=" * 76)
    print("划分完成 ->", out)
    print("=" * 76)
    for name, df in (("train", train_rows), ("val", val_rows), ("test", test_rows)):
        info = _describe(df, name)
        print(
            f"{name:5s} 行 {info['rows']:5d} | 校 {info['schools']:2d} | "
            f"年份 {info['years']} | 中位位次 {info['median_min_rank']:.0f} "
            f"[{info['min_rank_q25']:.0f}, {info['min_rank_q75']:.0f}]"
        )
    if panel_check.get("stale"):
        print("!" * 76)
        print("! 警告：B 的特征导出与 A 的面板表行数不一致，本次划分基于旧导出。")
        print(
            f"!   外部：面板 {panel_check['panel_external_rows']} 行"
            f"（年份 {panel_check['panel_external_years']}）"
            f" vs 导出 {panel_check['export_external_rows']} 行"
            f"（年份 {panel_check['export_external_years']}）"
        )
        print(
            f"!   训练：面板 {panel_check['panel_train_rows']} 行"
            f" vs 导出 {panel_check['export_train_rows']} 行"
        )
        print("!   处理：待 A 的数据合入 main 后，请 B 重跑 panel_analysis 导出，再重跑本脚本。")
        print("!" * 76)
    print("-" * 76)
    print("分层明细：")
    for key, val in alloc_detail.items():
        print(f"  {key:14s} 校 {val['schools_total']:2d} -> 留出 {val['val_count']:2d}  {val['val_schools']}")
    print("-" * 76)
    print("训练校交叉验证折数分布：")
    print(schools[schools["split"] == "train"]["cv_fold"].value_counts().sort_index().to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
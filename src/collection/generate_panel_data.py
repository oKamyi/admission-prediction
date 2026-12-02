"""生成仿真面板数据集（学校 × 省份 × 年份），输出到 data/raw/panel_raw.csv。

说明（供报告引用）：
- 本数据集为课程演示用仿真数据：院校为编号占位样本，不对应真实个体；
  各省考生数、批次线、院校规模等按公开统计量级设定基准，指标间保留合理的
  相关关系，再叠加随机扰动。
- 生成时主动注入少量缺失值、重复行与异常值，供预处理环节（去重、缺失填补、
  异常处理）演示；真实公开数据接入时替换本模块即可，下游接口不变。

用法（VM 内，依赖已安装）：
    python -m src.collection.generate_panel_data
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.common import config

# 10 个示例省份（名称仅作面板维度，考生数为仿真量级）
PROVINCES = ["广东", "山东", "河南", "四川", "湖南", "湖北", "江苏", "浙江", "河北", "安徽"]

# 院校层次及基线位次区间（位次越小 = 录取排名越靠前）
TIER_SPEC = {
    "985": {"n": 10, "base_rank": 12000, "rank_spread": 8000, "plan": (20, 80)},
    "211": {"n": 20, "base_rank": 45000, "rank_spread": 25000, "plan": (30, 120)},
    "本科": {"n": 20, "base_rank": 95000, "rank_spread": 40000, "plan": (40, 200)},
}


def build_schools(rng: np.random.Generator) -> pd.DataFrame:
    """构造分层院校清单：编号、层次、办学规模与实力特征。"""
    rows: list[dict] = []
    sid = 1
    for tier, spec in TIER_SPEC.items():
        for _ in range(spec["n"]):
            budget = round(float(rng.uniform(0.5, 30.0)), 2)       # 年度预算（亿元）
            teacher = int(rng.integers(500, 3000))                  # 专任教师数
            student = int(rng.integers(8000, 40000))                # 在校生规模
            rows.append(
                {
                    "school_id": f"S{sid:03d}",
                    "school_name": f"院校S{sid:03d}",
                    "category": tier,
                    "school_budget": budget,
                    "teacher_count": teacher,
                    "student_count": student,
                }
            )
            sid += 1
    return pd.DataFrame(rows)


def build_provinces(rng: np.random.Generator) -> dict[str, dict]:
    """构造省份基准：考生数基准与批次线基准。"""
    prov: dict[str, dict] = {}
    for name in PROVINCES[: config.NUM_PROVINCES]:
        candidates = int(rng.integers(300_000, 1_000_000))
        line = int(rng.integers(400, 540))
        prov[name] = {"candidates_base": candidates, "batch_line_base": line}
    return prov


def generate_records(schools: pd.DataFrame, prov: dict[str, dict], rng: np.random.Generator) -> pd.DataFrame:
    """按 学校 × 省份 × 年份 生成面板记录，位次由基线与各因素共同决定。"""
    records: list[dict] = []

    for _, school in schools.iterrows():
        spec = TIER_SPEC[school["category"]]
        # 院校实力因子：预算、师资相对规模，越强位次越靠前（因子 < 1）
        strength = 1.0 - 0.15 * (school["school_budget"] / 30.0) - 0.10 * (
            school["teacher_count"] / 3000.0
        )

        for prov_name, pinfo in prov.items():
            for year in config.YEARS:
                year_idx = year - config.YEARS[0]
                # 年份趋势：考生数逐年缓增，批次线小幅波动
                candidates = int(pinfo["candidates_base"] * (1 + 0.03 * year_idx))
                batch_line = int(pinfo["batch_line_base"] + rng.normal(0, 5))

                plan_count = int(rng.integers(*spec["plan"]))
                # 位次：基线 × 计划数因子 × 考生数因子 × 实力因子 × 年份因子 × 噪声
                plan_factor = 1.0 + 0.12 * (plan_count / 100.0 - 1.0)
                cand_factor = 1.0 + 0.18 * (candidates / 600_000.0 - 1.0)
                year_factor = 1.0 + 0.04 * year_idx
                noise = float(rng.normal(1.0, 0.12))
                rank = spec["base_rank"] * strength * plan_factor * cand_factor * year_factor * noise
                min_rank = int(max(500, round(rank)))

                # 最低分 = 批次线 + 分差；分差与位次负相关（仅作展示，不入模）
                score_gap = max(0, int(220 - min_rank / 1000.0 + rng.normal(0, 8)))
                min_score = batch_line + score_gap

                records.append(
                    {
                        "school_id": school["school_id"],
                        "school_name": school["school_name"],
                        "province": prov_name,
                        "year": year,
                        "min_rank": min_rank,
                        "min_score": min_score,
                        "plan_count": plan_count,
                        "province_candidates": candidates,
                        "batch_line": batch_line,
                        "school_budget": school["school_budget"],
                        "teacher_count": school["teacher_count"],
                        "student_count": school["student_count"],
                        "category": school["category"],
                    }
                )

    df = pd.DataFrame(records)
    return df[config.RAW_FIELDS]


def inject_dirty(df: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """注入少量缺失、重复与异常值，模拟真实采集的脏数据。"""
    df = df.copy()
    n = len(df)

    # 1) 缺失值：约 2% 的 min_rank、1.5% 的 plan_count 置空
    for col, ratio in [("min_rank", 0.02), ("plan_count", 0.015)]:
        idx = rng.choice(n, size=int(n * ratio), replace=False)
        df.loc[idx, col] = np.nan

    # 2) 重复行：随机复制约 1% 的记录
    dup_idx = rng.choice(n, size=int(n * 0.01), replace=False)
    df = pd.concat([df, df.iloc[dup_idx]], ignore_index=True)

    # 3) 异常值：约 0.5% 的位次写成负数或超大值
    bad_idx = rng.choice(len(df), size=int(len(df) * 0.005), replace=False)
    df.loc[bad_idx, "min_rank"] = rng.choice([-1, 9_999_999], size=len(bad_idx))

    return df


def main() -> None:
    config.ensure_data_dirs()
    rng = np.random.default_rng(config.RANDOM_SEED)

    schools = build_schools(rng)
    provinces = build_provinces(rng)
    df = generate_records(schools, provinces, rng)
    df = inject_dirty(df, rng)

    out_path = config.DATA_RAW_DIR / "panel_raw.csv"
    df.to_csv(out_path, index=False, encoding="utf-8-sig")

    print(f"[generate_panel_data] 样本数: {len(df)}  字段数: {df.shape[1]}")
    print(f"[generate_panel_data] 输出: {out_path}")
    print(f"[generate_panel_data] 年份: {config.YEARS[0]}-{config.YEARS[-1]}  "
          f"院校: {len(schools)}  省份: {len(provinces)}")


if __name__ == "__main__":
    main()

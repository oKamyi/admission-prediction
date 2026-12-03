"""公开真实数据锚点（2024 年）。

本模块登记从官方 / 院校公开渠道取到的真实数据，生成面板时在仿真结果之上
**定点覆盖**对应记录；其余院校、省份、年份仍为仿真填充。

口径约定（见 docs/data-sources.md）：
- 科类只取一条线：广东取普通类物理类，山东取综合改革；历史类、文理分科不纳入面板。
- 真实院校样本仅深圳大学 1 所，按外部验证校留出，不参与训练。
- 锚点取值、来源链接与检索日期在 docs/data-sources.md 中逐条登记。
"""
from __future__ import annotations

# 省级真实基线：按 (省份, 年份) 覆盖 batch_line、province_candidates
REAL_PROVINCE_BASELINES: dict[tuple[str, int], dict] = {
    ("广东", 2024): {
        "batch_line": 442,           # 2024 广东普通类物理本科线
        "province_candidates": 450961,  # 2024 广东物理类考生数（分数段表累计）
        "track": "物理类",
        "source": "广东省教育考试院《广东省2024年普通高考成绩各分数段数据》",
        "source_url": "https://eea.gd.gov.cn/tzgg/content/post_4445714.html",
    },
    ("山东", 2024): {
        "batch_line": 444,           # 2024 山东普通类一段线（本科线）
        "province_candidates": 666000,  # 取一分一段表累计人数约 66.6 万（近似量级）
        "track": "综合改革",
        "source": "山东省教育招生考试院 2024 夏季高考文化成绩一分一段表 / 山东省政府通报",
        "source_url": "http://www.shandong.gov.cn/art/2024/6/26/art_97560_643244.html",
    },
}

# 真实院校：深圳大学占 S050 这个本科席位；其余字段（预算、师资、规模）仍为仿真
REAL_SCHOOL: dict = {
    "school_id": "S050",
    "school_name": "深圳大学",
    "category": "本科",
}

# 院校级真实录取记录：覆盖 min_score、min_rank；批次线与考生数沿用省级基线
REAL_SCHOOL_RECORDS: list[dict] = [
    {
        "school_id": "S050",
        "province": "广东",
        "year": 2024,
        "track": "物理类",
        "min_score": 588,
        "min_rank": 30502,
        "source": "深圳大学本科招生网 2024 录取要点（物理类最低分 588 / 最低排位 30502）",
        "source_url": "https://zs.szu.edu.cn/__local/E/97/46/F922FB267E901D4E620467B87D5_C98D32F2_2F9034.pdf",
    },
    {
        "school_id": "S050",
        "province": "山东",
        "year": 2024,
        "track": "综合改革",
        "min_score": 594,
        "min_rank": 26046,
        "source": "深圳大学 2024 本科录取情况 PDF（综合改革 594 / 排位 26046）",
        "source_url": "https://zs.szu.edu.cn/__local/5/90/AC/D116685BE00614131E91A8E6FB6_6AF95345_2A4EE.pdf",
    },
]


def baseline_key(province: str, year: int) -> tuple[str, int]:
    return province, year


def record_key(school_id: str, province: str, year: int) -> tuple[str, str, int]:
    return school_id, province, year

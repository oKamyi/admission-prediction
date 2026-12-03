"""公开真实数据锚点（2024 年）。

本模块登记从官方 / 院校公开渠道取到的真实数据，生成面板时在仿真结果之上
**定点覆盖**对应记录；其余院校、省份、年份仍为仿真填充。

口径约定（见 docs/data-sources.md）：
- 每省只取一条可比口径：新高考省取物理类 / 综合改革，老高考省取理工；历史类、
  文史类、中外合作办学等其他类别不纳入面板。
- 真实院校样本为深圳大学 1 所（S050），按外部验证校留出，不参与训练。
- 锚点取值、来源链接与检索日期在 docs/data-sources.md 中逐条登记。
"""
from __future__ import annotations

# 省级真实基线：按 (省份, 年份) 覆盖 batch_line、province_candidates
# batch_line 统一取本科 / 一段线；province_candidates 为对应科类考生规模
# （一分一段表累计或官方公布人数，部分为近似量级，详见来源文档）。
REAL_PROVINCE_BASELINES: dict[tuple[str, int], dict] = {
    ("广东", 2024): {
        "batch_line": 442,
        "province_candidates": 450961,
        "track": "物理类",
        "source": "广东省教育考试院《广东省2024年普通高考成绩各分数段数据》",
        "source_url": "https://eea.gd.gov.cn/tzgg/content/post_4445714.html",
    },
    ("山东", 2024): {
        "batch_line": 444,
        "province_candidates": 666000,
        "track": "综合改革",
        "source": "山东省教育招生考试院 2024 夏季高考文化成绩一分一段表 / 省政府通报",
        "source_url": "http://www.shandong.gov.cn/art/2024/6/26/art_97560_643244.html",
    },
    ("河南", 2024): {
        "batch_line": 396,  # 理科本科二批线（一本线 511 未单独入库）
        "province_candidates": 559544,
        "track": "理工",
        "source": "河南省人民政府 / 省教育考试院 2024 录取控制分数线与分数段统计表",
        "source_url": "https://m.henan.gov.cn/2024/06-25/3012665.html",
    },
    ("四川", 2024): {
        "batch_line": 459,  # 理科本科二批线（一本线 539 未单独入库）
        "province_candidates": 301825,
        "track": "理工",
        "source": "四川省教育考试院 2024 理科成绩分段统计表",
        "source_url": "https://www.sceea.cn/Html/202406/Newsdetail_3742.html",
    },
    ("湖南", 2024): {
        "batch_line": 422,
        "province_candidates": 314000,  # 官方公布物理类考生 31.4 万
        "track": "物理类",
        "source": "湖南省教育考试院 2024 高考新闻发布会（物理类本科线 / 物理考生数）",
        "source_url": "http://jyt.hunan.gov.cn/sjyt/hnsjyksy/web/ksyzkzx/202406/t20240624_33335276.html",
    },
    ("湖北", 2024): {
        "batch_line": 437,
        "province_candidates": 244295,
        "track": "物理类",
        "source": "湖北省教育厅 / 省教育考试院 2024 首选物理一分一段表与本科线",
        "source_url": "http://www.hbea.edu.cn/html/2024-06/14293.html",
    },
    ("江苏", 2024): {
        "batch_line": 462,
        "province_candidates": 245739,
        "track": "物理类",
        "source": "江苏省教育考试院 2024 物理等科目类逐分段统计表",
        "source_url": "https://gaokao.chsi.com.cn/gkxx/zc/ss/202406/20240625/2293299969.html",
    },
    ("浙江", 2024): {
        "batch_line": 492,  # 普通类第一段线（二段线 269 未入库）
        "province_candidates": 281057,
        "track": "综合改革",
        "source": "浙江省教育考试院 2024 普通类分段线与成绩分数段表",
        "source_url": "https://www.zjzs.net/art/2024/6/25/art_45_9746.html",
    },
    ("河北", 2024): {
        "batch_line": 448,
        "province_candidates": 382902,
        "track": "物理类",
        "source": "河北省教育考试院 2024 物理科目组合本科线与一分一档表",
        "source_url": "http://www.hebeea.edu.cn/c/2024-06-24/488736.html",
    },
    ("安徽", 2024): {
        "batch_line": 465,
        "province_candidates": 313412,
        "track": "物理类",
        "source": "安徽省教育招生考试院 2024 物理科目组合本科线与成绩分档表",
        "source_url": "https://www.ahzsks.cn/nw4fpmayk45tcf96ts6j5mka4b7v.htm",
    },
}

# 真实院校：深圳大学占 S050 这个本科席位；其余字段（预算、师资、规模）仍为仿真
REAL_SCHOOL: dict = {
    "school_id": "S050",
    "school_name": "深圳大学",
    "category": "本科",
}

# 院校级真实录取记录（2024，普通类主科类；不含历史 / 文史 / 中外合作）
# 覆盖 min_score、min_rank；批次线与考生数沿用省级基线。
_SZU_2024_PDF = "https://zs.szu.edu.cn/__local/5/90/AC/D116685BE00614131E91A8E6FB6_6AF95345_2A4EE.pdf"
REAL_SCHOOL_RECORDS: list[dict] = [
    {"school_id": "S050", "province": "广东", "year": 2024, "track": "物理类",
     "min_score": 588, "min_rank": 30502,
     "source": "深大 2024 录取要点（物理类最低分 588 / 最低排位 30502）",
     "source_url": "https://zs.szu.edu.cn/__local/E/97/46/F922FB267E901D4E620467B87D5_C98D32F2_2F9034.pdf"},
    {"school_id": "S050", "province": "山东", "year": 2024, "track": "综合改革",
     "min_score": 594, "min_rank": 26046, "source": "深大 2024 录取情况 PDF（综合改革）",
     "source_url": _SZU_2024_PDF},
    {"school_id": "S050", "province": "河南", "year": 2024, "track": "理工",
     "min_score": 613, "min_rank": 15403, "source": "深大 2024 录取情况 PDF（理工）",
     "source_url": _SZU_2024_PDF},
    {"school_id": "S050", "province": "四川", "year": 2024, "track": "理工",
     "min_score": 618, "min_rank": 15563, "source": "深大 2024 录取情况 PDF（理工）",
     "source_url": _SZU_2024_PDF},
    {"school_id": "S050", "province": "湖南", "year": 2024, "track": "物理类",
     "min_score": 611, "min_rank": 10070, "source": "深大 2024 录取情况 PDF（物理）",
     "source_url": _SZU_2024_PDF},
    {"school_id": "S050", "province": "湖北", "year": 2024, "track": "物理类",
     "min_score": 614, "min_rank": 11396, "source": "深大 2024 录取情况 PDF（物理）",
     "source_url": _SZU_2024_PDF},
    {"school_id": "S050", "province": "江苏", "year": 2024, "track": "物理类",
     "min_score": 622, "min_rank": 15670, "source": "深大 2024 录取情况 PDF（物理）",
     "source_url": _SZU_2024_PDF},
    {"school_id": "S050", "province": "浙江", "year": 2024, "track": "综合改革",
     "min_score": 639, "min_rank": 18594, "source": "深大 2024 录取情况 PDF（综合改革）",
     "source_url": _SZU_2024_PDF},
    {"school_id": "S050", "province": "河北", "year": 2024, "track": "物理类",
     "min_score": 598, "min_rank": 16454, "source": "深大 2024 录取情况 PDF（物理）",
     "source_url": _SZU_2024_PDF},
    {"school_id": "S050", "province": "安徽", "year": 2024, "track": "物理类",
     "min_score": 608, "min_rank": 20750, "source": "深大 2024 录取情况 PDF（物理）",
     "source_url": _SZU_2024_PDF},
]


def baseline_key(province: str, year: int) -> tuple[str, int]:
    return province, year


def record_key(school_id: str, province: str, year: int) -> tuple[str, str, int]:
    return school_id, province, year

"""公开真实数据锚点。

本模块登记从官方 / 院校公开渠道取到的真实数据，生成面板时在仿真结果之上
**定点覆盖**对应记录；其余院校、省份、年份仍为仿真填充。

口径约定（见 docs/data-sources.md）：
- 每省只取一条可比口径：新高考省取物理类 / 综合改革，老高考省取理工；历史类、
  文史类、中外合作办学等其他类别不纳入面板。
- 真实院校样本为中山大学（S001，985）、深圳大学（S050，本科）、广州大学
  （S049，本科），均按外部验证校留出，不参与训练。
- 深大记录覆盖 2021–2025 共 5 年、面板内 10 省；中大、广大仅登记 2024 年
  （2025 年因官方动态页 / 省外分专业表未可靠取得，按“取不到留空”暂不登记）。
  广大 2024 年在浙江无普通类招生计划，该省锚点缺省、保留仿真。省级基线（批次线、
  考生规模）目前仅登记 2024 年，其余年份省级环境字段仍为仿真量级。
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

# 真实院校锚点：身份信息用真实校名 / 层次，其余字段（预算、师资、规模）仍仿真。
# 深圳大学占 S050 本科席位；广州大学占 S049 本科席位。
REAL_SCHOOL: dict = {
    "school_id": "S050",
    "school_name": "深圳大学",
    "category": "本科",
}

REAL_SCHOOLS: dict[str, dict] = {
    "S001": {"school_id": "S001", "school_name": "中山大学", "category": "985"},
    "S050": {"school_id": "S050", "school_name": "深圳大学", "category": "本科"},
    "S049": {"school_id": "S049", "school_name": "广州大学", "category": "本科"},
}

# 院校级真实录取记录（普通类主科类最低分 / 最低排位；不含历史 / 文史 / 中外合作）
# 元组顺序：(省份, 科类口径, min_score, min_rank, 来源链接)
_SZU_2024_PDF = "https://zs.szu.edu.cn/__local/5/90/AC/D116685BE00614131E91A8E6FB6_6AF95345_2A4EE.pdf"
_SZU_2024_GD = "https://zs.szu.edu.cn/__local/E/97/46/F922FB267E901D4E620467B87D5_C98D32F2_2F9034.pdf"
_SZU_2023_PDF = "https://zs.szu.edu.cn/__local/7/F6/BA/127799912D752DCF8835A94E466_38D55E7D_344A5.pdf"
_SZU_2023_GD = "https://zs.szu.edu.cn/info/1032/3761.htm"
_SZU_2022_PDF_A = "https://zs.szu.edu.cn/__local/C/1E/8E/D61DDE465DCD514B7A22E201D20_E2D0DA2F_31381.pdf"
_SZU_2022_PDF_B = "https://zs.szu.edu.cn/__local/8/DC/92/BC55B96C5015C0C95E970058A24_268CB71B_30307.pdf"
_SZU_2022_GD = "https://zs.szu.edu.cn/info/1032/3378.htm"
_SZU_2021_PAGE = "https://zs.szu.edu.cn/info/1032/2272.htm"
_SZU_2021_GD = "https://edf.szu.edu.cn/info/1035/1448.htm"
_SZU_2021_ZJ = "http://m.bendibao.com/show868944.html"
# 2025：全国汇总 PDF（皖/豫/川/湘/鄂/冀），粤/鲁/浙/苏用招生网分省页核对。
# 均取普通类主科类（物理 / 综合改革 / 理工），中外合作、历史类、地方专项不纳入。
_SZU_2025_PDF = "https://zs.szu.edu.cn/__local/9/27/0E/677E6D80854FDDF5FC9492396B4_B3F2FAC8_29887.pdf"
_SZU_2025_GD = "https://zs.szu.edu.cn/info/1153/2985.htm"
_SZU_2025_SD = "https://zs.szu.edu.cn/info/1153/2968.htm"
_SZU_2025_ZJ = "https://zs.szu.edu.cn/info/1153/2960.htm"
_SZU_2025_JS = "https://zs.szu.edu.cn/info/1153/2976.htm"

_SZU_BY_YEAR: dict[int, list[tuple[str, str, int, int, str]]] = {
    2025: [
        ("广东", "物理类", 594, 31703, _SZU_2025_GD),
        ("山东", "综合改革", 599, 25062, _SZU_2025_SD),
        ("河南", "理工", 637, 13942, _SZU_2025_PDF),
        ("四川", "理工", 611, 16681, _SZU_2025_PDF),
        ("湖南", "物理类", 611, 11152, _SZU_2025_PDF),
        ("湖北", "物理类", 607, 11108, _SZU_2025_PDF),
        ("江苏", "物理类", 623, 16380, _SZU_2025_JS),
        ("浙江", "综合改革", 632, 21652, _SZU_2025_ZJ),
        ("河北", "物理类", 619, 14099, _SZU_2025_PDF),
        ("安徽", "物理类", 605, 23251, _SZU_2025_PDF),
    ],
    2024: [
        ("广东", "物理类", 588, 30502, _SZU_2024_GD),
        ("山东", "综合改革", 594, 26046, _SZU_2024_PDF),
        ("河南", "理工", 613, 15403, _SZU_2024_PDF),
        ("四川", "理工", 618, 15563, _SZU_2024_PDF),
        ("湖南", "物理类", 611, 10070, _SZU_2024_PDF),
        ("湖北", "物理类", 614, 11396, _SZU_2024_PDF),
        ("江苏", "物理类", 622, 15670, _SZU_2024_PDF),
        ("浙江", "综合改革", 639, 18594, _SZU_2024_PDF),
        ("河北", "物理类", 598, 16454, _SZU_2024_PDF),
        ("安徽", "物理类", 608, 20750, _SZU_2024_PDF),
    ],
    2023: [
        ("广东", "物理类", 592, 33087, _SZU_2023_GD),
        ("山东", "综合改革", 601, 23064, _SZU_2023_PDF),
        ("河南", "理工", 610, 15416, _SZU_2023_PDF),
        ("四川", "理工", 618, 13758, _SZU_2023_PDF),
        ("湖南", "物理类", 617, 8866, _SZU_2023_PDF),
        ("湖北", "物理类", 621, 10739, _SZU_2023_PDF),
        ("江苏", "物理类", 623, 16748, _SZU_2023_PDF),
        ("浙江", "综合改革", 641, 17573, _SZU_2023_PDF),
        ("河北", "物理类", 605, 13152, _SZU_2023_PDF),
        ("安徽", "物理类", 597, 16707, _SZU_2023_PDF),
    ],
    2022: [
        ("广东", "物理类", 554, 33985, _SZU_2022_GD),
        ("山东", "综合改革", 588, 22673, _SZU_2022_PDF_B),
        ("河南", "理工", 596, 17463, _SZU_2022_PDF_A),
        ("四川", "理工", 604, 16456, _SZU_2022_PDF_A),
        ("湖南", "物理类", 595, 9829, _SZU_2022_PDF_A),
        ("湖北", "物理类", 592, 10436, _SZU_2022_PDF_A),
        ("江苏", "物理类", 595, 16679, _SZU_2022_PDF_A),
        ("浙江", "综合改革", 633, 18156, _SZU_2022_PDF_B),
        ("河北", "物理类", 591, 13583, _SZU_2022_PDF_A),
        ("安徽", "物理类", 592, 14388, _SZU_2022_PDF_A),
    ],
    2021: [
        ("广东", "物理类", 594, 27380, _SZU_2021_GD),
        ("山东", "综合改革", 593, 21070, _SZU_2021_PAGE),
        ("河南", "理工", 615, 16706, _SZU_2021_PAGE),
        ("四川", "理工", 616, 13057, _SZU_2021_PAGE),
        ("湖南", "物理类", 609, 8904, _SZU_2021_PAGE),
        ("湖北", "物理类", 618, 9892, _SZU_2021_PAGE),
        ("江苏", "物理类", 583, 15484, _SZU_2021_PAGE),
        ("浙江", "综合改革", 627, 19682, _SZU_2021_ZJ),
        ("河北", "物理类", 603, 12248, _SZU_2021_PAGE),
        ("安徽", "物理类", 602, 13368, _SZU_2021_PAGE),
    ],
}

# 广州大学 2024 年普通类主科类锚点。官网仅公布分专业录取表，取主科类全校最低分
# 及其对应位次（代理口径，与院校专业组投档位次可能有轻微差异，详见来源文档）。
# 2024 年广大在浙江无普通类招生计划，该省缺省，不登记锚点。
_GZHU_2024_OUT = "https://zsjy.gzhu.edu.cn/info/2011/42261.htm"
_GZHU_2024_GD = "https://zsjy.gzhu.edu.cn/info/2011/42211.htm"
_GZHU_2024: list[tuple[str, str, int, int, str]] = [
    ("广东", "物理类", 546, 75046, _GZHU_2024_GD),
    ("山东", "综合改革", 547, 81425, _GZHU_2024_OUT),
    ("河南", "理工", 586, 34230, _GZHU_2024_OUT),
    ("四川", "理工", 602, 24964, _GZHU_2024_OUT),
    ("湖南", "物理类", 570, 28408, _GZHU_2024_OUT),
    ("湖北", "物理类", 589, 23071, _GZHU_2024_OUT),
    ("江苏", "物理类", 568, 60584, _GZHU_2024_OUT),
    ("河北", "物理类", 563, 43129, _GZHU_2024_OUT),
    ("安徽", "物理类", 585, 35375, _GZHU_2024_OUT),
]

# 中山大学 2024 年普通录取概况（学校级最低分 / 最低分排名，主科类）。
# 取招生网"历年分数"页录取概况表，不含高校专项、中外合作办学。
_SYSU_2024_URL = "https://admission.sysu.edu.cn/zsw/lnfs.html"
_SYSU_2024: list[tuple[str, str, int, int, str]] = [
    ("广东", "物理类", 624, 9763, _SYSU_2024_URL),
    ("山东", "综合改革", 630, 8257, _SYSU_2024_URL),
    ("河南", "理工", 647, 4332, _SYSU_2024_URL),
    ("四川", "理工", 656, 3485, _SYSU_2024_URL),
    ("湖南", "物理类", 634, 4618, _SYSU_2024_URL),
    ("湖北", "物理类", 628, 7356, _SYSU_2024_URL),
    ("江苏", "物理类", 646, 5945, _SYSU_2024_URL),
    ("浙江", "综合改革", 663, 7191, _SYSU_2024_URL),
    ("河北", "物理类", 627, 5409, _SYSU_2024_URL),
    ("安徽", "物理类", 646, 5985, _SYSU_2024_URL),
]

_RECORDS_SZU = [
    {
        "school_id": REAL_SCHOOL["school_id"],
        "province": province,
        "year": year,
        "track": track,
        "min_score": min_score,
        "min_rank": min_rank,
        "source": f"深大 {year} 年录取情况（{track}主科类最低分 / 排位）",
        "source_url": source_url,
    }
    for year, rows in _SZU_BY_YEAR.items()
    for province, track, min_score, min_rank, source_url in rows
]

_RECORDS_GZHU = [
    {
        "school_id": "S049",
        "province": province,
        "year": 2024,
        "track": track,
        "min_score": min_score,
        "min_rank": min_rank,
        "source": f"广大 2024 年录取情况（{track}主科类最低分 / 排位，分专业表代理口径）",
        "source_url": source_url,
    }
    for province, track, min_score, min_rank, source_url in _GZHU_2024
]

_RECORDS_SYSU = [
    {
        "school_id": "S001",
        "province": province,
        "year": 2024,
        "track": track,
        "min_score": min_score,
        "min_rank": min_rank,
        "source": f"中大 2024 年普通录取概况（{track}学校级最低分 / 最低排名）",
        "source_url": source_url,
    }
    for province, track, min_score, min_rank, source_url in _SYSU_2024
]

REAL_SCHOOL_RECORDS: list[dict] = _RECORDS_SZU + _RECORDS_GZHU + _RECORDS_SYSU


def baseline_key(province: str, year: int) -> tuple[str, int]:
    return province, year


def record_key(school_id: str, province: str, year: int) -> tuple[str, str, int]:
    return school_id, province, year

"""公开真实数据锚点。

本模块登记从官方 / 院校公开渠道取到的真实数据，生成面板时在仿真结果之上
**定点覆盖**对应记录；其余院校、省份、年份仍为仿真填充。

口径约定（见 docs/data-sources.md）：
- 每省只取一条可比口径：新高考省取物理类 / 综合改革，老高考省取理工；历史类、
  文史类、中外合作办学等其他类别不纳入面板。
- 真实院校样本为中山大学（S001，985）、深圳大学（S050，本科）、广州大学
  （S049，本科），均按外部验证校留出，不参与训练。
- 深大记录覆盖 2021–2026 共 6 年、面板内 10 省；中大、广大登记 2024、2025 两年，
  2026 年广东为省考试院物理投档表（官方/精确），并补入鲁/苏/皖/鄂/湘/冀/浙 7 省
  第三方专业组投档代理值（掌上高考 / 本地宝 / 省招办转载，confidence=较高；为专业组
  投档最低，与学校分专业录取最低可能有 1–3 分差异，待省考试院投档表复核）。2025 年
  广东取省考试院物理投档表，其余省为高考直通车转载的学校分专业录取最低；广大浙江
  2025 无普通类招生而缺省，2026 年为新增招生省。河南、四川 2026 年因第三方聚合值
  无法排除中外合作 / 护理等单列组、且缺可靠的分数-位次配对，暂留空（候选值与疑点
  见 docs/data-sources.md“待补 / 存疑”）。河南、四川自 2025 年起进入新高考，科类由
  理工改为物理类；2024 年及以前仍为理工。
- 广大 2024 年在浙江无普通类招生计划，该省锚点缺省、保留仿真。省级基线（批次线、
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
        "source_url": "http://www.hebeea.edu.cn/c/2024-06/24/488736.html",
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
# 2026：十省均取招生网分省页普通类主行（页面为多年表，按 2026 行取值）。
# 四川 586/32099、湖南 605/16048 等单列特殊类型（中外合作 / 专项等）不纳入。
_SZU_2026_GD = "https://zs.szu.edu.cn/info/1153/2985.htm"
_SZU_2026_SD = "https://zs.szu.edu.cn/info/1153/2968.htm"
_SZU_2026_HN = "https://zs.szu.edu.cn/info/1153/2979.htm"
_SZU_2026_SC = "https://zs.szu.edu.cn/info/1153/2965.htm"
_SZU_2026_HUN = "https://zs.szu.edu.cn/info/1153/2977.htm"
_SZU_2026_HB = "https://zs.szu.edu.cn/info/1153/2978.htm"
_SZU_2026_JS = "https://zs.szu.edu.cn/info/1153/2976.htm"
_SZU_2026_ZJ = "https://zs.szu.edu.cn/info/1153/2960.htm"
_SZU_2026_HEB = "https://zs.szu.edu.cn/info/1153/2981.htm"
_SZU_2026_AH = "https://zs.szu.edu.cn/info/1153/2990.htm"

_SZU_BY_YEAR: dict[int, list[tuple[str, str, int, int, str]]] = {
    2026: [
        ("广东", "物理类", 593, 37316, _SZU_2026_GD),
        ("山东", "综合改革", 599, 30193, _SZU_2026_SD),
        ("河南", "物理类", 621, 16509, _SZU_2026_HN),
        ("四川", "物理类", 605, 18361, _SZU_2026_SC),
        ("湖南", "物理类", 622, 9605, _SZU_2026_HUN),
        ("湖北", "物理类", 625, 11287, _SZU_2026_HB),
        ("江苏", "物理类", 621, 18695, _SZU_2026_JS),
        ("浙江", "综合改革", 634, 21972, _SZU_2026_ZJ),
        ("河北", "物理类", 608, 22889, _SZU_2026_HEB),
        ("安徽", "物理类", 605, 25487, _SZU_2026_AH),
    ],
    2025: [
        ("广东", "物理类", 594, 31703, _SZU_2025_GD),
        ("山东", "综合改革", 599, 25062, _SZU_2025_SD),
        ("河南", "物理类", 637, 13942, _SZU_2025_PDF),  # 2025 起新高考，物理类
        ("四川", "物理类", 611, 16681, _SZU_2025_PDF),  # 2025 起新高考，物理类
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
        ("浙江", "综合改革", 627, 19682, _SZU_2021_PAGE),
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

# 2025：广东取省考试院物理投档表（普通专业组最低；国际班 / 中外合作 / 地方专项 /
# 教师专项均单列排除）；其余省为高考直通车转载的学校官方分专业录取最低（代理口径，
# confidence=较高），与省考试院专业组投档线可能有 1–3 分差异。浙江 2025 无普通类
# 招生，缺省不登记。
_GD_2025_PHYS_PDF = "https://eea.gd.gov.cn/attachment/0/585/585886/4746781.pdf"
_GD_2026_PHYS_PDF = "https://eea.gd.gov.cn/attachment/0/620/620025/4926622.pdf"
_GZHU_2025_ZTC = "https://app.gaokaozhitongche.com/newsguide/h/0g6dQk5N"
_GRADE_OFFICIAL = "official"
_GRADE_PROXY = "proxy"
# 2026 外省：掌上高考 / 本地宝 / 省招办转载的“专业组投档最低”代理值（区别于 2025
# 高考直通车的“分专业录取最低”），confidence 同样为较高，但口径差异需在文档说明。
_GRADE_PROXY_GK = "proxy_gk"
_GZHU_2025: list[tuple[str, str, int, int, str, str]] = [
    ("广东", "物理类", 557, 71501, _GD_2025_PHYS_PDF, _GRADE_OFFICIAL),
    ("山东", "综合改革", 566, 59152, _GZHU_2025_ZTC, _GRADE_PROXY),
    ("河南", "物理类", 617, 28989, _GZHU_2025_ZTC, _GRADE_PROXY),
    ("四川", "物理类", 595, 26637, _GZHU_2025_ZTC, _GRADE_PROXY),
    ("湖南", "物理类", 571, 30892, _GZHU_2025_ZTC, _GRADE_PROXY),
    ("湖北", "物理类", 574, 27750, _GZHU_2025_ZTC, _GRADE_PROXY),
    ("江苏", "物理类", 583, 51945, _GZHU_2025_ZTC, _GRADE_PROXY),
    ("河北", "物理类", 581, 43929, _GZHU_2025_ZTC, _GRADE_PROXY),
    ("安徽", "物理类", 580, 41859, _GZHU_2025_ZTC, _GRADE_PROXY),
]
# 2026：广东取考试院物理投档表 216 组（559/79622；建筑/城规/行管等，国际班、地方
# 专项、教师专项排除）。外省为第三方专业组投档代理值（见各条备注）。河南第三方聚合
# 最低 561/46342 与 2025 普通类 617/28989 严重背离、疑似中外合作/高收费单列组，四川
# 未取得可靠分数-位次配对，均暂不入库，候选见 docs/data-sources.md。
_GZHU_2026_GK = "https://www.gaokao.cn/zd/73707"
_GZHU_2026_JS_BDB = ("http://nj.bendibao.com/edu/toudangfenshuxian/school.php"
                     "?id=1944&year=2026")
_GZHU_2026: list[tuple] = [
    ("广东", "物理类", 559, 79622, _GD_2026_PHYS_PDF, _GRADE_OFFICIAL),
    ("山东", "综合改革", 572, 60243, _GZHU_2026_GK, _GRADE_PROXY_GK,
     "（含桂花岗校区普通专业，普通公办最低 574；不含中外合作办学）"),
    ("湖南", "物理类", 584, 27577, _GZHU_2026_GK, _GRADE_PROXY_GK,
     "（111 组，第三方专业组投档最低；专项/民族班已排除）"),
    ("湖北", "物理类", 595, 26597, _GZHU_2026_GK, _GRADE_PROXY_GK,
     "（07/10 组同分 595，第三方专业组投档最低）"),
    ("江苏", "物理类", 577, 58411, _GZHU_2026_JS_BDB, _GRADE_PROXY_GK,
     "（05 组不限，本地宝转载省考试院投档明细；06–10 组更高）"),
    ("浙江", "综合改革", 607, 46853, _GZHU_2026_GK, _GRADE_PROXY_GK,
     "（2026 年新增浙江招生，第三方普通类一段最低）"),
    ("河北", "物理类", 583, 44667, _GZHU_2026_GK, _GRADE_PROXY_GK),
    ("安徽", "物理类", 591, 35438, _GZHU_2026_GK, _GRADE_PROXY_GK,
     "（001 组，第三方专业组投档最低）"),
]
_GZHU_BY_YEAR: dict[int, list] = {
    2024: _GZHU_2024, 2025: _GZHU_2025, 2026: _GZHU_2026,
}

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

# 2025：广东取省考试院物理投档表（219 组 628/10616）；其余省为高考直通车转载的
# 学校官方分专业普通录取最低（代理，confidence=较高）；中法核工程等合作专业已按
# 专业名排除，国家专项 / 高校专项 / 民族班不纳入。
_SYSU_2025_ZTC = "https://app.gaokaozhitongche.com/newsguide/h/lXkMPdQG"
_SYSU_2025: list[tuple[str, str, int, int, str, str]] = [
    ("广东", "物理类", 628, 10616, _GD_2025_PHYS_PDF, _GRADE_OFFICIAL),
    ("山东", "综合改革", 635, 7293, _SYSU_2025_ZTC, _GRADE_PROXY),
    ("河南", "物理类", 654, 6779, _SYSU_2025_ZTC, _GRADE_PROXY),
    ("四川", "物理类", 647, 4102, _SYSU_2025_ZTC, _GRADE_PROXY),
    ("湖南", "物理类", 641, 3617, _SYSU_2025_ZTC, _GRADE_PROXY),
    ("湖北", "物理类", 625, 6109, _SYSU_2025_ZTC, _GRADE_PROXY),
    ("江苏", "物理类", 643, 6732, _SYSU_2025_ZTC, _GRADE_PROXY),
    ("浙江", "综合改革", 656, 8584, _SYSU_2025_ZTC, _GRADE_PROXY),
    ("河北", "物理类", 641, 5573, _SYSU_2025_ZTC, _GRADE_PROXY),
    ("安徽", "物理类", 644, 5755, _SYSU_2025_ZTC, _GRADE_PROXY),
]
# 2026：广东取考试院物理投档表 216 组（625/13126；211 组同分 13063，高校专项
# 217/218 排除）。外省为第三方专业组投档代理值（见各条备注）。河南第三方聚合
# 629/4848 无法确认是否含中法核等中外合作 / 护理单列组，四川仅有 102 组调档 640
# 而无位次且疑似医学单列，均暂不入库，候选见 docs/data-sources.md。
_SYSU_2026_GK = "https://www.gaokao.cn/zd/107690"
_SYSU_2026_HUN_BDB = ("http://gz.bendibao.com/edu/toudangfenshuxian/school.php"
                      "?id=1915&qid=%E6%B9%96%E5%8D%97&year=2026")
_SYSU_2026_HB_KSW = "https://www.hbksw.com/college/150/toudx.html"
_SYSU_2026: list[tuple] = [
    ("广东", "物理类", 625, 13126, _GD_2026_PHYS_PDF, _GRADE_OFFICIAL),
    ("山东", "综合改革", 637, 8745, _SYSU_2026_GK, _GRADE_PROXY_GK,
     "（山东 2026 官方投档表仅公布最低位次，637 分为第三方按一分一段反查的等效分；"
     "已排除高校专项 619/17079）"),
    ("湖南", "物理类", 642, 4630, _SYSU_2026_HUN_BDB, _GRADE_PROXY_GK,
     "（107 组，本地宝转载省考试院投档明细；国家专项 311、民族班 713 已排除）"),
    ("湖北", "物理类", 640, 6724, _SYSU_2026_HB_KSW, _GRADE_PROXY_GK,
     "（09 组为临床医学 / 口腔医学普通组；护理等单列低分组未计入，待官方投档表复核）"),
    ("江苏", "物理类", 643, 8204, _SYSU_2026_GK, _GRADE_PROXY_GK,
     "（04 组，第三方专业组投档最低）"),
    ("浙江", "综合改革", 658, 8820, _SYSU_2026_GK, _GRADE_PROXY_GK,
     "（普通类一段，第三方专业 / 学校最低）"),
    ("河北", "物理类", 641, 6918, _SYSU_2026_GK, _GRADE_PROXY_GK,
     "（第三方专业组投档最低，待官方投档表复核）"),
    ("安徽", "物理类", 649, 6387, _SYSU_2026_GK, _GRADE_PROXY_GK,
     "（003 组，第三方专业组投档最低）"),
]
_SYSU_BY_YEAR: dict[int, list] = {
    2024: _SYSU_2024, 2025: _SYSU_2025, 2026: _SYSU_2026,
}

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

def _anchor_record(sid, year, province, track, score, rank, url, grade, desc):
    rec = {
        "school_id": sid,
        "province": province,
        "year": year,
        "track": track,
        "min_score": score,
        "min_rank": rank,
        "source": desc,
        "source_url": url,
    }
    if grade == _GRADE_OFFICIAL:
        rec["source_type"] = "官方(省考试院)"
        rec["confidence"] = "精确"
    elif grade == _GRADE_PROXY:
        rec["source_type"] = "第三方(高考直通车·学校分专业转载)"
        rec["confidence"] = "较高"
    elif grade == _GRADE_PROXY_GK:
        rec["source_type"] = "第三方(掌上高考/本地宝·专业组投档转载)"
        rec["confidence"] = "较高"
    return rec


def _build_year_records(sid, by_year, school_label, kind_label):
    out = []
    for year, rows in by_year.items():
        for row in rows:
            province, track, score, rank, url = row[:5]
            grade = row[5] if len(row) > 5 else None
            note = row[6] if len(row) > 6 else ""
            if grade == _GRADE_OFFICIAL:
                desc = f"{school_label} {year} 年{kind_label}（{track}，省考试院投档最低）"
            elif grade == _GRADE_PROXY:
                desc = (f"{school_label} {year} 年{kind_label}（{track}，第三方转载学校"
                        f"分专业最低，代理口径，待省考试院投档复核）")
            elif grade == _GRADE_PROXY_GK:
                desc = (f"{school_label} {year} 年{kind_label}（{track}，第三方转载省"
                        f"考试院专业组投档最低，代理口径，与分专业录取最低可能有 1–3 分"
                        f"差异，待官方投档表复核）")
            else:
                desc = f"{school_label} {year} 年录取情况（{track}主科类最低分 / 排位）"
            if note:
                desc += note
            out.append(_anchor_record(
                sid, year, province, track, score, rank, url, grade, desc))
    return out


_RECORDS_GZHU = _build_year_records("S049", _GZHU_BY_YEAR, "广大", "普通类录取")
_RECORDS_SYSU = _build_year_records("S001", _SYSU_BY_YEAR, "中大", "普通录取概况")

REAL_SCHOOL_RECORDS: list[dict] = _RECORDS_SZU + _RECORDS_GZHU + _RECORDS_SYSU


def baseline_key(province: str, year: int) -> tuple[str, int]:
    return province, year


def record_key(school_id: str, province: str, year: int) -> tuple[str, str, int]:
    return school_id, province, year

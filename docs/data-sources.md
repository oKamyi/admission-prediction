# 数据来源与真实 / 仿真边界（Data Sources）

> 负责人：A。本文档登记面板中**真实取值**的来源、口径、覆盖范围与局限；报告与展示中引用数据来源时以本表为准。
> 检索日期：2026-12-03。面板其余部分为固定种子 `RANDOM_SEED=42` 生成的仿真填充，详见 `data-dictionary.md`。

## 1. 总体口径

- **面板粒度**：一所学校 × 一个省份 × 一个年份；规模保持 50 校 × 10 省 × 2019–2024 共 6 年。
- **科类口径（重要）**：每省只取一条可比口径——新高考省取物理类 / 综合改革，老高考省取理工；历史类、文史类、中外合作办学等其他类别不纳入面板，不在同一字段混填。
- **真实覆盖范围**：2024 年面板内全部 10 省的省级基线（批次线、考生规模），以及深圳大学在这 10 省的 10 条录取记录；其余 49 校、其余年份仍为仿真。
- **外部验证**：深圳大学（`school_id=S050`）按外部验证校留出，其真实记录**不参与模型训练**，供 B / C 做泛化验证。

## 2. 院校级真实记录（深圳大学，2024）

| school_id | 省份 | 科类口径 | min_score | min_rank | 来源 |
| --- | --- | --- | --- | --- | --- |
| S050 | 广东 | 物理类 | 588 | 30502 | 深大本科招生网 2024 录取要点 <RichMediaReference>["https://zs.szu.edu.cn/__local/E/97/46/F922FB267E901D4E620467B87D5_C98D32F2_2F9034.pdf"]</RichMediaReference> |
| S050 | 山东 | 综合改革 | 594 | 26046 | 深大 2024 录取情况 PDF <RichMediaReference>["https://zs.szu.edu.cn/__local/5/90/AC/D116685BE00614131E91A8E6FB6_6AF95345_2A4EE.pdf"]</RichMediaReference> |
| S050 | 河南 | 理工 | 613 | 15403 | 同上 2024 录取情况 PDF |
| S050 | 四川 | 理工 | 618 | 15563 | 同上 2024 录取情况 PDF |
| S050 | 湖南 | 物理类 | 611 | 10070 | 同上 2024 录取情况 PDF |
| S050 | 湖北 | 物理类 | 614 | 11396 | 同上 2024 录取情况 PDF |
| S050 | 江苏 | 物理类 | 622 | 15670 | 同上 2024 录取情况 PDF |
| S050 | 浙江 | 综合改革 | 639 | 18594 | 同上 2024 录取情况 PDF |
| S050 | 河北 | 物理类 | 598 | 16454 | 同上 2024 录取情况 PDF |
| S050 | 安徽 | 物理类 | 608 | 20750 | 同上 2024 录取情况 PDF |

补充说明：

- 上表均为普通类主科类最低分与对应排位；历史 / 文史、中外合作办学、艺体类等记录未纳入面板。
- 广东物理类要点表中的"控制线 532"为特殊类型招生控制线（特控线），不是本科线；`batch_line` 字段统一取本科 / 一段线，特控线不单独入库。
- 深大在其余省份、其余年份的记录，以及 `plan_count`、预算、师资、在校生规模，本轮仍为仿真。

## 3. 省级真实基线（2024）

| 省份 | 科类口径 | batch_line（本科 / 一段线） | province_candidates（考生规模） | 来源 |
| --- | --- | --- | --- | --- |
| 广东 | 物理类 | 442 | 450961 | 广东考试院分数段通知 <RichMediaReference>["https://eea.gd.gov.cn/tzgg/content/post_4445714.html"]</RichMediaReference> |
| 山东 | 综合改革 | 444 | 约 66.6 万 | 山东省政府 / 考试院一分一段表 <RichMediaReference>["http://www.shandong.gov.cn/art/2024/6/26/art_97560_643244.html"]</RichMediaReference> |
| 河南 | 理工 | 396（本科二批） | 559544 | 河南省政府 / 考试院分数线与分数段表 <RichMediaReference>["https://m.henan.gov.cn/2024/06-25/3012665.html"]</RichMediaReference> |
| 四川 | 理工 | 459（本科二批） | 301825 | 四川省教育考试院理科分段表 <RichMediaReference>["https://www.sceea.cn/Html/202406/Newsdetail_3742.html"]</RichMediaReference> |
| 湖南 | 物理类 | 422 | 314000（官方物理考生 31.4 万） | 湖南省教育考试院发布会 <RichMediaReference>["http://jyt.hunan.gov.cn/sjyt/hnsjyksy/web/ksyzkzx/202406/t20240624_33335276.html"]</RichMediaReference> |
| 湖北 | 物理类 | 437 | 244295 | 湖北省教育考试院首选物理一分一段表 <RichMediaReference>["http://www.hbea.edu.cn/html/2024-06/14293.html"]</RichMediaReference> |
| 江苏 | 物理类 | 462 | 245739 | 江苏考试院物理等科目类逐分段表 <RichMediaReference>["https://gaokao.chsi.com.cn/gkxx/zc/ss/202406/20240625/2293299969.html"]</RichMediaReference> |
| 浙江 | 综合改革 | 492（第一段） | 281057 | 浙江省教育考试院分段线与分数段表 <RichMediaReference>["https://www.zjzs.net/art/2024/6/25/art_45_9746.html"]</RichMediaReference> |
| 河北 | 物理类 | 448 | 382902 | 河北省教育考试院分数线与一分一档表 <RichMediaReference>["http://www.hebeea.edu.cn/c/2024-06-24/488736.html"]</RichMediaReference> |
| 安徽 | 物理类 | 465 | 313412 | 安徽省教育招生考试院分数线与分档表 <RichMediaReference>["https://www.ahzsks.cn/nw4fpmayk45tcf96ts6j5mka4b7v.htm"]</RichMediaReference> |

补充说明：

- `batch_line` 统一取本科批次最低控制线；老高考省的一本线、新高考省的特控线 / 第二段线未单独入库。
- `province_candidates` 为对应科类考生规模：官方公布人数直接采用；其余取一分一段表累计人数，部分为近似量级，用于省级环境特征，不做精确到人的统计推断。
- 省级基线覆盖 2024 年该省**所有院校记录**的 `batch_line`、`province_candidates` 两个字段；其余字段仍为仿真。

## 4. 字段真实 / 仿真归属

| 字段 | 2024 十省 | 其余省份 / 年份 |
| --- | --- | --- |
| `min_score`、`min_rank` | 仅深大 S050 十行真实；其余院校仿真 | 仿真 |
| `batch_line`、`province_candidates` | 十省真实基线 | 仿真量级 |
| `school_name` / `school_id` | S050 为真实校名"深圳大学"；其余 S001–S049 占位 | 占位编号 |
| `category` | 深大归为"本科"（非 985 / 211） | 仿真分层 |
| `plan_count`、`school_budget`、`teacher_count`、`student_count` | 仿真（深大招生计划数可后续从招生计划表补录） | 仿真 |

## 5. 已知局限（报告需如实说明）

1. **院校级真实样本仅深大 1 所、10 条记录**，不是全量真实院校数据；面板主体仍是仿真填充，不能表述为"全部来自公开真实数据集"。
2. 考生数多为一分一段累计近似量级；河南 / 四川一批线、浙江二段线、各省特控线未入库；深大计划数、预算、师资、规模仍为仿真。
3. 历史类、文史类、中外合作、艺体类口径未纳入面板；跨省对比只在物理 / 理工 / 综合改革口径内进行。
4. 仿真部分的变量相关方向由生成公式显式建模，用于课程演示数据链路，不代表真实录取因果关系。

## 6. 复现与维护

- 锚点取值集中登记在 `src/collection/real_anchors.py`；调整真实记录时先改该模块，并同步更新本文档。
- 生成顺序：仿真面板 → 省级基线覆盖 → 院校记录覆盖 → 脏数据注入（真实锚点跳过注入）。
- 后续若补充更多真实院校 / 年份，按"先登记来源与口径 → 再写入锚点 → 重跑 A 链路"的顺序进行。

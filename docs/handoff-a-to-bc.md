# A 模块交接说明（采集 / 预处理 / 存储 → B、C）

> 负责人：A。本文档说明 A 模块已交付的代码、数据集、服务接口与已知注意事项，方便 B（Spark 分析 / PCA / 验证）和 C（建模 / 平台 / 统稿）直接接手。
> 数据字典见 [`data-dictionary.md`](./data-dictionary.md)；部署与复现步骤见 [`../deploy/README.md`](../deploy/README.md)。
>
> **开工状态（2026-12-12 VM 已重跑，分支 `feature/anchor-szu-2026`，本地提交 `89611a2`、`ca0cff6` 及 2026-12-12 续采提交均尚未 push）**：A 模块链路此前已随 PR #9 合并 `main`（1559 条 / 外部 69）。本轮续采把 `panel_raw.csv` 增至 **1604 条 / 外部 114**（在深大 2026 十省、中大 / 广大 2025、中大 / 广大 2026 广东基础上，新增中大 / 广大 2026 外省各 7 省专业组投档代理；其中 31 条为第三方代理），训练主表仍 1490。**2026-12-12 已在 VM 清空并重灌 Mongo / Kafka，完整链路重跑通过，`data/processed/` 与 `admission-raw.jsonl` 均为 1604 口径并已回传仓库（MD5 见 §2.2）**；B、C 可直接按外部 114 条重跑（见 §4.1、§7.4）。注意：1604 口径目前在 `feature/anchor-szu-2026` 分支、**尚未 push / 合并**；合并前 B、C 可先基于 `main`（1559）开发，待 A 合并后再拉取并重跑。B、C 开工前先 `git pull origin main` 拉已合并底表；从 `main` 建自己的 `feature-成员-模块` 分支开发，完成后提 PR 由 A 统一合并，不要直接往 `main` 推送。

> **2026-12-15 Issue#20 历史记录（已于 2026-12-19 由 PR #26 合并，现状见下一条）**：A 侧已在 `feature/issue20-school-category-budget` 完成本地 file 模式重跑。S049 广州大学补 2024 年度本级决算本年收入合计 **36.91 亿元**；S014/S015/S023/S032 改为 `双一流`，普通本科机器值仍为 `本科`。`panel_clean.csv` 仍为 **1604 行 / 47 校**，类别行分布为 985=243、211=564、双一流=155、本科=642；`school_budget` 非空 703 行，外部 114 行（S001=28、S049=26、S050=60）全覆盖。计划数审计列（`plan_count_break` / `break_type` / `revision_review` / `plan_count_note`）维持 375 非空 / 1229 缺失、`plan_count_break=1` 33、残差复核 9；外部 114 行中仅深大广东 2022–2026 五格有计划值，其余 109 行 null。MD5：`school_features.csv=1bc0fe00cb531b8d73eabe14fd0903ac`、`panel_raw.csv=2b1f15c2e6288eeb670a7a270f3ea58b`、`panel_clean.csv=ec0bd3f244361cf6336df53f307a2fc1`。本次未跑 VM/Kafka/Mongo，`admission-raw.jsonl`、`panel_from_mongo.csv/.parquet` 仍是 2026-12-14 旧链路产物；C 复核合并后，B 需按新四档类别和预算重导特征、重跑划分，旧 train/val/test 指纹不再作为最终指纹。

> **2026-12-19 PR #26 已复核合并（`202d35f`）**：24 校 2024 决算预算全部通过（12 条补留官方 PDF SHA256），`school_features.csv` 预算 **47/47 校全覆盖**，与 `data/evaluation/final/panel_clean_pr26_candidate.csv` 逐校一致（最大差 0.00 亿元）。按 PR 约定 `panel_raw.csv` / `panel_clean.csv` 未随该 PR 提交，所以 `data/processed/panel_clean.csv` 仍是旧口径（预算 703 行 / 23 校），仅作历史复现；训练与回测统一使用 PR26 候选面板（预算 1,604/1,604；归档含完整标签，仅结案后复现，不得据此重新选型）。本文 §2、§5、§7 中"23 校有真值 / 24 校留空"均指 2026-12-15 前的旧口径。

## 1. 当前状态

A 模块链路已在 VM 内跑通并验证：

```
真实台账回灌面板 → CSV 转 JSONL → Kafka 分发 → Python 消费清洗 → MongoDB 入库 → CRUD 演示 → 导出 CSV / Parquet
```

最新 VM 实跑统计（2026-12-12，完整 Kafka 链路；离线 file 链路口径一致）：

| 环节 | 数值 | 说明 |
| --- | --- | --- |
| 原始记录 | 1604 | 真实台账 1490 + 锚点 114，未注入脏数据 |
| 去重剔除 | 0 | 唯一键 `school_id + province + year`，保留首条 |
| 目标缺失剔除 | 0 | `min_rank` 无缺失、无异常（位次 1013–301497） |
| `plan_count` 填补 | 1234 | 粤 / 鲁 / 浙部分省年已采真值 370 行；其余 1234 行（含外部锚点 114 条，均无分省计划数映射）同校均值 → 全局均值 → 常数 60 兜底，仅缺失行打 `plan_count_imputed` 标记 |
| **清洗后入库** | **1604** | MongoDB 集合与导出 CSV / Parquet 均为 1604 行 |

面板范围（raw 与清洗后一致，2026-12-12 VM 实跑）：47 所院校；年份 2021、2022–2026（2021 仅深大锚点 10 条），无 2019/2020。年份分布：2021=10、2022=321、2023=325、2024=351、2025=451、2026=146。

锚点校（raw，合计 114 条）：`S001` 中山大学 28 条（2024/2025 各 10 + 2026 广东及鲁、湘、鄂、苏、浙、冀、皖共 8 省）、`S049` 广州大学 26 条（2024/2025 各 9 + 2026 广东及鲁、湘、鄂、苏、浙、冀、皖共 8 省；2024/2025 浙江无招生，2026 浙江为新增招生）、`S050` 深圳大学 60 条（2021–2026 每年十省）。均按外部验证校留出，**不参与训练**；训练主表仍为 1490 条、训练侧年份 2025=422、2026=120 不变。第三方代理累计 31 条：2025 年中大 9 省、广大 8 省（高考直通车转载学校分专业录取），以及 2026 年中大 / 广大各 7 省（掌上高考 / 本地宝专业组投档转载；其中山东 2026 分数为按一分一段反查的等效分，`confidence=较高`，报告须显著标注）；广东各年为省考试院官方投档值。2026 年河南、四川因口径存疑（疑似含护理 / 中外合作等单列组，或仅给调档分、无位次）本轮留空、未估算。每省只取物理类 / 理工 / 综合改革一条主线口径，历史 / 文史 / 中外合作 / 专项 / 国际班不纳入。来源与口径见 [`data-sources.md`](./data-sources.md) §2.1A、§2C、§2D。

## 2. 交付物清单

### 2.1 代码（仓库 `src/`）

| 路径 | 作用 |
| --- | --- |
| `src/common/config.py` | 路径、Kafka / Mongo 连接参数、年份与规模等配置（可读环境变量 `.env` 覆盖） |
| `src/collection/generate_panel_data.py` | 生成仿真面板原始数据，注入脏数据（旧入口，保留备查；真实回灌已切到 `build_real_panel.py`） |
| `src/collection/build_real_panel.py` | **真实面板回灌入口**：读真实录取台账 + 三校锚点 + 2024 省级基线，对齐面板 schema 输出 `panel_raw.csv`；纯标准库，离线可跑 |
| `src/collection/csv_to_jsonl.py` | 原始 CSV → 一行一条 JSON 的 JSONL（本地转换，不连 Kafka） |
| `src/collection/clean_preprocess.py` | 消费 Kafka（或 `--source file` 直读 CSV）并清洗，输出干净面板表 |
| `src/storage/db.py` | MongoDB 连接单例 |
| `src/storage/ingest.py` | 按唯一键 upsert 入库，重复执行不产生重复记录 |
| `src/storage/crud_demo.py` | 增删改查演示，演示记录带 `_demo` 标记并自动清除 |
| `src/storage/export.py` | 从 MongoDB 导出 CSV / Parquet |
| `src/collection/kafka_producer.py` | Python 生产者参考实现（见 §5 已知问题，实际投递走命令行） |

### 2.2 数据集（已同步到仓库 `data/`）

| 文件 | 内容 | 给谁用 |
| --- | --- | --- |
| `data/raw/panel_raw.csv` | 回灌后面板原始表（**1604 行**，含追溯列；MD5 `cc42bb0732ca9ab95a80905c36d6f484`） | 留存备查 |
| `data/raw/admission-raw.jsonl` | 逐条 JSON，Kafka 投递用（**1604 条**，MD5 `caef725779129a7f4a362075ce40dfd0`） | 留存备查 |
| `data/processed/panel_clean.csv` | 清洗后面板表（**1604 行**，MD5 `a841e4de6531d90b4a8a3bda519f1a3f`） | B、C 离线读取首选 |
| `data/processed/panel_from_mongo.csv` | 从 MongoDB 导出的面板表（**1604 行**，MD5 `6501c30211e0da252e028e086f38f081`） | B、C 核对库内数据 |
| `data/processed/panel_from_mongo.parquet` | 同上 Parquet 版本（**1604 行**，MD5 `5d73c7d775b7ffdf097b0c5a776830ef`） | Spark / 平台读取 |

> 注：以上 5 个文件均为 2026-12-12 VM 完整 Kafka 链路实跑后回传，远端与本地 MD5 逐一核对一致；`panel_clean.csv` 与 `panel_from_mongo.csv` 行数相同（1604 数据行，文件含表头 1605 行），字段顺序 / 布尔表示差异导致 MD5 不同属正常。

### 2.3 服务（VM 单机）

| 服务 | 连接 | 主题 / 库 / 集合 |
| --- | --- | --- |
| Kafka 3.7.1（KRaft） | `localhost:9092` | 主题 `admission-raw` |
| MongoDB 7.0.14 | `mongodb://127.0.0.1:27017` | 库 `admission`，集合 `panel_records` |

## 3. 字段与接口约定

### 3.1 字段清单

| 字段 | 含义 | 角色 | 备注 |
| --- | --- | --- | --- |
| `school_id` | 学校编号（47 校，`S001` 起） | 标识 / 分组键 | 不直接入模 |
| `school_name` | 学校真实名称 | 标识 | 不直接入模 |
| `province` | 省份 | 类别特征 | 待 B 编码 |
| `year` | 录取年份（2021、2022–2026） | 面板时间维 | 可作趋势特征 |
| `min_rank` | **录取最低位次（预测目标 y）** | 目标变量 | 越小越靠前；入库为浮点，入模前转整型 |
| `min_score` | 录取最低分 | 展示换算 | 约定不入模；部分行仅位次无分、留空 |
| `plan_count` | 招生计划数 | 数值特征 | 粤鲁浙部分省年为真值，其余缺失兜底；填补行见 `plan_count_imputed` |
| `province_segment_count` | 旧省份考生数存档（原 `province_candidates`，2026-12-12 改名） | 数值（仅存档） | 仅 2024 十省，口径混杂（科类分段累计 / 物理类考生 / 夏季约数），**禁止入模**；其余年份不回填 |
| `candidates_total` | 高考报名总数（原则上含春季 / 对口 / 高职单招） | 数值特征 | 2022–2025 部分省年官方值，取不到留空、不估算、不反推 |
| `candidates_summer` | 夏季统一高考 / 普通高考实际参考人数 | 数值特征 | 2022–2025 部分省年官方值（个别为报名 / 编场口径，已在台账 note 标注），取不到留空 |
| `batch_line` | 批次控制线（物理 / 理科本科线，浙江为一段线） | 数值特征 | 2022–2025 大部分省年已采（2024 十省齐全）；2021 / 2026 留空 |
| `school_budget` | 学校年度预算（亿元） | 数值特征 | **47/47 校台账真值全覆盖**（2026-12-19 PR #26 复核合并 24 校 2024 决算；取部门预算/决算本年收入合计折亿元），每校一个常数值；旧 `panel_clean.csv` 的 703 行（23 校）为旧链路口径，仅历史复现 |
| `teacher_count` | 专任教师数（人） | 数值特征 | 47 校台账真值全覆盖（部分概数，口径见台账备注） |
| `student_count` | 在校生规模（人） | 数值特征 | 47 校台账真值全覆盖（全日制口径，含否留学生见备注） |
| `category` | 院校层次（985 / 211 / 双一流 / 本科） | 类别特征 | 2026-12-15 起为四档；`双一流` 指第二轮双一流非 211 高校，`本科` 表示普通本科。B 需同步 one-hot、分折和特征 manifest |
| `plan_count_imputed` | `plan_count` 是否被填补 | 标记字段 | `true` / `false`，便于追溯 |

### 3.2 取数方式（B、C 任选）

- **离线文件（推荐）**：直接读 `data/processed/panel_clean.csv` 或 `panel_from_mongo.parquet`，不依赖服务在线。
- **直连数据库**：`MongoClient("mongodb://127.0.0.1:27017")` → 库 `admission` → 集合 `panel_records`；查询键 `school_id + province + year`。
- 需要回到原始脏数据做对比时，读 `data/raw/panel_raw.csv`。

### 3.3 已完成 / 留给下游的处理边界

- **A 已完成**：去重、异常位次置空、目标缺失剔除、`plan_count` 均值填补与标记、导出。
- **留给 B**：类别变量编码（`province`、`category`）、数值特征标准化、相关性筛选、PCA 降维、入模特征清单。
- **C 注意**：`min_rank`、`min_score` 在库内是浮点，建模前请规整为整型；`min_score` 仅作展示，不作特征。

### 3.4 下游本地环境搭建（B、C）

- **不需要接入 A 的虚拟机**：B、C 在自己电脑上开发即可，不用启动 Kafka / MongoDB，也不要尝试连 A 的 VM；默认读仓库 `data/processed/` 下的离线 CSV / Parquet。只有需要核对库内原始记录时，才参考 §3.2 的直连方式。
- **Python 环境**：建议 Python 3.12，各自建虚拟环境后安装统一依赖：

```bash
python -m venv .venv
# macOS / Linux: source .venv/bin/activate    Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

- **分工依赖**（版本以 `requirements.txt` 为准）：

| 角色 | 关键依赖 | 备注 |
| --- | --- | --- |
| 通用 | `pandas`、`numpy`、`pyarrow`、`PyYAML` | 读 CSV / Parquet、基础处理 |
| B | `pyspark==3.5.2`、`matplotlib`、`seaborn` | 本机还需装 JDK 11 或 17 才能跑 pyspark |
| C | `scikit-learn==1.5.1`、`xgboost==2.1.0`、`matplotlib`、`seaborn`、`streamlit==1.37.0` | 建模、评估、交互页面 |

- 新增或调整依赖先在群内同步，由 A 归口更新 `requirements.txt`，不要私自装不一致版本。

## 4. 给下游的对接要点

### 4.1 给 B（分析 / PCA / 验证）

**上手清单：**

1. 拉最新代码：`git pull origin main`，建议从 `main` 建自己的 `feature-b-spark-pca` 分支开发，完成后提 PR 给 A 合并，不要直接推 `main`。
2. 离线读 `data/processed/panel_clean.csv`（**1604 行 / 外部 114，其中训练主表 1490**，2026-12-12 VM 实跑）；Spark 场景可直接用 `panel_from_mongo.parquet`。
3. 先做描述统计与分组对比（按 `category`、`province`、`year`），目标变量为 `min_rank`。
4. 类别编码 `province`、`category`；数值特征标准化；相关性筛选；PCA 降维并输出方差解释；最后形成入模特征清单交 C。
5. 字段口径、缺失与填补标记见 `data-dictionary.md`；依赖版本以 `requirements.txt` 为准，`pyspark` 落地时按需安装并核对版本。
6. 外部验证校：`S001` 中山大学、`S050` 深圳大学、`S049` 广州大学（真实锚点记录）先留出不参与训练；其余可按 `school_id` 再留出若干所作为泛化验证集，留出比例与 C 商定。

**对接提醒：**

- 目标变量：`min_rank`；建议先做描述统计与分组对比（按 `category`、`province`、`year`）。
- 面板为「学校 × 省份 × 年份」，做时间趋势或跨校对比时注意同一 `school_id` 的跨年份关联。
- 外部验证校划分：三锚点校 `S001 / S049 / S050` 已留出不参与训练；其余院校可再按 `school_id` 留出若干所作为泛化验证集，具体留出比例由 B、C 商定。
- VM 内已有 Spark `spark-3.5.3-bin-hadoop3`；`requirements.txt` 暂锁 `pyspark==3.5.2`，版本兼容性由 B 落地时核对。
- **外部验证集已由 100 条增至 114 条（2026-12-12 VM 已刷新）**：本轮新增中大 / 广大 2026 外省各 7 省（鲁、湘、鄂、苏、浙、冀、皖）共 14 条专业组投档代理；训练主表仍为 1490 条、训练侧年份 2025=422 / 2026=120 不变。第三方代理累计 31 条（2025 年 17 + 2026 年 14；山东 2026 分数为一分一段反查等效分，`confidence=较高`），B 的外部特征 / coverage / manifest / PCA / 验证指标请直接按 **114 条**重跑；`features_train.csv` 行数不变（1490 行）。PR #7 的 `results/features_external.csv`（59 行）及此前按 69 / 98 / 100 重跑的产物均为旧口径，不要直接合并为最终结果。三校整校留出机制不变；2026 年河南、四川因口径存疑暂留空，待省考试院本科批投档表或学校分专业数据发布后再补（见 §7.4）。

### 4.2 给 C（建模 / 平台 / 统稿）

- 建模特征以 B 输出的筛选清单为准；平台数据源可用 `panel_from_mongo.parquet` 或 B 产出的特征表。
- 评估指标按方案：MAE、RMSE、R²、特征重要性；模型先交 B 独立验证再定稿。
- 交互页面按学校 / 省份 / 年份检索时，用 `school_id` + `province` + `year` 定位记录。

## 5. 已知问题与局限（报告需如实说明）

1. **真实台账为主、部分字段留空**：面板主体为多省市高校真实录取台账（1490 条），三锚点校 raw 共 114 条（其中 31 条为第三方代理，见 `data-sources.md` §2C/§2D）、留出不训练。校别特征中**专任教师 / 在校生 47 校已全覆盖**，**预算 47 校已全覆盖**（2026-12-19 PR #26 复核合并 24 校 2024 决算；`data/processed/panel_clean.csv` 的 703 行属旧链路产物，建模用 PR26 候选面板）；省级考生数 / 批次线已按 Issue #10 第二步部分回灌 2022–2025（旧 `province_candidates` 改名 `province_segment_count` 仅存档禁入模，新增 `candidates_total` / `candidates_summer`，取不到留空，详见 `data-sources.md` §3 与本文件 §7.5），其余年份与院校按口径留空、未做仿真填充；`plan_count` 仅粤鲁浙部分省年有真值（370 行），其余 1234 行为同校 / 全局均值或常数 60 兜底占位（含外部 114 条）。报告与展示中需如实写明这些覆盖边界、代理来源与填补假设；2026 年河南 / 四川锚点因口径存疑留空，不得用第三方聚合值估算填充。
2. **Kafka 投递方式**：VM 环境下纯 Python 生产者批量投递不稳定（发送超时），实际投递由 Kafka 自带命令行生产者（Java 客户端）完成；Python 侧保留数据生成、JSONL 序列化、消费与清洗逻辑。`kafka_producer.py` 作为 Python 生产者参考实现留存。
3. **数值类型**：`min_rank` / `min_score` 入库为浮点，下游入模前转整型；`plan_count` 已为整型，`plan_count_imputed` 为布尔值。
4. **环境约束**：VM 内存可用约 4.1 GB、磁盘剩余约 6.3 GB；Kafka 堆内存 512 MB，MongoDB 缓存 0.5 GB，避免再叠加重型服务。
5. **B / C 依赖尚未安装**：A 模块依赖（pandas、numpy、pyarrow、pymongo、python-dotenv、kafka-python-ng）已在 VM 虚拟环境装好；`pyspark`、`scikit-learn`、`xgboost`、`matplotlib`、`seaborn`、`streamlit`、`PyYAML` 待对应成员落地时安装，版本以 `requirements.txt` 为准。
6. **遗留文件**：仓库根目录 `docker-compose.yml` 为早期 Docker 方案遗留，当前实际部署以 VM 二进制方式为准（见 `deploy/README.md`）；`dev` 分支已对齐 `main`。

## 6. 在 VM 复现整条 A 链路

前置：Kafka、MongoDB 已启动；`.venv` 已激活。

```bash
cd ~/admission-prediction

# 1. 真实台账回灌面板
python -m src.collection.build_real_panel
# 2. CSV -> JSONL
python -m src.collection.csv_to_jsonl
# 3. 命令行生产者投递到 Kafka
~/bigdata/kafka/bin/kafka-console-producer.sh \
  --bootstrap-server localhost:9092 --topic admission-raw \
  < data/raw/admission-raw.jsonl
# 4. 消费清洗
python -m src.collection.clean_preprocess
# 5. 入库
python -m src.storage.ingest
# 6. CRUD 演示
python -m src.storage.crud_demo
# 7. 导出
python -m src.storage.export
```

调试时清洗端可绕开 Kafka 直读 CSV：`python -m src.collection.clean_preprocess --source file`。

## 7. 待办（A 侧）

- [x] 数据集已回传仓库 `data/` 对应目录，随版本管理供 B、C 读取（2026-12-03：原始 3030 条 / 清洗后 2926 行）；
- [x] 依据本次实跑口径回填 `data-dictionary.md` 的字段单位、类型与缺失处理细节（2026-12-02）；
- [x] `README.md` 正文由早期 Docker 方案勘正为当前 VM 二进制部署步骤（2026-12-02）；
- [x] `dev` 分支对齐 `main`；协作者 B `bluestar0311`、C `xinlanzi` 已具备 write 权限（2026-12-03）。
- [x] 接入 2024 广东 / 山东省级基线与深大真实录取锚点，来源与边界登记到 `data-sources.md`（2026-12-03）；VM 重跑后回填清洗统计与 `data/` 底表。
- [x] 锚点扩充至面板全部 10 省：2024 十省省级基线、深大十省录取记录（2026-12-03）；VM 重跑回填（去重 30、剔除 75、填补 44，入库 2925 行）。
- [x] 深大锚点补录至 2021–2023 三个完整年份（每年 10 省，共 30 条；连同 2024 共 40 条），2020 / 2019 因公开覆盖不全与旧分制未纳入（2026-12-03）；VM 重跑回填（去重 30、剔除 74、填补 43，入库 2926 行）。
- [x] 新增广州大学（S049）2024 年 9 省真实锚点（浙江无普通类计划、缺省），分专业表代理口径；深技大 / 暨大因取数受限本轮未纳入（2026-12-03）；待 VM 重跑回填底表与清洗统计。
- [x] 新增中山大学（S001，985）2024 年 10 省普通录取概况锚点（学校级最低分 / 最低排名）；锚点合计 59 条；VM 重跑回填（去重 30、剔除 74、填补 43，入库 2926 行），底表已回传仓库 `data/`（2026-12-03）。

### 7.1 真实面板回灌（2026-12-05，已并入 `main`）

- [x] 新增 `build_real_panel.py`：以 `data/real/admission_real_extended.csv`（1490 条）为主体，并入三锚点校 59 条，输出真实面板 `data/raw/panel_raw.csv`，共 **1549 条 / 47 校**；年份口径 2022–2026，2021 仅保留深大锚点 10 条。
- [x] 校别特征从 `school_features.csv` 回填（预算 / 师资 / 在校生）；台账取不到的留空，不做仿真填充。特征策略已定（2026-12-05）：留空交 B 插补，A 不基准填充、不删列。`plan_count` 首批已从粤鲁浙投档表采真值入 `plan_count_map.csv`（370 行）；其余留空，清洗环节同校均值（兜底常数 60）填补，仅缺失行打 `plan_count_imputed` 标记。
- [x] 2024 十省省级基线已回填；2026-12-12 起旧 `province_candidates` 改名 `province_segment_count`（口径混杂、仅存档禁入模），并新增 `candidates_total` / `candidates_summer`，2022–2025 部分省年回灌、取不到留空（见 §7.5、`data-sources.md` §3）；追溯列 `track / source_type / confidence / source_url / is_proxy` 原样保留（`is_proxy` 为外部第三方代理显式标记，见 §7.5）。
- [x] **VM 链路已跑通并两次刷新**：2026-12-05 首次跑通离线 file 与完整 Kafka 两条链路；2026-12-06 按最新校别台账与分省计划数映射重跑完整 Kafka 链路——去重 0、目标缺失剔除 0、`plan_count` 真值 370 行 / 缺失兜底 1179 行、清洗后入库 **1549** 条；`panel_clean.csv`、`panel_from_mongo.csv/.parquet`、`admission-raw.jsonl` 已按本次 VM 实跑结果回传仓库，均为 1549 口径。
- [x] 特征策略已定（2026-12-05）：校别 / 省级缺失字段**留空交 B 插补**，A 不基准填充、不删列。
- [x] 47 校专任教师 / 在校生已回填台账（2026-12-05 扩采；部分为官网概数，口径、年份与来源见 `school_features.csv` 备注）。
- [x] 预算 24 校补齐已完成（PR #26，2026-12-19 复核合并）：24 校 2024 决算全部通过，`school_features.csv` 预算 47/47 校全覆盖；`panel_raw.csv` / `panel_clean.csv` 按 PR 约定未提交，建模使用 PR26 候选面板。
- [ ] 分省 `plan_count` 计划数续采：浙江 PDF 2023–2025、河南 / 四川 / 湖南 / 湖北 / 江苏 / 河北 / 安徽六省及山东 2026 仍缺；补采后回灌面板并在 VM 重跑刷新。
- [x] 最终入库产物已在 2026-12-06 VM 重跑 `clean_preprocess → ingest → export` 刷新回传（`panel_raw.csv` 1549 条口径不变，本次与 VM 重建结果一致）。

### 7.2 方案甲首批：深大 2025 锚点与 VM 刷新（2026-12-10）

- [x] 深大（`S050`）2025 年十省普通类录取锚点 10 条（官方招生网分省页 + 全国录取 PDF；排除中外合作 / 历史 / 地方专项），外部验证集 59→**69**、面板 1549→**1559**，年份分布 2025=432；训练主表仍为 1490 条、训练侧年份分布不变。
- [x] VM 完整 Kafka 链路重跑并回传：去重 0、目标缺失剔除 0、`plan_count` 真值 370 / 兜底 1189（含外部 69 条）、清洗入库 **1559**；`panel_raw.csv` 与 VM 重建结果 MD5 一致，`admission-raw.jsonl`、`panel_clean.csv`、`panel_from_mongo.csv/.parquet` 已回传仓库。
- [x] 中大 / 广大 2025 年已回灌（2026-12-10）：广东为省考试院官方投档值（中大 628/10616、广大 557/71501），其余 9 / 8 省为高考直通车学校分专业转载代理（共 17 条，`confidence=较高`，报告须显著标注）；广大浙江无普通招生。深大 2026 十省已全部采齐（豫 / 川科类标签随新高考改为物理类，分数位次不变）。
- [x] 中大 / 广大 2026 广东官方值已回灌（625/13126、559/79622）；2026 其余 9 省因官方分专业页未发布、第三方专业组口径冲突，按规则留空，待官方发布后续采。
- [ ] B 基于 **114 条**外部集重跑 `panel_analysis.py` / `validate_predictions.py` / `plot_pca.py`（VM 已刷新为 1604 / 外部 114），更新 `results/` 外部特征、coverage、manifest、PCA / rank 等产物（训练特征行数仍 1490）；`validate_predictions.py` 的预测表条数须与外部集匹配。
- [ ] C 的方案甲 / 丙讨论（PR #8）保持不合并；待外部集年份覆盖与时间外推诊断落地后，由团队决定保留或关闭该讨论稿。

### 7.3 续采回灌与待办（2026-12-10 续采 / 2026-12-11 VM 刷新，分支 `feature/anchor-szu-2026`）

- [x] 本地回灌与校验：`panel_raw.csv` 1590 行 / 47 校，外部 100（S050=60、S001=21、S049=19，其中第三方代理 17），训练 1490；年份 2025=451、2026=132（训练侧 422/120）；主键 0 重复、`min_rank` 无缺失、`plan_count` 真值 370；MD5 `010cf4a5151d0cd0efd389cf437b44cf`。
- [x] VM 全链路重跑（2026-12-11，清 Mongo 旧 1559 / 重建 Kafka topic 已获确认）：raw → JSONL（1590）→ Kafka offset 1590 → clean（去重 0、目标缺失 0、plan 真值 370 / 兜底 1220、clean 1590）→ ingest（集合 1590、演示残留 0）→ export（CSV / Parquet 均 1590）；5 个产物 SFTP 回传并与远端 MD5 一致（见 §2.2），本文件与 `data-dictionary.md` 已回填。
- [x] 本地提交 `89611a2`、`ca0cff6` 及 2026-12-12 续采提交（含代码、raw、文档、VM 产物）；[ ] push、开 PR（外部写，需用户显式确认）；合并后通知 B、C 按外部 114 条重跑。
- [ ] 代理 31 条待各省考试院投档表复核；2026 中大 / 广大河南、四川仍留空（详见 §7.4），待官方口径确认后续采。

### 7.4 2026 外省续采与 VM 第四次刷新（2026-12-12）

- [x] 中大 / 广大 2026 外省各补 7 省（鲁、湘、鄂、苏、浙、冀、皖）共 14 条，来源等级 `proxy_gk`（掌上高考全国汇总 / 本地宝 / 湖北招生考试网等专业组投档转载），`confidence=较高`；山东 2026 官方投档表只给位次，637 / 572 等分数为按一分一段反查的等效分，已在 `data-sources.md` 显著标注。
- [x] 河南、四川留空：中大河南聚合值 629/4848 无法排除中法核 / 护理单列组；广大河南 561/46342 疑似中外合作（旅游管理中法合作）高收费单列；中大四川仅见 B 段调档分 640、无位次且疑似医学单列，广大四川无可靠值。均按"取不到可靠口径就留空、不估算"处理，候选与疑点登记在 `data-sources.md` §2C/§2D。
- [x] 本地 `build_real_panel` 校验：面板 1604 行 / 47 校、外部 114（S050=60、S001=28、S049=26）、训练主表 1490、训练侧 2026=120 不变；年份 2026=146；`plan_count` 真值 370 / 兜底 1234；位次缺失 0、主键重复 0；`panel_raw.csv` MD5 `cc42bb0732ca9ab95a80905c36d6f484`。
- [x] VM 清空 Mongo（删旧 1590）、重建 `admission-raw` topic 后完整重跑：JSONL 1604 → Kafka offset 1604 → clean（去重 0、目标缺失 0、plan 兜底 1234、clean 1604）→ ingest（集合 1604、CRUD 残留 0）→ export（CSV / Parquet 均 1604）；5 个产物 SFTP 回传并与远端 MD5 一致（见 §2.2），Mac 仓库已同步。
- [x] `data-sources.md`、`data-dictionary.md`、本文件已按 1604 / 114 / 31 回填。
- [x] 本轮改动已本地提交（不 push）；[ ] push / 开 PR / 合并 `main` 需用户显式确认。合并后通知 B 按 114 条重跑分析 / 验证 / PCA，C 重跑划分（训练 1490 不变，train / val 指纹应不变；外部 test 条数随划分变化，以 C 实跑为准）。
- [ ] 后续：豫 / 川 2026 待省考试院本科批投档表或学校分专业数据；广大河南先确认是否中外合作单列、中大河南确认是否含护理 / 中法核，再决定是否入库。

### 7.5 Issue #10 第二步：考生数 / 批次线分口径回灌、schema 改名与 is_proxy 标记（2026-12-12，VM 已重跑）

- [x] 按 C 在 Issue #10 的拍板（方案①）：旧 `province_candidates` 物理改名为 `province_segment_count`，2024 十省旧值保留、不清空不删；`data-dictionary.md` 写死"口径混杂（科类分数段累计 / 物理类考生数 / 夏季参考约数三类），仅存档备查、禁止入模"。新增 `candidates_total`（高考报名总数，原则上含春季 / 对口 / 高职单招）与 `candidates_summer`（夏季统一高考 / 普通高考实际参考），严格分口径，取不到留空、不估算、不反推、不跨口径顶替。
- [x] 新增台账 `data/real/province_exam_stats.csv`（17 列，含 total / summer / batch 各自 note 与 source_url、segment_note）；`build_real_panel.py` 改为按 (省, 年) 从该台账回灌，`config.RAW_FIELDS`、`clean_preprocess.NUMERIC_COLS` 同步；旧 `real_anchors.REAL_PROVINCE_BASELINES` 保留，仅供已弃用的 `generate_panel_data.py` 备查。
- [x] 覆盖（十省 × 四年，有值省数）：batch 2022/23/24/25 = 10/6/10/9；total = 3/5/6/6；summer = 3/3/4/4。三层口径最完整的是山东（报名 / 夏季报名 / 实考）、湖南（报名 / 统考 / 普通实考）、四川（报考 / 统考）、安徽（全口径 / 实考）；江苏、浙江仅总报名（含单独考试），广东仅夏季口径（含春季的全口径 total 留空），湖北"参加高考"为普通 + 技能合计、2025 的 39.15 万为普通高考报名而非严格实考，均已在 note 标注。留空清单与原因见 `data-sources.md` §3.2。
- [x] 本地 build：仍 1604 行 / 47 校、外部 114、训练主表 1490 不变；`panel_raw.csv` MD5 `83128b4782ef7892fbdc5ec0f5081140`（全量行中非空：segment 351、total 736、summer 526、batch 1268）。
- [x] **VM 已在 schema 变更后清库重跑**（删 Mongo 旧 1604、重建 `admission-raw` topic，offset 1604）：clean 1604（去重 0、目标缺失 0、plan 兜底 1234），clean 列含 `province_segment_count`/`candidates_total`/`candidates_summer`/`batch_line` 且无旧 `province_candidates`，非空分别为 351 / 736 / 526 / 1268；ingest 1604、CRUD 残留 0；export CSV / Parquet 均 1604。产物 MD5：`panel_raw.csv` `83128b4782ef7892fbdc5ec0f5081140`、`admission-raw.jsonl` `6e7e481b4ff1a35e91d32a684af8e12f`、`panel_clean.csv` `db7dc45bd71c15965cfb605d3780df92`、`panel_from_mongo.csv` `12f122be3c840cb0aec11de95f5fb76d`、`panel_from_mongo.parquet` `c9ee24196576ece02214bee478513c09`，已回传 Mac 仓库。B、C 拉取后需重新 clean 与重跑。
- [x] **is_proxy 显式标记（2026-12-12 追加，按 C 建议）**：新增派生追溯列 `is_proxy`（`build_real_panel.py` 输出；JSONL 为原生布尔，clean / Mongo / export 均透传，CSV 中为 `True`/`False`）。仅外部三校 `S001`/`S049`/`S050` 且 `source_type` 含"第三方"时为 `True`，恰好 **31 条**（S001=16、S049=15；S050 全为官方来源故 0）；主表自身的第三方采集来源（如掌上高考，973 行）一律 `False`，避免把"主表采集来源"误当成"外部推算代理"。`confidence=较高` 仍保留，但全表有 1005 行（含主表第三方采集），不再作为代理的唯一判据；B、C 可直接按 `is_proxy` 分组统计代理样本，报告中代理与官方锚点分开陈述。VM 清 Mongo、重建 `admission-raw` topic 后全链路重跑，规模与统计不变（1604 / 外部 114 / 训练 1490；segment 351、total 736、summer 526、batch 1268）。新产物 MD5：raw `77560f18ec6932811e128c1645fbdeef`、jsonl `abb48f314a4aa236fe3ea754cfa095f3`、clean `acde94cbd41e32e52551a0f1bebc977d`、mongo csv `b141ed3138206eed21da9b5053c37e12`、parquet `3a8f1bca646f189d9016140a128e14cf`，已回传 Mac 仓库。
- [ ] **B 适配（重要）**：`src/analysis/panel_analysis.py` 的 `AUDIT_NUMERIC` 仍硬编码 `province_candidates`（约第 22 行），列改名后 Spark `read_panel` 的 `withColumn(name, F.col(name).cast("double"))` 会因缺列报错。请 B 将其替换为 `candidates_total` / `candidates_summer`（或从审计特征中移除）；`province_segment_count` 按 C 要求禁止入模，不要加入相关性 / 特征。A 未擅自改动 B 的分析脚本。
- [ ] C 此前对 114 推送 / PR 的要求仍待与 B、C 协调并由用户确认：①建议 B 先按 69 重导 `features_external.csv`、C 存档 69 外部评估后再合 114，避免 B 白做；②"代理"已明确为第三方平台转载的真实投档值（非本校 / 同类校推算），并已落地显式 `is_proxy` 列（见上一条；`confidence=较高` 保留但不再作为唯一判据）；③PR 描述写清 69→114 新增 45 条的校 / 年 / 条数 / 代理数。

### 7.6 Issue #12 T2/T3 省级补采、PR #11 合并与后续（2026-12-13，VM 重跑待回填）

- [x] **PR #11（外部锚点 69→114、考生数分口径、`is_proxy`）已由 C 复核通过并合并进 `main`**（merge commit `902b130`，2026-12-13）；C 在复核中撤回"先合 69 再合 114"的旧建议，确认直接合 114。本地 `main` 已 pull 到 `902b130`。
- [x] **T3 补格（5 格）**：2023 鲁 443 / 川 433 / 皖 427 / 豫 409、2025 冀 459，均官方文本，URL 与备注在 `province_exam_stats.csv`。
- [x] **T2 2026 批次线（10 格）**：粤 425、湘 400、苏 456、鲁 442、浙 494、川 435、皖 451、鄂 435、豫 419、冀 443（物理 / 首选物理 / 一段本科主线）；豫 / 川 2025、皖 2024 为新高考首年并合并本一本二（2026 为后续年份，非首年），结构断点已写 `batch_line_note` 与 `data-sources.md`。
- [x] **T2 2026 夏季参考（7 格）**：粤 782200、湘 439200、鲁 720000、川 535000、皖 451000、鄂 393700、冀 609800；苏 / 浙 / 豫留空（苏仅报名 52.1 万、浙约 40 万含单考单招、豫未公布全省分类数），原因与 URL 见 `data-sources.md` §3.3 与台账 note。**湖南口径差异待 C 评估**：2026 严格普通高考 43.92 万 vs 含对口统一高考 46.96 万；2024/2025 的 46.2/46.3 万疑为后者，A 未擅自回溯已合并历史值。
- [x] 台账 `province_exam_stats.csv` 40→**50 行**（2022–2026 五学年 × 十省；2026 仅填 batch/summer，total 按 C 结论不补）。本地 `build_real_panel`：仍 **1604 行 / 47 校、外部 114、训练 1490**；`batch_line` 非空 1268→**1594**（2022–2026 各年全满，2021 无台账）、`candidates_summer` 526→**635**、`candidates_total` 仍 736、segment 351 不变。`panel_raw.csv` MD5 `c3023ac45cc62e4b6baddf3eea762352`、台账 MD5 `6c1d26169799ee9675416468c0dbee2c`。
- [x] **VM 全链路重跑（2026-12-13 已完成）**：同步新台账与 raw（远端 MD5 一致）→ 清 Mongo 旧 1604、重建 `admission-raw` topic → jsonl 1604 / Kafka offset 1604 → clean 1604（去重 0、目标缺失 0、plan 真值 370 / 兜底 1234；summer 635、batch 1594、total 736、segment 351）→ ingest 1604、CRUD 残留 0 → export CSV/Parquet 均 1604。产物 MD5：raw `c3023ac45cc62e4b6baddf3eea762352`、jsonl `1f159789aa25f06755ab2ece95fa22a7`、clean `e433c5c7807654161370459c2ae15f28`、mongo csv `8da54dedaa5f11eb76a0ccb95150108f`、parquet `a77c43965ed7937c4f64241971704cc5`，已回传 Mac 并核对一致。
- [x] **提交与 PR（2026-12-13）**：从最新 `main` 建 `feature/issue12-t2t3-province-stats`，commit `17853b6`，已开 **PR #15**（https://github.com/oKamyi/admission-prediction/pull/15）；已在 Issue #12 贴覆盖统计、MD5、留空清单与湖南口径待评估项（comment `7668848434`）。合并后通知 B、C 拉取并重跑。
- [ ] **T1（Issue #12，分批）**：外部三校 S001/S049/S050 × 十省 × 2024–2026 分省计划数（约 70–80 格），先 2025–2026 后 2024；只填真值、不招生留空不填 0、取不到留空不兜底，保留 `plan_count_imputed`；每批独立 build / VM / 提交。当前外部 114 行 `plan_count` 仍为全局均值兜底 735（`plan_count_imputed=true`）。
- [ ] **选项 1（C 在 PR #14 建议，已回复做）**：先采 2024–2025 十省官方一分一段表，逐省留痕截止档（如 150 分累计），不得与 `province_segment_count` 混口径；排在 T2/T3 与 T1 首批之后。
- [ ] **B 侧（Issue #13，A 不代做）**：`panel_analysis.py:22` 旧列名 `province_candidates` 改 `candidates_total`/`candidates_summer`；按 114 重导 `features_external.csv`（保留 `is_proxy`/`confidence`，`validate_predictions.py` 预测表须 114 条）；PR #8 乙方案表态（候选 S017 苏州大学 / S021 安徽大学，A 倾向 S017）；独立验证。

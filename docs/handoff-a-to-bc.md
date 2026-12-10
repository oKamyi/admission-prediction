# A 模块交接说明（采集 / 预处理 / 存储 → B、C）

> 负责人：A。本文档说明 A 模块已交付的代码、数据集、服务接口与已知注意事项，方便 B（Spark 分析 / PCA / 验证）和 C（建模 / 平台 / 统稿）直接接手。
> 数据字典见 [`data-dictionary.md`](./data-dictionary.md)；部署与复现步骤见 [`../deploy/README.md`](../deploy/README.md)。
>
> **开工状态（2026-12-10，方案甲首批，待合并到 `main`）**：A 模块链路已在 VM 内跑通并验证；面板主体为多省市高校真实录取台账（1490 条），并入三锚点校 69 条，共 1559 条 / 47 校。2026-12-10 补入深大 2025 十省（外部验证集 59→69），B 的外部分析产物需按 69 条重跑（见 §4.1）。离线 file 链路与完整 Kafka 链路结果一致，最终入库产物已按最新台账与计划数映射在 VM 重跑刷新。B、C 开工前请先 `git pull origin main` 拉最新 `data/processed` 底表；从 `main` 建自己的 `feature-成员-模块` 分支开发，完成后提 PR 由 A 统一合并，不要直接往 `main` 推送。

## 1. 当前状态

A 模块链路已在 VM 内跑通并验证：

```
真实台账回灌面板 → CSV 转 JSONL → Kafka 分发 → Python 消费清洗 → MongoDB 入库 → CRUD 演示 → 导出 CSV / Parquet
```

本次 VM 实跑统计（2026-12-10，完整 Kafka 链路；离线 file 链路口径一致）：

| 环节 | 数值 | 说明 |
| --- | --- | --- |
| 原始记录 | 1559 | 真实台账 1490 + 锚点 69，未注入脏数据 |
| 去重剔除 | 0 | 唯一键 `school_id + province + year`，保留首条 |
| 目标缺失剔除 | 0 | `min_rank` 无缺失、无异常（位次 1013–301497） |
| `plan_count` 填补 | 1189 | 粤 / 鲁 / 浙部分省年已采真值 370 行；其余 1189 行（含三锚点校 69 条，均无分省计划数映射）同校均值 → 全局均值 → 常数 60 兜底，仅缺失行打 `plan_count_imputed` 标记 |
| **清洗后入库** | **1559** | MongoDB 集合与导出数据集均为 1559 行 |

面板范围：47 所院校；年份 2021、2022–2026（2021 仅深大锚点 10 条），无 2019/2020。年份分布：2021=10、2022=321、2023=325、2024=351、2025=432、2026=120。

锚点校：`S001` 中山大学 10 条、`S049` 广州大学 9 条、`S050` 深圳大学 50 条（2021–2025 每年十省），合计 69 条，均为公开渠道记录，按外部验证校留出，**不参与训练**。外部集年份覆盖 2021–2025，其中 2025 年为深大十省（2026-12-10 补采）；训练主表仍为 1490 条、训练侧年份分布不变。每省只取物理类 / 理工 / 综合改革一条主线口径，历史 / 文史 / 中外合作不纳入。来源与口径见 [`data-sources.md`](./data-sources.md)。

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
| `data/raw/panel_raw.csv` | 回灌后面板原始表（1559 行，含追溯列） | 留存备查 |
| `data/raw/admission-raw.jsonl` | 逐条 JSON，Kafka 投递用（1559 条） | 留存备查 |
| `data/processed/panel_clean.csv` | 清洗后面板表（1559 行） | B、C 离线读取首选 |
| `data/processed/panel_from_mongo.csv` | 从 MongoDB 导出的面板表（1559 行） | B、C 核对库内数据 |
| `data/processed/panel_from_mongo.parquet` | 同上 Parquet 版本 | Spark / 平台读取 |

> 注：`panel_clean.csv`、`panel_from_mongo.*`、`admission-raw.jsonl` 已按 VM 实跑结果回传仓库，均为 1559 口径；如需复核，可在 VM 重跑 `ingest` / `export` 与库内数据核对。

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
| `province_candidates` | 省份当年考生数 | 数值特征 | 仅 2024 十省真实基线（部分近似量级）；其余年份留空 |
| `batch_line` | 批次控制线 | 数值特征 | 仅 2024 十省真实本科 / 一段线；其余年份留空 |
| `school_budget` | 学校年度预算（亿元） | 数值特征 | 22 校台账真值；其余 25 校留空（取部门预算/决算本年收入合计折亿元） |
| `teacher_count` | 专任教师数（人） | 数值特征 | 47 校台账真值全覆盖（部分概数，口径见台账备注） |
| `student_count` | 在校生规模（人） | 数值特征 | 47 校台账真值全覆盖（全日制口径，含否留学生见备注） |
| `category` | 院校层次（985 / 211 / 本科） | 类别特征 | 待 B 编码 |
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
2. 离线读 `data/processed/panel_clean.csv`（1559 行；其中训练主表 1490、外部锚点 69）；Spark 场景可直接用 `panel_from_mongo.parquet`。
3. 先做描述统计与分组对比（按 `category`、`province`、`year`），目标变量为 `min_rank`。
4. 类别编码 `province`、`category`；数值特征标准化；相关性筛选；PCA 降维并输出方差解释；最后形成入模特征清单交 C。
5. 字段口径、缺失与填补标记见 `data-dictionary.md`；依赖版本以 `requirements.txt` 为准，`pyspark` 落地时按需安装并核对版本。
6. 外部验证校：`S001` 中山大学、`S050` 深圳大学、`S049` 广州大学（真实锚点记录）先留出不参与训练；其余可按 `school_id` 再留出若干所作为泛化验证集，留出比例与 C 商定。

**对接提醒：**

- 目标变量：`min_rank`；建议先做描述统计与分组对比（按 `category`、`province`、`year`）。
- 面板为「学校 × 省份 × 年份」，做时间趋势或跨校对比时注意同一 `school_id` 的跨年份关联。
- 外部验证校划分：三锚点校 `S001 / S049 / S050` 已留出不参与训练；其余院校可再按 `school_id` 留出若干所作为泛化验证集，具体留出比例由 B、C 商定。
- VM 内已有 Spark `spark-3.5.3-bin-hadoop3`；`requirements.txt` 暂锁 `pyspark==3.5.2`，版本兼容性由 B 落地时核对。
- **外部验证集已由 59 条增至 69 条（2026-12-10）**：新增深大 2025 十省，训练主表仍为 1490 条、训练侧年份分布不变。PR #7 合并的 `results/features_external.csv`（59 行）以及 coverage、manifest、PCA / rank 等外部口径产物均基于旧外部集，B 需基于最新 `panel_clean.csv`（1559 行）重跑分析与验证脚本并更新这些产物；`features_train.csv` 行数不变（1490 行）。三校整校留出机制不变，外部 2025 年仅深大 10 条，中大 / 广大 2025 与三校 2026 待续采（见 §7.2）。

### 4.2 给 C（建模 / 平台 / 统稿）

- 建模特征以 B 输出的筛选清单为准；平台数据源可用 `panel_from_mongo.parquet` 或 B 产出的特征表。
- 评估指标按方案：MAE、RMSE、R²、特征重要性；模型先交 B 独立验证再定稿。
- 交互页面按学校 / 省份 / 年份检索时，用 `school_id` + `province` + `year` 定位记录。

## 5. 已知问题与局限（报告需如实说明）

1. **真实台账为主、部分字段留空**：面板主体为多省市高校真实录取台账（1490 条），三锚点校 69 条为公开渠道记录、留出不训练。校别特征中**专任教师 / 在校生 47 校已全覆盖**，**预算仅 22 校有真值、25 校留空**；省级考生数 / 批次线仅 2024 十省有基线，其余年份与院校按口径留空、未做仿真填充；`plan_count` 仅粤鲁浙部分省年有真值（370 行），其余 1189 行（含三锚点校 69 条）为同校 / 全局均值或常数 60 兜底占位。报告与展示中需如实写明这些覆盖边界与填补假设。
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
- [x] 省级 `province_candidates` / `batch_line` 仅回填 2024 十省真实基线，其余年份留空；追溯列 `track / source_type / confidence / source_url` 原样保留。
- [x] **VM 链路已跑通并两次刷新**：2026-12-05 首次跑通离线 file 与完整 Kafka 两条链路；2026-12-06 按最新校别台账与分省计划数映射重跑完整 Kafka 链路——去重 0、目标缺失剔除 0、`plan_count` 真值 370 行 / 缺失兜底 1179 行、清洗后入库 **1549** 条；`panel_clean.csv`、`panel_from_mongo.csv/.parquet`、`admission-raw.jsonl` 已按本次 VM 实跑结果回传仓库，均为 1549 口径。
- [x] 特征策略已定（2026-12-05）：校别 / 省级缺失字段**留空交 B 插补**，A 不基准填充、不删列。
- [x] 47 校专任教师 / 在校生已回填台账（2026-12-05 扩采；部分为官网概数，口径、年份与来源见 `school_features.csv` 备注）。
- [ ] 预算 25 校待部门预算 / 决算公告补齐（当前 22 校有真值，取"本年收入合计"折亿元）；补采后需在 VM 重跑链路回灌。
- [ ] 分省 `plan_count` 计划数续采：浙江 PDF 2023–2025、河南 / 四川 / 湖南 / 湖北 / 江苏 / 河北 / 安徽六省及山东 2026 仍缺；补采后回灌面板并在 VM 重跑刷新。
- [x] 最终入库产物已在 2026-12-06 VM 重跑 `clean_preprocess → ingest → export` 刷新回传（`panel_raw.csv` 1549 条口径不变，本次与 VM 重建结果一致）。

### 7.2 方案甲首批：深大 2025 锚点与 VM 刷新（2026-12-10）

- [x] 深大（`S050`）2025 年十省普通类录取锚点 10 条（官方招生网分省页 + 全国录取 PDF；排除中外合作 / 历史 / 地方专项），外部验证集 59→**69**、面板 1549→**1559**，年份分布 2025=432；训练主表仍为 1490 条、训练侧年份分布不变。
- [x] VM 完整 Kafka 链路重跑并回传：去重 0、目标缺失剔除 0、`plan_count` 真值 370 / 兜底 1189（含外部 69 条）、清洗入库 **1559**；`panel_raw.csv` 与 VM 重建结果 MD5 一致，`admission-raw.jsonl`、`panel_clean.csv`、`panel_from_mongo.csv/.parquet` 已回传仓库。
- [ ] 中大（`S001`）/ 广大（`S049`）2025 年、三校 2026 年续采：中大招生网历年分数为 JS 动态渲染、第三方"专业组投档"值与官方媒体投档线存在口径冲突；广大省外仅见分专业计划表图片、第三方广东值（555）与官方"普通类 570+"矛盾（疑似混入中外合作 / 特殊组）。按"官方优先、代理须标注、取不到留空、不估算"处理，本轮未并入。深大 2026 已确认粤 / 鲁 / 浙 / 苏 / 皖 / 豫六省，其余四省与官方全国汇总表待补。
- [ ] B 基于 69 条外部集重跑 `panel_analysis.py` / `validate_predictions.py` / `plot_pca.py`，更新 `results/` 外部特征、coverage、manifest、PCA / rank 等产物（训练特征行数不变）。
- [ ] C 的方案甲 / 丙讨论（PR #8）保持不合并；待外部集年份覆盖与时间外推诊断落地后，由团队决定保留或关闭该讨论稿。

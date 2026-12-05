# A 模块交接说明（采集 / 预处理 / 存储 → B、C）

> 负责人：A。本文档说明 A 模块已交付的代码、数据集、服务接口与已知注意事项，方便 B（Spark 分析 / PCA / 验证）和 C（建模 / 平台 / 统稿）直接接手。
> 数据字典见 [`data-dictionary.md`](./data-dictionary.md)；部署与复现步骤见 [`../deploy/README.md`](../deploy/README.md)。
>
> **开工状态（2026-12-03）**：A 模块链路已跑通；数据集在仿真面板基础上接入了 2024 面板内全部 10 省的省级基线，以及深大 2021–2024 共 4 年、10 省的 40 条、广大 2024 年 9 省的 9 条真实录取记录（见 [`data-sources.md`](./data-sources.md)）。B、C 开工前请先 `git pull origin main` 拉最新 `data/processed` 底表；从 `main` 建自己的 `feature-成员-模块` 分支开发，完成后提 PR 由 A 统一合并，不要直接往 `main` 推送。

## 1. 当前状态

A 模块链路已在 VM 内跑通并验证：

```
生成仿真面板 → CSV 转 JSONL → Kafka 分发 → Python 消费清洗 → MongoDB 入库 → CRUD 演示 → 导出 CSV / Parquet
```

本次实跑统计（种子固定 `RANDOM_SEED=42`，可复现）：

| 环节 | 数值 | 说明 |
| --- | --- | --- |
| 原始记录 | 3030 | 含注入的缺失值、重复行、异常值，供清洗演示 |
| 去重剔除 | 30 | 唯一键 `school_id + province + year`，保留首条 |
| 目标缺失剔除 | 74 | `min_rank` 缺失或异常（≤0 或 >1,000,000）的行不纳入建模 |
| `plan_count` 填补 | 43 | 缺失按同校均值（兜底全局均值）填补，并打 `plan_count_imputed` 标记；真实锚点行不参与缺失注入 |
| **清洗后入库** | **2926** | MongoDB 集合与导出数据集均为 2926 行 |

面板范围：50 所院校 × 10 个省份 × 2019–2024 共 6 年。上表为接入真实锚点后 VM 重跑口径（2026-12-03）。

真实锚点：2024 年面板内 10 省的省级基线（批次线、考生规模）为公开真实值；`S001` 中山大学 2024 年 10 省、`S050` 深圳大学在 2021–2024 共 4 年 10 省、`S049` 广州大学在 2024 年 9 省（浙江缺省）的录取记录为真实值（往年年份只覆盖分数 / 位次，省级环境字段仍仿真），三校均按外部验证校留出，**不参与训练**。每省只取物理类 / 理工 / 综合改革一条主线口径，历史 / 文史 / 中外合作不纳入。来源与口径见 [`data-sources.md`](./data-sources.md)。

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
| `data/raw/panel_raw.csv` | 原始面板（含脏数据，3030 行） | 留存备查 |
| `data/raw/admission-raw.jsonl` | 逐条 JSON，Kafka 投递用（3030 条） | 留存备查 |
| `data/processed/panel_clean.csv` | 清洗后面板表（2926 行） | B、C 离线读取首选 |
| `data/processed/panel_from_mongo.csv` | 从 MongoDB 导出的面板表（2926 行） | B、C 核对库内数据 |
| `data/processed/panel_from_mongo.parquet` | 同上 Parquet 版本 | Spark / 平台读取 |

### 2.3 服务（VM 单机）

| 服务 | 连接 | 主题 / 库 / 集合 |
| --- | --- | --- |
| Kafka 3.7.1（KRaft） | `localhost:9092` | 主题 `admission-raw` |
| MongoDB 7.0.14 | `mongodb://127.0.0.1:27017` | 库 `admission`，集合 `panel_records` |

## 3. 字段与接口约定

### 3.1 字段清单

| 字段 | 含义 | 角色 | 备注 |
| --- | --- | --- | --- |
| `school_id` | 学校编号（S001–S050） | 标识 / 分组键 | 不直接入模 |
| `school_name` | 学校名称占位 | 标识 | 不直接入模 |
| `province` | 省份 | 类别特征 | 待 B 编码 |
| `year` | 录取年份（2019–2024） | 面板时间维 | 可作趋势特征 |
| `min_rank` | **录取最低位次（预测目标 y）** | 目标变量 | 越小越靠前；入库为浮点，入模前转整型 |
| `min_score` | 录取最低分 | 展示换算 | 约定不入模 |
| `plan_count` | 招生计划数 | 数值特征 | 缺失已填补，填补行见 `plan_count_imputed` |
| `province_candidates` | 省份当年考生数 | 数值特征 | 仿真量级；2024 十省为真实基线（部分近似量级） |
| `batch_line` | 批次控制线 | 数值特征 | 仿真量级；2024 十省为真实本科 / 一段线 |
| `school_budget` | 学校年度预算（亿元） | 数值特征 | 仿真量级 |
| `teacher_count` | 专任教师数（人） | 数值特征 | |
| `student_count` | 在校生规模（人） | 数值特征 | |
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
2. 离线读 `data/processed/panel_clean.csv`（2926 行）；Spark 场景可直接用 `panel_from_mongo.parquet`。
3. 先做描述统计与分组对比（按 `category`、`province`、`year`），目标变量为 `min_rank`。
4. 类别编码 `province`、`category`；数值特征标准化；相关性筛选；PCA 降维并输出方差解释；最后形成入模特征清单交 C。
5. 字段口径、缺失与填补标记见 `data-dictionary.md`；依赖版本以 `requirements.txt` 为准，`pyspark` 落地时按需安装并核对版本。
6. 外部验证校：`S001` 中山大学、`S050` 深圳大学、`S049` 广州大学（真实锚点记录）先留出不参与训练；其余可按 `school_id` 再留出若干所作为泛化验证集，留出比例与 C 商定。

**对接提醒：**

- 目标变量：`min_rank`；建议先做描述统计与分组对比（按 `category`、`province`、`year`）。
- 面板为「学校 × 省份 × 年份」，做时间趋势或跨校对比时注意同一 `school_id` 的跨年份关联。
- 外部验证校划分：当前院校为占位编号，可按 `school_id` 留出若干所学校（不参与训练）作为泛化验证集，具体留出比例由 B、C 商定。
- VM 内已有 Spark `spark-3.5.3-bin-hadoop3`；`requirements.txt` 暂锁 `pyspark==3.5.2`，版本兼容性由 B 落地时核对。

### 4.2 给 C（建模 / 平台 / 统稿）

- 建模特征以 B 输出的筛选清单为准；平台数据源可用 `panel_from_mongo.parquet` 或 B 产出的特征表。
- 评估指标按方案：MAE、RMSE、R²、特征重要性；模型先交 B 独立验证再定稿。
- 交互页面按学校 / 省份 / 年份检索时，用 `school_id` + `province` + `year` 定位记录。

## 5. 已知问题与局限（报告需如实说明）

1. **仿真为主、少量真实锚点**：面板主体为课程演示用仿真数据，院校为编号占位；仅 2024 十省省级基线、中大 2024 十条、深大 2021–2024 四十条与广大 2024 年九条录取记录来自公开渠道（见 `data-sources.md`）。考生数、批次线、预算、师资 / 规模除锚点外按公开统计量级设基准，指标间保留合理相关关系后叠加随机扰动。报告与展示中需写明真实 / 仿真边界及这一假设与局限。
2. **Kafka 投递方式**：VM 环境下纯 Python 生产者批量投递不稳定（发送超时），实际投递由 Kafka 自带命令行生产者（Java 客户端）完成；Python 侧保留数据生成、JSONL 序列化、消费与清洗逻辑。`kafka_producer.py` 作为 Python 生产者参考实现留存。
3. **数值类型**：`min_rank` / `min_score` 入库为浮点，下游入模前转整型；`plan_count` 已为整型，`plan_count_imputed` 为布尔值。
4. **环境约束**：VM 内存可用约 4.1 GB、磁盘剩余约 6.3 GB；Kafka 堆内存 512 MB，MongoDB 缓存 0.5 GB，避免再叠加重型服务。
5. **B / C 依赖尚未安装**：A 模块依赖（pandas、numpy、pyarrow、pymongo、python-dotenv、kafka-python-ng）已在 VM 虚拟环境装好；`pyspark`、`scikit-learn`、`xgboost`、`matplotlib`、`seaborn`、`streamlit`、`PyYAML` 待对应成员落地时安装，版本以 `requirements.txt` 为准。
6. **遗留文件**：仓库根目录 `docker-compose.yml` 为早期 Docker 方案遗留，当前实际部署以 VM 二进制方式为准（见 `deploy/README.md`）；`dev` 分支已对齐 `main`。

## 6. 在 VM 复现整条 A 链路

前置：Kafka、MongoDB 已启动；`.venv` 已激活。

```bash
cd ~/admission-prediction

# 1. 生成原始面板
python -m src.collection.generate_panel_data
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

### 7.1 真实面板回灌（feature-real-panel 分支，2026-12-05）

- [x] 新增 `build_real_panel.py`：以 `data/real/admission_real_extended.csv`（1490 条）为主体，并入三锚点校 59 条，输出真实面板 `data/raw/panel_raw.csv`，共 **1549 条 / 47 校**；年份口径 2022–2026，2021 仅保留深大锚点 10 条。
- [x] 校别特征从 `school_features.csv` 回填（预算 / 师资 / 在校生）；台账取不到的留空，不做仿真填充，交 B 阶段定填补或删列。`plan_count` 台账未采集、整列留空，清洗环节同校均值（兜底常数 60）填补并打 `plan_count_imputed` 标记。
- [x] 省级 `province_candidates` / `batch_line` 仅回填 2024 十省真实基线，其余年份留空；追溯列 `track / source_type / confidence / source_url` 原样保留。
- [ ] **待 VM 离线跑通**：`clean_preprocess --source file` → `ingest` → `export`，回填真实口径下的去重 / 剔除 / 填补条数与 `panel_clean.csv`、`panel_from_mongo.*` 底表；Mac 侧仅完成脚本与产出结构校验，未装 pandas / Kafka / Mongo。
- [ ] 特征策略（基准填充+标记 / 留空 / 删列）待拍板；台账剩余校别师资 / 在校生与分省计划数待补采。

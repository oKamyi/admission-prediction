# 基于多校面板数据的高校录取位次预测与影响因素分析

> SDM371 Big Data Final Group Project · 三人小组协作
> 链路：**数据采集（Kafka）→ 预处理 → 存储（MongoDB）→ Spark 分析 / PCA 降维 → 机器学习预测 → 静态 HTML 交互式数据看板**

## 1. 项目目标

构建「学校 × 省份 × 年份」面板数据集（47 所院校 × 10 个省份，年份 2021、2022–2026，共 1,604 条；其中主表 44 校 1,490 条、三所锚点校 114 条仅作外部诊断），研究学校办学特征、招生计划与省级环境因素对录取结果的影响，并建立录取最低位次预测模型，最终通过交互式平台呈现结果。现行建模口径为训练 34 校 1,153 条、评测留出 10 校 337 条（8 所完整校 318 条 + 2 所 2025 新校 19 条）。

- **预测目标**：录取最低位次（绝对分数仅作展示换算）
- **方法**：Spark 描述统计与相关性分析、PCA 降维；冷启动为对数空间分级收缩（Shrink k=3），第 2 年起为持久化锚点 + `ΔRidge(α=10)` + `ΔHGB` 固定权重 0.35 / 0.40 / 0.25 集成
- **验证**：8 所完整留出校（318 行）在评测期盲测；2022 年提交 71 行由评测方计分（MAE 13,943.45）；2026-12-19 结案后完整标签与评分已归档到 `data/evaluation/final/`，可本地复算

## 数据看板（可视化面板）

在线直通：**[https://bigdata-sdm.traesite.cn](https://bigdata-sdm.traesite.cn)**

[![高校录取位次预测数据面板预览](./dashboard/preview.png)](https://bigdata-sdm.traesite.cn)

> 页面分「项目总览 / 学校画像 / 训练侧数据 / 数据质量 / 模型预测 / 分析与消融」六个页签，全部数字取自结案归档口径。看板为纯静态站（自带 `assets/plotly.min.js`），无后端依赖：下载仓库后直接双击 `dashboard/index.html`，或在仓库根目录执行 `python -m http.server` 后访问 `http://localhost:8000/dashboard/`。

## 2. 目录结构

```
admission-prediction/
├── data/
│   ├── raw/                 # 原始采集数据（A）
│   ├── processed/           # 清洗后面板表 CSV / Parquet，供 B、C 读取（A）
│   ├── real/                # 真实录取台账、招生计划映射与校别特征（A）
│   └── evaluation/          # 结案后冻结划分、完整标签与评分归档（A/B）
├── src/
│   ├── collection/          # Kafka 采集、清洗与预处理脚本（A）
│   ├── storage/             # 数据库连接、入库脚本与增删改查演示（A）
│   ├── analysis/            # Spark 统计、相关性、PCA 代码与图表（B）
│   └── modeling/            # 模型训练、评估、特征重要性与冷启动 / 滚动预测脚本（C）
├── dashboard/               # 静态 HTML 交互式数据看板（C）
├── docs/
│   ├── project-plan.md       # 课程要求与小组方案、分工、仓库约定（合并存档）
│   ├── data-dictionary.md   # 字段含义、来源、口径与缺失填补说明（A）
│   └── report/              # 报告各章节素材与 PPT 草稿（三人，C 统稿）
├── deploy/                  # VM 内 Kafka / MongoDB 二进制部署脚本与说明（A）
├── docker-compose.yml       # 早期 Docker 方案遗留，当前部署以 deploy/ 为准
├── requirements.txt         # Python 依赖与版本清单（A 归口维护，C 提交新增）
└── README.md                # 仓库说明与运行步骤
```

## 3. 环境与快速开始

### 3.1 安装环境（Python 3.12）

```bash
# 1. 确认 Python 版本：建议 3.12（Ubuntu 24.04 自带），3.10–3.12 均可
python --version

# 2. 在仓库根目录创建虚拟环境
python -m venv .venv

# 3. 激活（Windows PowerShell 用 .venv\Scripts\Activate.ps1）
source .venv/bin/activate

# 4. 安装依赖，版本统一以 requirements.txt 为准
python -m pip install --upgrade pip
pip install -r requirements.txt
```

> 模型复现与看板只需 `pandas` / `numpy` / `scikit-learn` / `matplotlib`；`pyspark`（Spark 分析，需 JDK 17）、`kafka-python-ng` / `pymongo`（采集入库）按需安装。

### 3.2 快速复现（不需要虚拟机链路）

仓库已提交 #33 结案归档，克隆后按 3.1 装好依赖即可直接运行，不需要 Kafka / MongoDB / Spark：

```bash
python src/modeling/cold_start.py                 # 冷启动：34 校 1,153 行留一校（LOYO）评测
python src/modeling/rolling.py                    # 滚动：2023–2026 扩张窗口回测
python -m unittest src.modeling.test_rolling      # 滚动 / 预测入口回归测试
```

预期输出（与报告 v1.1 口径一致）：

| 脚本 | 关键结果 |
| --- | --- |
| `cold_start.py` | shrink_k3 合并 MAE 15,079，中位数基线 15,831，增益 +4.75%；逐校 24 胜 / 10 负，二项检验 p=0.0122 |
| `rolling.py` | 集成（固定权重 0.35 / 0.40 / 0.25）合并 MAE 8,817；扩张窗口选权重 8,919 |
| 2022 评分 | 8 校 71 行 MAE 13,943.45，见 `data/evaluation/final/score_2022.json` 与 `submission_2022.csv` |

看板为纯静态页：直接双击 `dashboard/index.html`，或在仓库根目录执行 `python -m http.server 8000` 后访问 <http://localhost:8000/dashboard/>；在线版 <https://bigdata-sdm.traesite.cn>。

**新旧数据版本的区别**

| 版本 | 路径 | 说明与用途 |
| --- | --- | --- |
| 现行：结案归档（#33） | `data/evaluation/final/train.csv`（1,153 行 / 34 校）、`val.csv`（337 行 / 10 校）、`panel_clean_pr26_candidate.csv`（1,604 行，预算 47/47 校全覆盖） | **训练、回测与复现统一使用**；含完整留出标签，仅用于结案后复现与结果分析，不得据此重新选型 |
| 旧口径（2026-12-15 前） | `data/processed/panel_clean.csv`、`data/evaluation/final/panel_clean_frozen.csv` | 预算仅 703 行 / 23 校，**仅作历史复现**，不得用于训练或回测 |
| 旧内部面板分析产物 | `data/evaluation/final/analysis/`（`features_train.csv` 等） | 基于旧 44 校 1,490 行内部面板（预算 589/1,490），不代表 PR26 候选面板，不可直接作为冻结训练集 |

> `cold_start.py` / `rolling.py` 的默认路径已指向现行归档，无需传参即可复现上表数字；如需改用评测期私有训练包，用 `--train` / `--panel` 覆盖。

### 3.3 环境部署位置（重要）

- 重型服务（Hadoop、Spark）部署在 **Windows 台式机**；Kafka、MongoDB 与 Python 消费清洗脚本运行在 **Ubuntu 24.04.5 虚拟机（VirtualBox，NAT）**，均为家目录 `~/bigdata` 二进制部署，不占用 `/opt`。
- 仓库代码可在 Mac / Windows 上编辑；**采集—清洗—入库—导出链路需在虚拟机内运行**，不在 Mac 上部署 Kafka / MongoDB / Spark。
- 虚拟机内使用项目虚拟环境 `~/admission-prediction/.venv`，所有 Python 脚本先激活该环境再运行。

### 3.4 启动服务（VM 仓库根目录）

```bash
bash deploy/start-kafka.sh     # Kafka 3.7.1（KRaft，堆 512M）
bash deploy/start-mongo.sh     # MongoDB 7.0.14（缓存 0.5G）
bash deploy/stop-all.sh        # 停止全部
```

### 3.5 A 模块链路复现（VM 内，`.venv` 已激活）

```bash
cd ~/admission-prediction
source .venv/bin/activate

python -m src.collection.build_real_panel    # 1. 真实台账回灌面板 -> data/raw/panel_raw.csv（旧仿真入口 generate_panel_data.py 保留备查）
python -m src.collection.csv_to_jsonl          # 2. CSV -> JSONL -> data/raw/admission-raw.jsonl

# 3. Kafka 命令行生产者投递（Java 客户端，批量稳定；纯 Python 生产者在 VM 下不稳定）
~/bigdata/kafka/bin/kafka-console-producer.sh \
  --bootstrap-server localhost:9092 --topic admission-raw \
  < data/raw/admission-raw.jsonl

python -m src.collection.clean_preprocess      # 4. 消费清洗 -> data/processed/panel_clean.csv
python -m src.storage.ingest                   # 5. upsert 入库 MongoDB
python -m src.storage.crud_demo                # 6. 增删改查演示（演示记录自动清除）
python -m src.storage.export                    # 7. 导出 CSV / Parquet
```

> 调试时清洗端可绕开 Kafka 直读 CSV：`python -m src.collection.clean_preprocess --source file`。
> 完整部署说明见 [`deploy/README.md`](./deploy/README.md)；链路统计与下游对接见 [`docs/handoff-a-to-bc.md`](./docs/handoff-a-to-bc.md)。 B 的特征表、建模接口和复核输入见 [`docs/handoff-b-to-c.md`](./docs/handoff-b-to-c.md)。
> 现行建模复现不依赖 VM 链路：`python src/modeling/cold_start.py`、`python src/modeling/rolling.py` 默认读 `data/evaluation/final/`（#33 结案归档），详见 [`docs/model/cold-start-and-rolling.md`](./docs/model/cold-start-and-rolling.md)。

### 3.6 服务连接约定（VM 单机）

| 服务 | 地址 | 主题 / 库 / 集合 |
| --- | --- | --- |
| Kafka 3.7.1（KRaft） | `localhost:9092` | 主题 `admission-raw` |
| MongoDB 7.0.14 | `127.0.0.1:27017` | 库 `admission`，集合 `panel_records` |

## 4. 分工

| 成员（GitHub） | 角色 / 主线 | 主要职责 |
| --- | --- | --- |
| `oKamyi`（A） | 数据工程师 | Kafka 采集与分发、清洗预处理、MongoDB 入库与增删改查、数据字典、仓库归口维护 |
| `bluestar0311`（B） | 分析工程师 | Spark 统计与相关性、PCA 降维、入模特征清单、模型独立验证 |
| `xinlanzi`（C） | 建模与平台工程师 | 模型训练调参与评估、特征重要性、静态数据看板（`dashboard/`）、全流程联调、报告 / PPT 统稿 |

## 5. 分支与提交约定

- `main`：可运行版本；`dev`：日常集成分支；每人在 `feature-成员-模块` 分支开发，提 PR 后由 A 统一合并。
- 提交信息写清「模块 + 做了什么」，例如 `collection: 补齐缺失值与异常值处理`。
- 清洗后面板表（1,604 条，含 1,153 行冻结训练集与 337 行评测留出）随仓库提交；仅原始抓取中间文件或含密钥的本地配置通过 `.gitignore` 排除。
- 依赖版本统一以 `requirements.txt` 为准，不私自引入不一致版本；环境问题先在群内同步，解决方案回写仓库文档。

## 6. 交付物

1. 小组项目报告（数据集、工具、算法、执行结果与局限说明）
2. 小组展示（最多 20 分钟，每个人讲自己的部分）
3. 可视化数据看板（在线：<https://bigdata-sdm.traesite.cn>；源码与预览图见 [`dashboard/`](./dashboard/)）
4. 源代码及相关原始素材

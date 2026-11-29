# 基于多校面板数据的高校录取位次预测与影响因素分析

> SDM371 Big Data Final Group Project · 三人小组协作
> 链路：**数据采集（Kafka）→ 预处理 → 存储（MongoDB）→ Spark 分析 / PCA 降维 → 机器学习预测 → Streamlit 交互式可视化**

## 1. 项目目标

构建「学校 × 省份 × 年份」面板数据集（约 50 所院校 × 10 个省份 × 近 6 年，≈3000 条），研究学校办学特征、招生计划与省级环境因素对录取结果的影响，并建立录取最低位次预测模型，最终通过交互式平台呈现结果。

- **预测目标**：录取最低位次（绝对分数仅作展示换算）
- **方法**：Spark 描述统计与相关性分析、PCA 降维、线性回归基线 + 随机森林 / XGBoost 主模型
- **验证**：深大及其他几所学校留出作为外部验证校，不参与训练；模型经独立复核后定稿

## 2. 目录结构

```
admission-prediction/
├── data/
│   ├── raw/                 # 原始采集数据（A）
│   └── processed/           # 清洗后面板表 CSV / Parquet，供 B、C 读取（A）
├── src/
│   ├── collection/          # Kafka 采集、清洗与预处理脚本（A）
│   ├── storage/             # 数据库连接、入库脚本与增删改查演示（A）
│   ├── analysis/            # Spark 统计、相关性、PCA 代码与图表（B）
│   └── modeling/            # 模型训练、评估、特征重要性、Streamlit 平台（C）
├── docs/
│   ├── project-plan.md       # 课程要求与小组方案、分工、仓库约定（合并存档）
│   ├── data-dictionary.md   # 字段含义、来源、口径与缺失填补说明（A）
│   └── report/              # 报告各章节素材与 PPT 草稿（三人，C 统稿）
├── docker-compose.yml       # Kafka、MongoDB 单机服务编排（A）
├── requirements.txt         # Python 依赖与版本清单（A 归口维护，C 提交新增）
└── README.md                # 仓库说明与运行步骤
```

## 3. 环境与快速开始

### 3.1 前置要求

- Python 3.10 / 3.11
- Docker Desktop（用于拉起 Kafka、MongoDB）
- JDK 11+（Spark 运行需要；本机已装 Docker 即可先跑存储与采集环节）

### 3.2 步骤

```bash
# 1. 进入仓库目录
cd "final project"

# 2. 创建并激活虚拟环境
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# 3. 安装依赖
pip install -r requirements.txt

# 4. 拉起 Kafka 与 MongoDB
docker compose up -d

# 5. 确认服务状态
docker compose ps
# Kafka 宿主端口 9094；MongoDB 端口 27017
```

### 3.3 服务连接约定

| 服务 | 容器内地址 | 宿主机地址 |
| --- | --- | --- |
| Kafka | `kafka:9092` | `localhost:9094` |
| MongoDB | `mongodb:27017` | `localhost:27017`，初始库 `admission` |

## 4. 分工

| 成员 | 角色 / 主线 | 主要职责 |
| --- | --- | --- |
| jiner | 数据工程师 | Kafka 采集与分发、清洗预处理、MongoDB 入库与增删改查、数据字典、仓库归口维护 |
| qingyang | 分析工程师 | Spark 统计与相关性、PCA 降维、入模特征清单、模型独立验证 |
| xinlan | 建模与平台工程师 | 模型训练调参与评估、特征重要性、Streamlit 交互平台、全流程联调、报告 / PPT 统稿 |

## 5. 分支与提交约定

- `main`：可运行版本；`dev`：日常集成分支；每人在 `feature-成员-模块` 分支开发，提 PR 后由 A 统一合并。
- 提交信息写清「模块 + 做了什么」，例如 `collection: 补齐缺失值与异常值处理`。
- 约 3000 条清洗后数据集随仓库提交；仅原始抓取中间文件过大时再通过 `.gitignore` 排除。
- 依赖版本统一以 `requirements.txt` 为准，不私自引入不一致版本；环境问题先在群内同步，解决方案回写仓库文档。

## 6. 交付物

1. 小组项目报告（数据集、工具、算法、执行结果与局限说明）
2. 20 分钟（±5min）小组展示
3. 源代码及相关原始素材

# 虚拟机部署说明（Ubuntu 24.04.5，VirtualBox）

Kafka 与 MongoDB 均以二进制方式部署在家目录 `~/bigdata` 下，不占用 `/opt`，无需 sudo。

## 目录结构（VM 内）

```
~/bigdata/
├── kafka -> kafka_2.13-3.7.1/        # Kafka 3.7.1，KRaft 单节点
│   ├── data/                         # 日志与存储目录
│   └── config/kraft/server.properties
├── kafka_2.13-3.7.1.tgz              # 安装包（不入库）
├── mongodb -> mongodb-linux-x86_64-ubuntu2204-7.0.14/
│   ├── bin/mongod
│   ├── data/                         # 数据目录
│   └── log/mongod.log
└── mongodb-linux-x86_64-ubuntu2204-7.0.14.tgz
```

## 连接约定

| 服务 | 地址 | 主题 / 库 |
| --- | --- | --- |
| Kafka | `localhost:9092` | 主题 `admission-raw` |
| MongoDB | `127.0.0.1:27017` | 库 `admission`，集合 `panel_records` |

## 启停脚本（在 VM 仓库根目录执行）

```bash
bash deploy/start-kafka.sh     # 启动 Kafka（堆内存 512M）
bash deploy/start-mongo.sh     # 启动 MongoDB（缓存 0.5G）
bash deploy/stop-all.sh        # 停止全部
```

> 若安装目录不在 `/home/hadoop/bigdata`，用环境变量覆盖：
> `BIGDATA_DIR=/your/path bash deploy/start-kafka.sh`

## A 模块运行步骤（VM 仓库根目录，`.venv` 激活后）

```bash
# 1. 真实台账回灌面板 -> data/raw/panel_raw.csv（旧仿真入口 generate_panel_data.py 保留备查）
python -m src.collection.build_real_panel

# 2. CSV 转一行一条 JSON 的 JSONL -> data/raw/admission-raw.jsonl
python -m src.collection.csv_to_jsonl

# 3. 用 Kafka 命令行生产者把 JSONL 喂进 admission-raw（Java 客户端，批量稳定）
~/bigdata/kafka/bin/kafka-console-producer.sh \
  --bootstrap-server localhost:9092 --topic admission-raw \
  < data/raw/admission-raw.jsonl

# 4. Python 消费者从 Kafka 消费并清洗 -> data/processed/panel_clean.csv
python -m src.collection.clean_preprocess

# 5. 清洗结果 upsert 入库 MongoDB
python -m src.storage.ingest

# 6. 增删改查演示（演示记录自动清除）
python -m src.storage.crud_demo

# 7. 从 MongoDB 导出 CSV / Parquet
python -m src.storage.export
```

> 说明：VM 环境下纯 Python 生产者批量投递不稳定（发送超时），故投递环节改用 Kafka 自带命令行生产者；
> Python 侧保留数据生成、JSONL 序列化、消费与清洗逻辑。`src/collection/kafka_producer.py` 为 Python 生产者参考实现。
> 调试时清洗端也可直接读 CSV：`python -m src.collection.clean_preprocess --source file`。

## 备注

- Kafka 3.7.1 运行在 Java 11 上；Kafka 4.x 要求 Java 17，不可混用。
- MongoDB 7.0.14 的 ubuntu2204 二进制可在 24.04 上运行；压缩包内不含 mongosh，命令行连接用 Python pymongo。
- 安装包 `*.tgz` 已在 `.gitignore` 中排除，不随仓库提交。
- `docker-compose.yml` 为早期 Docker 方案遗留，当前实际部署以本文件的 VM 二进制方式为准。

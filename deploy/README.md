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

## 备注

- Kafka 3.7.1 运行在 Java 11 上；Kafka 4.x 要求 Java 17，不可混用。
- MongoDB 7.0.14 的 ubuntu2204 二进制可在 24.04 上运行；压缩包内不含 mongosh，命令行连接用 Python pymongo。
- 安装包 `*.tgz` 已在 `.gitignore` 中排除，不随仓库提交。

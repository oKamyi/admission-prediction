#!/usr/bin/env bash
# 停止 Kafka 与 MongoDB
# 在 Ubuntu 虚拟机内执行：bash deploy/stop-all.sh
set -e

BIGDATA_DIR="${BIGDATA_DIR:-/home/hadoop/bigdata}"

echo "[stop-all] 停止 MongoDB ..."
"$BIGDATA_DIR/mongodb/bin/mongod" --dbpath "$BIGDATA_DIR/mongodb/data" --shutdown || true

echo "[stop-all] 停止 Kafka ..."
cd "$BIGDATA_DIR/kafka"
bin/kafka-server-stop.sh || true

echo "[stop-all] 全部已停止"

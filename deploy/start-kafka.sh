#!/usr/bin/env bash
# 启动 Kafka（KRaft 单节点，后台运行，堆内存 512M）
# 在 Ubuntu 虚拟机内执行：bash deploy/start-kafka.sh
set -e

BIGDATA_DIR="${BIGDATA_DIR:-/home/hadoop/bigdata}"
export KAFKA_HEAP_OPTS="-Xmx512M -Xms256M"

cd "$BIGDATA_DIR/kafka"
bin/kafka-server-start.sh -daemon config/kraft/server.properties
echo "[start-kafka] Kafka 已启动，bootstrap: localhost:9092"

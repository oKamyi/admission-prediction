#!/usr/bin/env bash
# 启动 MongoDB（后台 fork，WiredTiger 缓存 0.5G）
# 在 Ubuntu 虚拟机内执行：bash deploy/start-mongo.sh
set -e

BIGDATA_DIR="${BIGDATA_DIR:-/home/hadoop/bigdata}"
MONGOD="$BIGDATA_DIR/mongodb/bin/mongod"
DATA_DIR="$BIGDATA_DIR/mongodb/data"
LOG_DIR="$BIGDATA_DIR/mongodb/log"

mkdir -p "$DATA_DIR" "$LOG_DIR"

"$MONGOD" \
  --dbpath "$DATA_DIR" \
  --logpath "$LOG_DIR/mongod.log" \
  --port 27017 \
  --wiredTigerCacheSizeGB 0.5 \
  --fork

echo "[start-mongo] MongoDB 已启动，地址: 127.0.0.1:27017"

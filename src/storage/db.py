"""MongoDB 连接封装：复用同一个客户端实例。"""
from __future__ import annotations

from pymongo import MongoClient

from src.common import config

_client: MongoClient | None = None


def get_client() -> MongoClient:
    global _client
    if _client is None:
        _client = MongoClient(config.MONGO_URI)
    return _client


def get_db():
    return get_client()[config.MONGO_DB]


def get_collection():
    return get_db()[config.MONGO_COLLECTION]

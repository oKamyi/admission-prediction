"""存储环节：MongoDB 增删改查演示。

演示记录带 _demo 标记，结束后自动删除，不污染真实面板数据。

用法：
    python -m src.storage.crud_demo
"""
from __future__ import annotations

from src.storage.db import get_collection


def main() -> None:
    coll = get_collection()

    # 1) 查：按省份取前 3 条
    print("== 查：广东省前 3 条 ==")
    for doc in coll.find({"province": "广东"}).limit(3):
        print({k: doc.get(k) for k in ("school_id", "school_name", "year", "min_rank")})

    # 2) 增：插入一条演示记录
    demo = {
        "school_id": "S000",
        "school_name": "演示院校",
        "province": "广东",
        "year": 2024,
        "min_rank": 12345,
        "_demo": True,
    }
    inserted = coll.insert_one(demo)
    print("\n== 增：已插入演示记录 ==", inserted.inserted_id)

    # 3) 改：更新演示记录位次
    coll.update_one({"_id": inserted.inserted_id}, {"$set": {"min_rank": 54321}})
    updated = coll.find_one({"_id": inserted.inserted_id})
    print("== 改：更新后 min_rank ==", updated["min_rank"])

    # 4) 删：删除演示记录
    coll.delete_one({"_id": inserted.inserted_id})
    remaining = coll.count_documents({"_demo": True})
    print("== 删：剩余演示记录数 ==", remaining)


if __name__ == "__main__":
    main()

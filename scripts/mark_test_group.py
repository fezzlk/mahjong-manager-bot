#!/usr/bin/env python3
"""テスト用グループの印を付け外しする(docs/production-testing.md)。

印を付けたグループの対戦は、参加者全員の個人成績から外れる。既定は試し実行で、
--apply を付けたときだけ書き込む。

使い方:
    python scripts/mark_test_group.py list
    python scripts/mark_test_group.py add <LINEグループID> [--apply]
    python scripts/mark_test_group.py remove <LINEグループID> [--apply]
"""
import argparse
import os
import sys
from datetime import datetime

from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv()

# src/mongo_client.py を使うと、DB に関係のないアプリの秘密情報まで必須になる
_db = MongoClient(os.environ["DATABASE_URL"])[os.environ["DATABASE_NAME"]]
groups_collection = _db.groups
hanchans_collection = _db.hanchans
test_groups_collection = _db.test_groups


def _describe(line_group_id: str) -> str:
    group = groups_collection.find_one({"line_group_id": line_group_id})
    name = (group.get("group_name") or "(名前なし)") if group else "(グループの記録なし)"
    count = hanchans_collection.count_documents(
        {"line_group_id": line_group_id, "is_deleted": {"$ne": True}},
    )
    return f"{name} {line_group_id} 半荘{count}件"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["list", "add", "remove"])
    parser.add_argument("line_group_id", nargs="?")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)

    if args.command == "list":
        for record in test_groups_collection.find():
            print(_describe(record["line_group_id"]))
        return 0

    if not args.line_group_id:
        parser.error("LINEグループIDを指定してください")
    query = {"line_group_id": args.line_group_id}
    # 打ち間違いのまま「付けた」と思い込まないよう、知らないグループには付けない
    if args.command == "add" and not groups_collection.find_one(query):
        print(f"グループが見つかりません: {args.line_group_id}")
        return 1

    print(f"{args.command}: {_describe(args.line_group_id)}")
    if not args.apply:
        print("試し実行です。書き込むには --apply を付けてください。")
        return 0
    if args.command == "add":
        test_groups_collection.update_one(
            query, {"$setOnInsert": {"created_at": datetime.now()}}, upsert=True,
        )
    else:
        test_groups_collection.delete_many(query)
    print("テスト用グループ:", test_groups_collection.count_documents({}), "件")
    return 0


if __name__ == "__main__":
    sys.exit(main())

from typing import List

# 全員を並べると、大きなグループで LINE の文字数の上限(5,000)を超える
MAX_NAMES = 20


def join_names(names: List[str]) -> str:
    """名前を「、」でつなぐ。多いときは先頭だけ並べ、残りは人数で示す。"""
    rest = len(names) - MAX_NAMES
    return "、".join(names[:MAX_NAMES]) + (f" ほか{rest}人" if rest > 0 else "")

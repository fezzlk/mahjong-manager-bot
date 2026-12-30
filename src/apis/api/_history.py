"""集計対象を保ち、推移グラフの転送・描画点数だけを抑える。"""

MAX_HISTORY_POINTS = 500


def history_indices(total):
    """先頭・末尾を含み、全期間に均等に配置した最大500点の位置。"""
    if total <= MAX_HISTORY_POINTS:
        return set(range(total))
    return {i * (total - 1) // (MAX_HISTORY_POINTS - 1) for i in range(MAX_HISTORY_POINTS)}

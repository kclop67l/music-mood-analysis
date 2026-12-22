"""向量相似度度量。"""


def similarity(dimensions, left, right):
    """0~1；1 = 完全一致，没有公共维度时返回 None。"""
    shared = [name for name in dimensions if name in left and name in right]
    if not shared:
        return None
    total = sum(abs(left[name] - right[name]) for name in shared)
    return round(1.0 - total / len(shared), 4)


def differences(dimensions, left, right, limit=None):
    """逐维绝对差，从大到小；用来解释"哪里不像"。"""
    shared = [name for name in dimensions if name in left and name in right]
    items = sorted(
        ({"dim": name, "delta": round(abs(left[name] - right[name]), 3)} for name in shared),
        key=lambda item: (-item["delta"], dimensions.index(item["dim"])),
    )
    return items[:limit] if limit else items


def rank(dimensions, target, candidates):
    """按相似度降序返回候选。"""
    scored = []
    for label, vector in candidates:
        score = similarity(dimensions, target, vector)
        if score is None:
            continue
        scored.append((label, score))
    scored.sort(key=lambda item: (-item[1], str(item[0])))
    return scored


__all__ = ["similarity", "differences", "rank"]

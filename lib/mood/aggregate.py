"""分段汇总：按覆盖时长合成整曲结论。"""

from . import descriptors, emotion, fingerprint as fingerprint_mod

# 整曲场景标签的门槛：至少四成时长呈现该场景特征
SCENE_TRACK_SHARE = 0.40


def blend(mixtures):
    """按权重混合多段的情绪构成。"""
    combined = {}
    for mixture, share in mixtures:
        for name, value in mixture:
            combined[name] = combined.get(name, 0.0) + share * value
    total = sum(combined.values())
    if total <= 0:
        return []
    ordered = sorted(combined.items(), key=lambda item: item[1], reverse=True)[:4]
    head = sum(value for _name, value in ordered)
    return [(name, round(value / head, 4)) for name, value in ordered]


def split_share(report, names, share):
    """把一段的权重分给并列的标签：有构成比例就按比例分，没有就均分。"""
    if len(names) == 1:
        return [share]
    mixture = dict(getattr(report, "mixture", None) or [])
    weights = [max(mixture.get(name, 0.0), 1e-9) for name in names]
    total = sum(weights)
    if total <= 0:
        return [share / len(names)] * len(names)
    return [share * weight / total for weight in weights]


def label_distribution(entries, shares, total_seconds):
    """返回各标签的时长占比（按覆盖时长加权，并列段按构成比例分配）。"""
    totals = {}
    counts = {}
    order = []
    for share, entry in zip(shares, entries):
        report = entry["report"]
        names = report.tied or [report.dominant]
        names = [name for name in names if name and name != "未判定"]
        if not names:
            continue
        portions = split_share(report, names, share)
        for name, portion in zip(names, portions):
            if name not in totals:
                totals[name] = 0.0
                counts[name] = 0
                order.append(name)
            totals[name] += portion
            counts[name] += 1

    covered = sum(totals.values())
    if covered <= 0:
        return []
    items = [
        {
            "label": name,
            "share": round(totals[name] / covered, 4),
            "seconds": round(totals[name] * total_seconds, 3),
            "sections": counts[name],
        }
        for name in order
    ]
    items.sort(key=lambda item: (-item["share"], item["label"]))
    return items


def global_tags(entries, shares):
    """返回整曲标签：情绪按段时长加权，场景按覆盖占比判定。"""
    totals = {}
    scene_active = {name: 0.0 for name in emotion.SCENE_TAGS}
    for share, entry in zip(shares, entries):
        report = entry["report"]
        if report.label_state == "undecided":
            continue
        for item in report.tag_weights or []:
            tag = item.get("tag")
            if not tag or tag in emotion.SCENE_TAGS:
                continue
            totals[tag] = totals.get(tag, 0.0) + share * float(item.get("weight", 0.0))
        scores = emotion.scene_scores(report.valence, report.arousal, report.intensity)
        for name, value in scores.items():
            if value >= emotion.SCENE_FLOOR:
                scene_active[name] += share

    top = max(totals.values()) if totals else 0.0
    emotion_items = []
    if top > 0:
        emotion_items = sorted(
            ((tag, round(value / top, 3)) for tag, value in totals.items()),
            key=lambda item: (-item[1], item[0]),
        )[:emotion.EMOTION_TAG_SLOTS]

    scene_items = [
        (name, round(value, 3))
        for name, value in scene_active.items()
        if value >= SCENE_TRACK_SHARE
    ]
    scene_items.sort(key=lambda item: (-item[1], item[0]))
    scene_items = scene_items[:emotion.SCENE_TAG_SLOTS]

    items = emotion_items + scene_items
    if not items:
        return ["情绪信息不足"], []
    return [tag for tag, _weight in items], [
        {"tag": tag, "weight": round(weight, 3)} for tag, weight in items
    ]


def texture(entries, shares):
    """整首歌最常见的细分标签 + 按时长加权的音色坐标。"""
    totals = {}
    qualifiers = {}
    axis_totals = {}
    axis_weight = 0.0
    for share, entry in zip(shares, entries):
        item = entry["report"].texture or {}
        signature = item.get("signature") or ""
        if signature:
            totals[signature] = totals.get(signature, 0.0) + share
            qualifiers.setdefault(signature, list(item.get("qualifiers") or []))
        axes = item.get("axes") or {}
        if axes:
            axis_weight += share
            for name, value in axes.items():
                axis_totals[name] = axis_totals.get(name, 0.0) + share * value

    axes = {}
    if axis_weight > 0:
        axes = {
            name: round(axis_totals.get(name, 0.0) / axis_weight, 3)
            for name in descriptors.TIMBRE_AXES
            if name in axis_totals
        }

    if not totals:
        return None
    covered = sum(totals.values())
    ordered = sorted(totals.items(), key=lambda item: (-item[1], item[0]))
    signature = ordered[0][0]
    return {
        "signature": signature,
        "qualifiers": qualifiers.get(signature, []),
        "share": round(ordered[0][1] / covered, 4),
        "axes": axes,
        "summary": descriptors.timbre_summary(axes),
    }


def fingerprint(entries, shares):
    """整曲音色指纹：按时长加权平均；缺指纹（静音段）不参与。"""
    totals = {}
    weight = 0.0
    for share, entry in zip(shares, entries):
        vector = getattr(entry["report"], "fingerprint", None) or {}
        if not vector:
            continue
        weight += share
        for name, value in vector.items():
            totals[name] = totals.get(name, 0.0) + share * value
    if weight <= 0:
        return {}
    return {
        name: round(totals[name] / weight, 3)
        for name in fingerprint_mod.DIMENSIONS
        if name in totals
    }


def summarize(entries, weights):
    """把多段报告汇总成整曲级的标签/分布/质地（坐标由调用方加权）。"""
    total = sum(weights) or 1.0
    shares = [weight / total for weight in weights]

    mixture = blend([(entry["report"].mixture, share) for share, entry in zip(shares, entries)])
    distribution = label_distribution(entries, shares, total)
    pairs = [(item["label"], item["share"]) for item in distribution]
    if pairs:
        dominant, tied, state = emotion.leading(pairs)
        description = emotion.describe(pairs)
        margin = round(emotion.label_margin(pairs), 4)
    else:
        dominant, tied, state = emotion.leading(mixture)
        description = emotion.describe(mixture)
        margin = round(emotion.label_margin(mixture), 4)

    tags, tag_weights = global_tags(entries, shares)
    return {
        "mixture": mixture,
        "dominant": dominant,
        "description": description,
        "tied": tied,
        "label_state": state,
        "label_margin": margin,
        "label_confidence": round(emotion.label_confidence(pairs or mixture), 3),
        "tags": tags,
        "tag_weights": tag_weights,
        "tag_groups": emotion.tag_groups(tags),
        "tag_scope": "track",
        "label_distribution": distribution,
        "texture": texture(entries, shares),
        "fingerprint": fingerprint(entries, shares),
        "dominant_source": "sections",
    }


__all__ = [
    "SCENE_TRACK_SHARE", "blend", "split_share", "label_distribution",
    "global_tags", "texture", "fingerprint", "summarize",
]

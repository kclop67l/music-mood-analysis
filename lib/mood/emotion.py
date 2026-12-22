"""情绪原型与标签映射。"""

import math
from typing import List, Tuple


class Prototype(object):
    """情绪原型：坐标 + 展示用近义词。"""

    __slots__ = ("name", "valence", "arousal", "aliases")

    def __init__(self, name, valence, arousal, aliases):
        self.name = name
        self.valence = valence
        self.arousal = arousal
        self.aliases = aliases

    def __repr__(self):
        return "Prototype(%s, %.2f, %.2f)" % (self.name, self.valence, self.arousal)


PROTOTYPES = [
    Prototype("喜悦", 0.85, 0.62, ["快乐", "欢愉"]),
    Prototype("激昂", 0.55, 0.92, ["兴奋", "热血"]),
    Prototype("温柔", 0.68, 0.22, ["甜蜜", "暧昧"]),
    Prototype("平静", 0.22, 0.10, ["安宁", "舒缓"]),
    Prototype("伤感", -0.72, 0.32, ["悲伤", "苦情"]),
    Prototype("愤怒", -0.70, 0.88, ["怒火", "宣泄"]),
    # 纯音频最强可证成说法：紧张
    Prototype("紧张", -0.55, 0.62, ["紧绷", "压迫", "不安"]),
]

PROTOTYPE_BY_NAME = {p.name: p for p in PROTOTYPES}

# 语义型原型占位（需文本证据）
SEMANTIC_ONLY = ()

# 唤醒度在距离中的缩放：人们对唤醒度的分辨不如效价细腻
AROUSAL_WEIGHT = 0.85

# 高斯核带宽，越小则构成越集中
SIGMA = 0.30

# 词典分组先验的最大加成倍数
HINT_BOOST = 1.5


def _distance2(v, a, proto):
    dv = v - proto.valence
    da = (a - proto.arousal) * AROUSAL_WEIGHT
    return dv * dv + da * da


def compose(valence, arousal, hint_weights=None, top=4, floor=0.03, exclude=(), sigma=None):
    """返回 [(情绪名, 占比)]。"""
    width = SIGMA if sigma is None else sigma
    hint_weights = hint_weights or {}
    max_hint = max(hint_weights.values()) if hint_weights else 0.0

    raw = []
    for proto in PROTOTYPES:
        if proto.name in exclude:
            continue
        sim = math.exp(-_distance2(valence, arousal, proto) / (2.0 * width * width))
        boost = 1.0
        if max_hint > 0:
            share = hint_weights.get(proto.name, 0.0) / max_hint
            boost += HINT_BOOST * share * share
        raw.append((proto.name, sim * boost))

    total = sum(score for _, score in raw)
    if total <= 0:
        return [("平静", 1.0)]

    mixture = [(name, score / total) for name, score in raw]
    mixture.sort(key=lambda item: item[1], reverse=True)
    head = [(name, share) for name, share in mixture if share >= floor][:top]
    head_total = sum(share for _, share in head)
    return [(name, share / head_total) for name, share in head]


def dominant(mixture):
    return mixture[0][0] if mixture else "未判定"


def tie_names(mixture):
    """返回与第一名区分度不足的情绪名列表。"""
    if len(mixture) < 2:
        return []
    top = mixture[0][1]
    names = [name for name, share in mixture if top - share < MIXED_MARGIN]
    return names if len(names) > 1 else []


def leading(mixture):
    """返回 (主导情绪, 并列名单, 标签状态)。"""
    if not mixture:
        return "未判定", [], "undecided"
    names = tie_names(mixture)
    if names:
        return " / ".join(names), names, "mixed"
    return mixture[0][0], [], label_state(mixture)


def label_margin(mixture):
    """第一情绪与第二情绪的占比差，越小说明这个"主导"越站不住。"""
    if len(mixture) < 2:
        return 1.0 if mixture else 0.0
    return max(0.0, mixture[0][1] - mixture[1][1])


MIXED_MARGIN = 0.06


def label_state(mixture):
    """返回标签状态：decided / mixed / undecided。"""
    if not mixture:
        return "undecided"
    return "mixed" if label_margin(mixture) < MIXED_MARGIN else "decided"


def label_confidence(mixture):
    """对"单一主导情绪"这个判断的把握，0~1。"""
    if not mixture:
        return 0.0
    return max(0.0, min(1.0, label_margin(mixture) / 0.40))


def secondary(mixture, threshold=0.18):
    """次级情绪（构成占比超过阈值且非主导情绪）。"""
    return [name for name, share in mixture[1:] if share >= threshold]


def nearest(valence, arousal):
    return min(PROTOTYPES, key=lambda p: _distance2(valence, arousal, p)).name


def polarity_label(valence):
    if valence > 0.15:
        return "正向"
    if valence < -0.15:
        return "负向"
    return "中性"


def arousal_label(arousal):
    if arousal >= 0.66:
        return "高"
    if arousal >= 0.33:
        return "中"
    return "低"


def quadrant(valence, arousal):
    """情绪四象限的中文描述。极性阈值与 polarity_label 保持一致。"""
    if abs(valence) < 0.15:
        vertical = "中性"
    else:
        vertical = "正向" if valence > 0 else "负向"
    horizontal = "高唤醒" if arousal >= 0.5 else "低唤醒"
    return "%s · %s" % (horizontal, vertical)


# --------------------------------------------------------------------------
# 歌单标签
# --------------------------------------------------------------------------
# 情绪标签与情绪原型一一对齐：主导情绪是什么，标签就跟着是什么。
# 旧实现按 (效价, 唤醒) 硬阈值分组，会出现"情绪判紧张、标签却写愤怒"的矛盾。
EMOTION_TAGS = {
    "喜悦": ("快乐", "明亮", "阳光"),
    "激昂": ("燃", "运动", "爆发"),
    "温柔": ("温柔", "治愈", "甜"),
    "平静": ("平静", "氛围", "舒缓"),
    "伤感": ("伤感", "抒情", "深夜"),
    "愤怒": ("愤怒", "宣泄", "摇滚"),
    "紧张": ("紧张", "焦虑", "悬疑"),
}

# 场景/时段标签从 (效价, 唤醒, 强度) 连续打分，不做硬分档，避免边界处整组跳变。
# 只保留"有独立声学签名"的功能场景：派对/健身看高唤醒，通勤/散步看中段，
# 专注/助眠看低唤醒低强度。时段与天气（深夜、雨天）声学测不出来，不放进这一层。
SCENE_TAGS = ("派对", "健身", "通勤", "散步", "专注", "助眠")
SCENE_WEIGHT = 0.55
EMOTION_WEIGHT = 1.0
# 情绪与场景各自保留名额：场景隶属度再高，也不会被情绪标签挤光
EMOTION_TAG_SLOTS = 3
SCENE_TAG_SLOTS = 2
SCENE_FLOOR = 0.30
MIN_INTENSITY_FOR_TAGS = 0.25


def _ramp(value, low, high):
    """从 low 线性升到 high，结果夹在 [0, 1]。"""
    if high <= low:
        return 1.0 if value >= high else 0.0
    return max(0.0, min(1.0, (value - low) / (high - low)))


def _band(value, low, high, soft=0.08):
    """区间隶属度：进入 low 之前线性上升、越过 high 之后线性下降。"""
    return max(0.0, min(_ramp(value, low - soft, low), 1.0 - _ramp(value, high, high + soft)))


def scene_scores(valence, arousal, intensity):
    """返回各功能场景的连续隶属度。"""
    return {
        "派对": _ramp(arousal, 0.55, 0.80) * _ramp(valence, 0.20, 0.48),
        "健身": _ramp(arousal, 0.62, 0.85) * _ramp(valence, 0.00, 0.28),
        "通勤": _band(arousal, 0.28, 0.58) * (1.0 - min(1.0, abs(valence) / 0.5)),
        "散步": _band(arousal, 0.18, 0.46) * _ramp(valence, 0.05, 0.35),
        "专注": (1.0 - _ramp(arousal, 0.15, 0.38)) * (1.0 - _ramp(intensity, 0.30, 0.65))
                * (1.0 - _ramp(-valence, 0.10, 0.40)),
        "助眠": (1.0 - _ramp(arousal, 0.10, 0.28)) * _ramp(valence, 0.0, 0.30),
    }


def tag_profile(valence, arousal, intensity, mixture=None,
                min_intensity=MIN_INTENSITY_FOR_TAGS, scope="track"):
    """返回 [(标签, 权重)]，权重按最大值归一到 1。"""
    if intensity < min_intensity:
        return []
    if mixture is None:
        mixture = compose(valence, arousal)

    emotion_scores = {}
    for name, share in mixture:
        for tag in EMOTION_TAGS.get(name, ()):
            emotion_scores[tag] = emotion_scores.get(tag, 0.0) + share

    top_emotion = max(emotion_scores.values()) if emotion_scores else 0.0
    emotion_items = []
    if top_emotion > 0:
        # 先给"主导 + 混入"各留一个主标签，避免同一情绪的 3 个近义词刷屏
        picked = []
        for name, _share in mixture:
            primary = EMOTION_TAGS.get(name, (None,))[0]
            if primary and primary not in picked:
                picked.append(primary)
            if len(picked) >= EMOTION_TAG_SLOTS:
                break
        for tag, _score in sorted(emotion_scores.items(), key=lambda item: (-item[1], item[0])):
            if len(picked) >= EMOTION_TAG_SLOTS:
                break
            if tag not in picked:
                picked.append(tag)
        emotion_items = [
            (tag, EMOTION_WEIGHT * emotion_scores[tag] / top_emotion) for tag in picked
        ]

    scene = scene_scores(valence, arousal, intensity) if scope != "section" else {}
    scene_items = [
        (tag, SCENE_WEIGHT * value)
        for tag, value in scene.items()
        if value >= SCENE_FLOOR
    ]
    scene_items.sort(key=lambda item: (-item[1], item[0]))
    scene_items = scene_items[:SCENE_TAG_SLOTS]

    items = emotion_items + scene_items
    items.sort(key=lambda item: (-item[1], item[0]))
    return items


def tag_groups(tags, scope="track"):
    """把标签分成情绪/场景两组；section 作用域不输出 scene 键。"""
    groups = {"emotion": []}
    if scope != "section":
        groups["scene"] = []
    for tag in tags or []:
        if tag in SCENE_TAGS and scope != "section":
            groups["scene"].append(tag)
        else:
            groups["emotion"].append(tag)
    return groups


def tag_summary(valence, arousal, intensity, mixture=None, **kwargs):
    """返回 (标签名列表, [{"tag", "weight"}])；没有足够证据时退化为"情绪信息不足"。"""
    profile = tag_profile(valence, arousal, intensity, mixture, **kwargs)
    if not profile:
        return ["情绪信息不足"], []
    return (
        [tag for tag, _weight in profile],
        [{"tag": tag, "weight": round(weight, 3)} for tag, weight in profile],
    )


def tags_for(valence, arousal, intensity, mixture=None, **kwargs):
    """只要标签名的便捷入口；没有足够证据时返回"情绪信息不足"。"""
    return tag_summary(valence, arousal, intensity, mixture, **kwargs)[0]

def describe(mixture, limit=2):
    """返回主导情绪描述串。"""
    if not mixture:
        return "未判定"
    names = tie_names(mixture)
    if names:
        return "%s（难以区分）" % " / ".join(names)
    head = mixture[0][0]
    extras = secondary(mixture)[:limit]
    if extras:
        return "%s（混入 %s）" % (head, " / ".join(extras))
    return head


def summarize(mixture):
    """返回 (描述, 状态, 区分度)，一次把标签该说清楚的事都算出来。"""
    return describe(mixture), label_state(mixture), round(label_margin(mixture), 4)


__all__ = [
    "Prototype", "PROTOTYPES", "PROTOTYPE_BY_NAME", "SEMANTIC_ONLY",
    "compose", "dominant", "tie_names", "leading", "secondary", "nearest",
    "label_margin", "label_state", "label_confidence", "summarize", "MIXED_MARGIN",
    "polarity_label", "arousal_label", "quadrant",
    "EMOTION_TAGS", "scene_scores", "tag_profile", "tag_summary", "tags_for", "tag_groups",
    "SCENE_TAGS", "SCENE_WEIGHT", "EMOTION_TAG_SLOTS", "SCENE_TAG_SLOTS", "SCENE_FLOOR",
    "describe", "SIGMA", "AROUSAL_WEIGHT",
]

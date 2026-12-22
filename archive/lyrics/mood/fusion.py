"""融合：同一首作品既有歌词又有音频时，把两路结论合成一份报告。

两种模态各自有盲区——
    歌词：知道"唱什么"，但不知道"唱得多激烈"（速度、响度、亮度）
    音频：知道"多激烈"，但不知道"在唱什么"（反讽、叙事内容）
所以按置信度加权平均坐标，并按两个模态的构成比例混合情绪构成，
而不是简单取其中一路。
"""

from . import descriptors, emotion
from .analyzer import MoodReport

# 两路分歧超过这个阈值时，认为互相矛盾，扣减置信度
CONFLICT_VALENCE = 0.45
CONFLICT_AROUSAL = 0.40
CONFLICT_PENALTY = 0.72


def _weights(text_report, audio_report):
    text_weight = max(text_report.confidence, 0.05)
    audio_weight = max(audio_report.confidence, 0.05) * 0.85  # 音频线索整体略逊于明确词义
    return text_weight, audio_weight


def _blend_mixture(text_report, audio_report, text_weight, audio_weight):
    combined = {}
    for name, share in text_report.mixture:
        combined[name] = combined.get(name, 0.0) + text_weight * share
    for name, share in audio_report.mixture:
        combined[name] = combined.get(name, 0.0) + audio_weight * share
    total = sum(combined.values())
    if total <= 0:
        return []
    ordered = sorted(combined.items(), key=lambda item: item[1], reverse=True)[:4]
    head_total = sum(share for _, share in ordered)
    return [(name, round(share / head_total, 4)) for name, share in ordered]


def _polarities(valence):
    positive = min(1.0, max(0.0, (valence + 1.0) / 2.0))
    return {
        "positive": round(positive, 4),
        "negative": round(1.0 - positive, 4),
        "neutral": 0.0,
    }


def _merge_dimension_confidence(text_report, audio_report, text_weight, audio_weight):
    """两个模态各自对"效价/唤醒度"的把握，按融合权重取平均。"""
    total = text_weight + audio_weight or 1.0
    merged = {}
    for key in ("valence", "arousal"):
        text_value = (text_report.dimension_confidence or {}).get(key, 0.0)
        audio_value = (audio_report.dimension_confidence or {}).get(key, 0.0)
        merged[key] = round((text_value * text_weight + audio_value * audio_weight) / total, 3)
    return merged


def fuse(text_report, audio_report, title=None):
    """把歌词报告与音频报告融合成一份报告。"""
    text_weight, audio_weight = _weights(text_report, audio_report)
    total_weight = text_weight + audio_weight

    valence = (text_report.valence * text_weight + audio_report.valence * audio_weight) / total_weight
    arousal = (text_report.arousal * text_weight + audio_report.arousal * audio_weight) / total_weight
    intensity = (text_report.intensity * text_weight + audio_report.intensity * audio_weight) / total_weight

    confidence = 1.0 - (1.0 - text_report.confidence) * (1.0 - audio_report.confidence)
    conflict = (
        abs(text_report.valence - audio_report.valence) > CONFLICT_VALENCE
        or abs(text_report.arousal - audio_report.arousal) > CONFLICT_AROUSAL
    )
    if conflict:
        confidence *= CONFLICT_PENALTY
    confidence = max(0.05, min(0.95, confidence))

    mixture = _blend_mixture(text_report, audio_report, text_weight, audio_weight)
    if mixture:
        dominant, tied, label_state = emotion.leading(mixture)
        description = emotion.describe(mixture)
        label_margin = round(emotion.label_margin(mixture), 4)
    else:
        dominant = text_report.dominant
        tied = list(text_report.tied)
        label_state = text_report.label_state
        description = text_report.description
        label_margin = text_report.label_margin

    stats = dict(text_report.stats)
    stats["audio_confidence"] = round(audio_report.confidence, 4)
    stats["text_confidence"] = round(text_report.confidence, 4)

    components = [
        {
            "kind": "lyrics",
            "label": "歌词",
            "weight": round(text_weight / total_weight, 3),
            "valence": text_report.valence,
            "arousal": text_report.arousal,
            "confidence": text_report.confidence,
            "dominant": text_report.description,
        },
        {
            "kind": "audio",
            "label": "音频",
            "weight": round(audio_weight / total_weight, 3),
            "valence": audio_report.valence,
            "arousal": audio_report.arousal,
            "confidence": audio_report.confidence,
            "dominant": audio_report.description,
        },
    ]

    # 语种标签来自歌词侧（音频无法判断人声语言）
    text_tags = text_report.tags or []
    language = "中文" if "中文" in text_tags else ("英文" if "英文" in text_tags else None)
    tags, tag_weights = emotion.tag_summary(
        valence, arousal, intensity, mixture, language=language, min_intensity=0.0
    )

    report = MoodReport(
        title=title or text_report.title or audio_report.title,
        valence=round(valence, 4),
        arousal=round(arousal, 4),
        intensity=round(intensity, 4),
        confidence=round(confidence, 4),
        dominant=dominant,
        description=description,
        mixture=mixture,
        tags=tags,
        polarities=_polarities(valence),
        evidence=list(text_report.evidence),
        lines=list(text_report.lines),
        stats=stats,
        summary="",
        source_kind="fused",
        audio=audio_report.audio,
        components=components,
        descriptors=descriptors.merge(text_report.descriptors, audio_report.descriptors),
        tag_weights=tag_weights,
        tag_groups=emotion.tag_groups(tags),
        label_state=label_state,
        label_margin=label_margin,
        label_confidence=round(emotion.label_confidence(mixture), 3),
        dimension_confidence=_merge_dimension_confidence(
            text_report, audio_report, text_weight, audio_weight
        ),
        segments=list(audio_report.segments),
        tied=tied,
        texture=audio_report.texture,
    )
    report.summary = _summarize(report, text_report, audio_report, conflict)
    return report


def _summarize(report, text_report, audio_report, conflict):
    head = "歌词：%s（效价 %+.2f）；音频：%s（效价 %+.2f）。" % (
        text_report.dominant,
        text_report.valence,
        audio_report.dominant,
        audio_report.valence,
    )
    weights = " / ".join(
        "%s %s" % (item["label"], _percent(item["weight"])) for item in report.components
    )
    tail = "%s 加权得到%s，置信度 %.2f。" % (weights, report.description, report.confidence)
    if conflict:
        tail += "两路存在分歧，置信度已下调。"
    return head + tail


def _percent(value):
    return "%d%%" % int(round(value * 100.0))


__all__ = ["fuse", "CONFLICT_VALENCE", "CONFLICT_AROUSAL"]

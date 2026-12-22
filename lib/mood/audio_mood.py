"""音频特征到效价/唤醒度坐标及情绪报告的映射。"""

import os

from . import aggregate, descriptors, emotion, fingerprint
from .model import MoodReport
from .audio_errors import AudioError
from .audio_features import AudioFeatures, features_from_source
from .audiofile import read_audio

# 归一化锚点：把物理量压到 [0,1]，锚点取自常见流行乐的分布
TEMPO_RANGE = (55.0, 165.0)
ONSET_RANGE = (0.3, 6.0)
LOUD_RANGE = (-32.0, -8.0)
CENTROID_RANGE = (250.0, 2000.0)
ZCR_RANGE = (150.0, 1500.0)      # 过零率单位为"次/秒"
FLUX_RANGE = (0.05, 0.45)
LOW_RANGE = (0.0, 0.5)           # 低频占比：只给描述层的能量用，不参与 V/A

# 唤醒度权重
AROUSAL_WEIGHTS = (("tempo", 0.34), ("onset", 0.24), ("loud", 0.22), ("bright", 0.12), ("flux", 0.08))

# 效价权重
VALENCE_MODE_WEIGHT = 0.62
VALENCE_BRIGHT_WEIGHT = 0.16
VALENCE_ROUGH_WEIGHT = 0.10
VALENCE_TEMPO_WEIGHT = 0.10

CONFIDENCE_CAP = 0.82

# 手动 BPM 的节拍可信度下限
MANUAL_TEMPO_STRENGTH = 0.75

# 语义型原型（纯音频不可判定）
AUDIO_EXCLUDE = emotion.SEMANTIC_ONLY

# 无词典先验时的高斯核带宽
AUDIO_SIGMA = 0.22


def _clamp(value, lo, hi):
    return lo if value < lo else hi if value > hi else value


def _norm(value, bounds):
    lo, hi = bounds
    if hi <= lo:
        return 0.0
    return _clamp((value - lo) / (hi - lo), 0.0, 1.0)


def normalized(features):
    """把特征归一到 [0,1]，得到各条线索的强度。"""
    return {
        "tempo": _norm(features.tempo_bpm, TEMPO_RANGE),
        "onset": _norm(features.onset_rate, ONSET_RANGE),
        "loud": _norm(features.rms_db, LOUD_RANGE),
        "bright": _norm(features.centroid_hz, CENTROID_RANGE),
        "zcr": _norm(features.zcr, ZCR_RANGE),
        "flux": _norm(features.flux, FLUX_RANGE),
        "low": _norm(features.low_ratio, LOW_RANGE),
    }


def _tempo_strength(features):
    """节拍这一路的可信度。手动指定时给一个下限，但不会低于检测到的周期性。"""
    strength = features.tempo_strength
    if getattr(features, "tempo_source", "detected") == "manual":
        strength = max(strength, MANUAL_TEMPO_STRENGTH)
    return strength


def scores(features):
    """返回 (效价, 唤醒度, 强度, 置信度)。"""
    cue = normalized(features)

    arousal = sum(weight * cue[name] for name, weight in AROUSAL_WEIGHTS)
    arousal = _clamp(arousal, 0.0, 1.0)

    # 大调 +1、小调 -1，再由调式明确度决定这条线索有多可信
    if features.mode == "major":
        mode_signal = features.mode_strength
    elif features.mode == "minor":
        mode_signal = -features.mode_strength
    else:
        mode_signal = 0.0

    brightness_signal = 2.0 * cue["bright"] - 1.0
    rough_signal = 2.0 * cue["zcr"] - 1.0
    tempo_signal = 2.0 * cue["tempo"] - 1.0

    valence = (
        VALENCE_MODE_WEIGHT * mode_signal
        + VALENCE_BRIGHT_WEIGHT * brightness_signal
        - VALENCE_ROUGH_WEIGHT * rough_signal
        + VALENCE_TEMPO_WEIGHT * tempo_signal
    )
    valence = _clamp(valence, -1.0, 1.0)

    intensity = _clamp(
        0.40 * cue["tempo"] + 0.35 * cue["loud"] + 0.25 * cue["onset"], 0.0, 1.0
    )

    size_factor = _clamp(features.analyzed_seconds / 12.0, 0.15, 1.0)
    tempo_strength = _tempo_strength(features)
    confidence = _clamp(
        0.22 + 0.32 * features.mode_strength + 0.18 * tempo_strength + 0.22 * size_factor,
        0.05,
        CONFIDENCE_CAP,
    )
    return valence, arousal, intensity, confidence


def dimension_confidence(features):
    """效价 / 唤醒度各自的把握：效价靠调式，唤醒度靠速度与节拍。"""
    size_factor = _clamp(features.analyzed_seconds / 12.0, 0.15, 1.0)
    return {
        "valence": round(_clamp(0.20 + 0.55 * features.mode_strength + 0.25 * size_factor, 0.0, 0.95), 3),
        "arousal": round(_clamp(0.20 + 0.55 * _tempo_strength(features) + 0.25 * size_factor, 0.0, 0.95), 3),
    }


def cues(features, scope="track"):
    """列出人可读的判断线索，供报告展示。effect 用短标记，方便一行排开。"""
    dynamic = descriptors.dynamic_value(features, scope)
    dynamic_word = descriptors.dynamic_label(dynamic, scope).replace("动态", "").replace("段内", "")
    items = [
        {
            "name": "速度",
            "value": ("%.0f BPM（手动）" % features.tempo_bpm
                      if getattr(features, "tempo_source", "detected") == "manual"
                      else "%.0f BPM" % features.tempo_bpm)
            if features.tempo_bpm else "未测出",
            "effect": "↑唤醒" if features.tempo_bpm >= 110 else "↓唤醒",
            "strength": round(_norm(features.tempo_bpm, TEMPO_RANGE), 3),
        },
        {
            "name": "起音密度",
            "value": "%.1f 次/秒" % features.onset_rate,
            "effect": "↑唤醒" if features.onset_rate >= 2.0 else "↓唤醒",
            "strength": round(_norm(features.onset_rate, ONSET_RANGE), 3),
        },
        {
            "name": "响度",
            "value": "%.1f dBFS" % features.rms_db,
            "effect": "↑唤醒" if features.rms_db > -18.0 else "↓唤醒",
            "strength": round(_norm(features.rms_db, LOUD_RANGE), 3),
        },
        {
            "name": "音色",
            "value": "质心 %.0f Hz / 高频 %.0f%%" % (features.centroid_hz, features.high_ratio * 100.0),
            "effect": "↑正向" if features.centroid_hz >= 800 else "↓正向",
            "strength": round(_norm(features.centroid_hz, CENTROID_RANGE), 3),
        },        {
            "name": "调式",
            "value": ("%s（手动指定，自动判定为 %s）"
                      % (features.key_label, features.key_detected or "—")
                      if getattr(features, "key_source", "detected") == "manual"
                      else "%s（明确度 %.2f）" % (features.key_label, features.mode_strength)),
            "effect": "↑正向" if features.mode == "major" else "↓正向",
            "strength": round(features.mode_strength, 3),
        },
        {
            "name": "整曲动态" if scope != "section" else "段内动态",
            "value": "%.1f dB" % dynamic,
            "effect": dynamic_word,
            "strength": round(_clamp(dynamic / 20.0, 0.0, 1.0), 3),
        },
    ]
    return items


def _summary(features, valence, arousal, dominant):
    tempo = "%.0f BPM" % features.tempo_bpm
    if getattr(features, "tempo_source", "detected") == "manual":
        tempo += "（手动指定）"
    key = features.key_label
    if getattr(features, "key_source", "detected") == "manual":
        key += "（手动指定）"
    return "整体%s、%s唤醒，以%s为主（%s · %s · %s）。" % (
        emotion.polarity_label(valence),
        emotion.arousal_label(arousal),
        dominant,
        key,
        "%.1f 秒音频" % features.analyzed_seconds,
        tempo,
    )


def _build_report(title, features, valence, arousal, intensity, confidence, audio_extra,
                  scope="track"):
    # 音频只能判断"多快多亮多响"，判不了恐惧/孤独/怀旧这类需要情境的构念
    mixture = emotion.compose(valence, arousal, exclude=AUDIO_EXCLUDE, sigma=AUDIO_SIGMA)
    dominant, tied, label_state = emotion.leading(mixture)
    description = emotion.describe(mixture)
    label_margin = round(emotion.label_margin(mixture), 4)
    tags, tag_weights = emotion.tag_summary(
        valence, arousal, intensity, mixture, min_intensity=0.0, scope=scope
    )
    audio = features.to_dict()
    audio.update(audio_extra)
    audio["cues"] = cues(features, scope)

    report = MoodReport(
        title=title,
        valence=round(valence, 4),
        arousal=round(arousal, 4),
        intensity=round(intensity, 4),
        confidence=round(confidence, 4),
        dominant=dominant,
        description=description,
        mixture=[(name, round(share, 4)) for name, share in mixture],
        tags=tags,
        polarities=_polarities(valence),
        summary="",
        source_kind="audio",
        audio=audio,
        descriptors=descriptors.audio_descriptors(features, scope=scope),
        tag_weights=tag_weights,
        tag_groups=emotion.tag_groups(tags, scope=scope),
        tag_scope=scope,
        label_state=label_state,
        label_margin=label_margin,
        label_confidence=round(emotion.label_confidence(mixture), 3),
        dimension_confidence=dimension_confidence(features),
        tied=tied,
        texture=descriptors.texture(features, scope=scope),
        energy=descriptors.energy(features),
        fingerprint=fingerprint.fingerprint(features),
    )
    report.summary = _summary(features, valence, arousal, dominant)
    return report


def _polarities(valence):
    """音频没有逐词极性，用一条有符号的"正向/负向"分布近似。"""
    positive = _clamp((valence + 1.0) / 2.0, 0.0, 1.0)
    return {
        "positive": round(positive, 4),
        "negative": round(1.0 - positive, 4),
        "neutral": 0.0,
    }


def analyze_features(title, features, scope="track"):
    """由已提取特征生成报告。"""
    # windows == 0 表示连一帧频谱都没取到（文件过短），此时任何结论都不可靠
    if features.is_silent or features.analyzed_seconds < 0.5 or features.windows < 1:
        return _silent_report(title, features, scope)

    valence, arousal, intensity, confidence = scores(features)
    return _build_report(
        title,
        features,
        valence,
        arousal,
        intensity,
        confidence,
        {"analyzed": True},
        scope=scope,
    )


def _silent_report(title, features, scope="track"):
    audio = features.to_dict()
    audio["analyzed"] = False
    audio["cues"] = [
        {"name": "响度", "value": "%.1f dBFS" % features.rms_db, "effect": "接近静音", "strength": 0.0}
    ]
    return MoodReport(
        title=title,
        valence=0.0,
        arousal=0.1,
        intensity=0.0,
        confidence=0.05,
        dominant="未判定",
        description="未判定",
        mixture=[],
        tags=["情绪信息不足"],
        polarities={"positive": 0.0, "negative": 0.0, "neutral": 1.0},
        summary="音频接近静音或过短，无法判断情绪。",
        source_kind="audio",
        audio=audio,
        descriptors=descriptors.audio_descriptors(features, scope=scope),
        tag_weights=[],
        tag_groups=emotion.tag_groups(["情绪信息不足"], scope=scope),
        tag_scope=scope,
        label_state="undecided",
        label_margin=0.0,
        label_confidence=0.0,
        dimension_confidence={"valence": 0.05, "arousal": 0.05},
    )


def analyze_audio(path, max_seconds=None, title=None, raw=None, decoder=None,
                  allow_transcode=True, bpm=None, start=None, end=None, segments=None,
                  full=False, key=None):
    """分析音频文件并返回 MoodReport。"""
    src = read_audio(path, raw=raw, decoder=decoder, allow_transcode=allow_transcode)
    features = features_from_source(
        src, max_seconds=max_seconds, bpm=bpm, start=start, end=end, full=full, key=key
    )
    if title is None:
        title = os.path.basename(path)
    report = analyze_features(title, features)
    if segments and int(segments) > 1:
        report = _sectioned_report(report, src, features, int(segments), bpm, key)
    return report


def _sectioned_report(report, src, features, count, bpm, key=None):
    """把分析区间均分为 count 段并汇总。"""
    low, high = features.segment_start, features.segment_end
    span = (high - low) / float(count)
    entries = []
    for index in range(count):
        start = low + index * span
        end = min(start + span, high)
        try:
            piece = features_from_source(src, max_seconds=None, bpm=bpm, start=start, end=end,
                                         key=key)
        except (ValueError, AudioError):
            continue
        section = analyze_features("段 %d" % (index + 1), piece, scope="section")
        entries.append({
            "title": "段 %d" % (index + 1),
            "start": start,
            "end": end,
            "report": section,
            "features": descriptors.section_features(piece),
        })

    if not entries:
        return report

    weights = [max(0.0, entry["end"] - entry["start"]) for entry in entries]
    total = sum(weights) or 1.0
    shares = [weight / total for weight in weights]
    summary = aggregate.summarize(entries, weights)

    report.valence = round(sum(share * entry["report"].valence
                               for share, entry in zip(shares, entries)), 4)
    report.arousal = round(sum(share * entry["report"].arousal
                               for share, entry in zip(shares, entries)), 4)
    report.intensity = round(sum(share * entry["report"].intensity
                                 for share, entry in zip(shares, entries)), 4)
    report.confidence = round(sum(share * entry["report"].confidence
                                  for share, entry in zip(shares, entries)), 4)
    report.energy = round(sum(share * entry["report"].energy
                              for share, entry in zip(shares, entries)), 4)
    report.dominant = summary["dominant"]
    report.description = summary["description"]
    report.mixture = summary["mixture"]
    report.tags = summary["tags"]
    report.tag_weights = summary["tag_weights"]
    report.tag_groups = summary["tag_groups"]
    report.tag_scope = summary["tag_scope"]
    report.label_state = summary["label_state"]
    report.label_margin = summary["label_margin"]
    report.label_confidence = summary["label_confidence"]
    report.tied = summary["tied"]
    report.texture = summary["texture"]
    report.label_distribution = summary["label_distribution"]
    report.dominant_source = summary["dominant_source"]
    report.fingerprint = summary["fingerprint"]

    report.segments = []
    for index, (share, entry) in enumerate(zip(shares, entries)):
        section = entry["report"]
        report.segments.append({
            "index": index + 1,
            "title": entry["title"],
            "start": round(entry["start"], 2),
            "end": round(entry["end"], 2),
            "share": round(share, 3),
            "weight_seconds": round(weights[index], 3),
            "valence": section.valence,
            "arousal": section.arousal,
            "energy": section.energy,
            "features": entry["features"],
            "fingerprint": section.fingerprint,
            "dominant": section.dominant,
            "confidence": section.confidence,
            "label_state": section.label_state,
        })

    report.summary = _summary(features, report.valence, report.arousal, report.dominant)
    return report


__all__ = ["analyze_audio", "analyze_features", "scores", "cues", "normalized", "AudioFeatures"]

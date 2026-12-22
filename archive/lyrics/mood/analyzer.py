"""情绪分析引擎。

处理流程：

    文本 -> 断句 -> 分词 -> 逐句打分（否定/程度/重复衰减）
         -> 标点与排版特征修正 -> 文档级加权聚合
         -> 效价-唤醒度坐标 -> 情绪构成 / 歌单标签 / 置信度

所有环节都是确定性规则，不含模型、不含随机性，同样的输入永远得到同样的输出。
"""

import math
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from . import descriptors, emotion
from .lexicon import (
    DIMINISHER,
    EMOTION,
    FILLER,
    INTENSIFIER,
    NEGATION_DAMPING,
    NEGATOR,
    PRONOUN,
)
from .tokenizer import repeat_key, split_segments, tokenize
from .zh_convert import to_simplified

# 回看多少个 token 寻找否定词 / 程度副词
MODIFIER_WINDOW = 3

# 同一句里同一个词第 n 次出现的显著度衰减
REPEAT_SALIENCE_DECAY = 0.45

# 副歌重复行在文档聚合中的权重上限（重复加分但不无限放大）
REPEAT_WEIGHT_CAP = 2.0

# 标点对唤醒度的影响
EXCLAIM_AROUSAL = 0.12
QUESTION_AROUSAL = 0.06
ELLIPSIS_AROUSAL = -0.10
UPPERCASE_AROUSAL = 0.08

# 文字判断唤醒度比判断极性更难，置信度统一打折
AROUSAL_CONFIDENCE_DISCOUNT = 0.8

_ELLIPSIS_RE = re.compile(r"[.．]{2,}")

# 效价绝对值低于该阈值的词视为"无极性"（意象词），不参与效价平均
VALENCE_EPS = 0.06


def _clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


@dataclass
class Hit(object):
    """一次情绪词命中，记录规则处理后的实际贡献。"""

    word: str
    valence: float
    arousal: float
    salience: float
    negated: bool = False
    factor: float = 1.0
    hint: Optional[str] = None


@dataclass
class LineAnalysis(object):
    """单句分析结果。"""

    index: int
    text: str
    valence: float
    arousal: float
    salience: float
    affective_salience: float = 0.0
    hits: List[Hit] = field(default_factory=list)
    repeat_key: str = ""
    repeats: int = 1

    @property
    def has_emotion(self):
        return self.salience > 0.0

    @property
    def label(self):
        return emotion.describe(emotion.compose(self.valence, self.arousal))


@dataclass
class MoodReport(object):
    """一首作品的情绪报告（歌词、音频、或两者融合）。"""

    title: str
    valence: float
    arousal: float
    intensity: float
    confidence: float
    dominant: str
    description: str
    mixture: List[Tuple[str, float]]
    tags: List[str]
    polarities: Dict[str, float]
    evidence: List[Dict]
    lines: List[LineAnalysis]
    stats: Dict[str, float]
    summary: str
    source_kind: str = "lyrics"          # lyrics | audio | fused
    audio: Optional[Dict] = None         # 音频特征（含线索）
    components: Optional[List[Dict]] = None  # 融合时各模态的独立结论
    # 描述特征层：只说明"这是什么"，绝不参与效价/唤醒度计算
    descriptors: List[Dict] = field(default_factory=list)
    # 歌单标签的权重（与 tags 同序，含语种等筛选标签）
    tag_weights: List[Dict] = field(default_factory=list)
    # 标签分层：{"emotion": [...], "scene": [...], "language": [...]}
    tag_groups: Dict[str, List[str]] = field(default_factory=dict)
    # 标签作用域：section = 只对本段成立（局部感受）；track = 对整首成立（场景/用法）
    tag_scope: str = "track"
    # 标签状态：decided / mixed / undecided；margin 越小，"主导"越站不住
    label_state: str = "decided"
    label_margin: float = 1.0
    label_confidence: float = 1.0
    # 分维度把握：效价与唤醒度各自的可信度
    dimension_confidence: Dict[str, float] = field(default_factory=dict)
    # 音频分段情绪（--segments 时填充）
    segments: List[Dict] = field(default_factory=list)
    # 与第一名并列、区分度不足的情绪名；此时 dominant 写作"喜悦 / 激昂"
    tied: List[str] = field(default_factory=list)
    # 细分标签：情绪名之外的限定语（只有音频能给出）
    texture: Optional[Dict] = None
    # 分段汇总时各标签的时长占比：[{"label", "share", "seconds", "sections"}]
    label_distribution: List[Dict] = field(default_factory=list)
    # 主导情绪的判定来源：mixture（坐标构成）或 sections（各段标签的时长占比）
    dominant_source: str = "mixture"


# --------------------------------------------------------------------------
# 单句
# --------------------------------------------------------------------------
def _scan_modifiers(tokens, idx):
    """向前回看，返回 (程度系数, 是否被否定)。

    否定作用域很窄：只穿过虚词与程度副词，遇到未收录的实词
    （"别**用**谎言"里的"用"）或更靠前的情绪词就停止。
    否则会把"别用谎言"误判成"不谎言"。
    """
    factor = 1.0
    negated = False
    start = max(0, idx - MODIFIER_WINDOW)
    for prev in reversed(tokens[start:idx]):
        entry = prev.entry
        if entry is None:
            break
        if entry.kind == EMOTION or entry.kind == PRONOUN:
            break
        if entry.kind == INTENSIFIER:
            factor *= entry.salience
        elif entry.kind == DIMINISHER:
            factor *= entry.salience
        elif entry.kind == NEGATOR:
            negated = not negated
        elif entry.kind != FILLER:
            break
    return factor, negated


def analyze_line(body, terminator="", index=0):
    """分析一个句子/一行歌词。"""
    tokens = tokenize(body)
    hits = []
    seen = {}

    for idx, tok in enumerate(tokens):
        entry = tok.entry
        if entry is None or entry.kind != EMOTION:
            continue

        factor, negated = _scan_modifiers(tokens, idx)
        valence = entry.valence
        arousal = entry.arousal
        if negated:
            # 否定：极性翻转，强度打折；程度副词只取平方根生效
            valence = -valence * NEGATION_DAMPING * math.sqrt(factor)
            arousal = arousal * (factor ** 0.25) * 0.95
        else:
            valence = valence * factor
            arousal = arousal * (factor ** 0.6)

        seen_count = seen.get(entry.word, 0)
        seen[entry.word] = seen_count + 1
        salience = entry.salience * (REPEAT_SALIENCE_DECAY ** seen_count)

        hits.append(
            Hit(
                word=entry.word,
                valence=_clamp(valence, -1.0, 1.0),
                arousal=_clamp(arousal, 0.0, 1.0),
                salience=_clamp(salience, 0.0, 3.0),
                negated=negated,
                factor=factor,
                hint=entry.hint,
            )
        )

    total = sum(h.salience for h in hits)
    # 效价只由"有极性"的词决定：像"路 / 灯 / 天空"这类意象词效价为 0，
    # 若一起进分母会把情绪稀释成中性，所以单独用 affective_salience 归一化。
    affective = [h for h in hits if abs(h.valence) >= VALENCE_EPS]
    affective_total = sum(h.salience for h in affective)
    if affective_total > 0:
        valence = sum(h.valence * h.salience for h in affective) / affective_total
    else:
        valence = 0.0
    if total > 0:
        arousal = sum(h.arousal * h.salience for h in hits) / total
    else:
        arousal = 0.0

    if _ELLIPSIS_RE.search(body) or "…" in body or "…" in terminator:
        arousal = _clamp(arousal + ELLIPSIS_AROUSAL, 0.0, 1.0)

    return LineAnalysis(
        index=index,
        text=body.strip(),
        valence=round(valence, 4),
        arousal=round(arousal, 4),
        salience=total,
        affective_salience=affective_total,
        hits=hits,
        repeat_key=repeat_key(body),
    )


# --------------------------------------------------------------------------
# 文档
# --------------------------------------------------------------------------
def _count_marks(text):
    exclaim = text.count("！") + text.count("!")
    question = text.count("？") + text.count("?")
    ellipsis = text.count("…") + len(_ELLIPSIS_RE.findall(text))
    return exclaim, question, ellipsis


def _uppercase_ratio(tokens):
    ascii_words = [t for t in tokens if t.is_ascii and t.text.isalpha() and len(t.text) > 1]
    if not ascii_words:
        return 0.0
    upper = sum(1 for t in ascii_words if t.text.isupper())
    return upper / float(len(ascii_words))


def analyze_text(text, title=""):
    """分析整段歌词/文本，返回 MoodReport。"""
    # 繁体歌词先转简体：词典按简体建表，不转换会静默地一个词都命中不了
    text, traditional_chars = to_simplified(text)
    segments = split_segments(text)
    unique = []  # type: List[LineAnalysis]
    by_key = {}

    for body, term in segments:
        key = repeat_key(body)
        if not key:
            continue
        if key in by_key:
            by_key[key].repeats += 1
            continue
        line = analyze_line(body, term, index=len(unique))
        by_key[key] = line
        unique.append(line)

    lines = unique
    all_tokens = tokenize(text)
    emo_token_count = sum(1 for t in all_tokens if t.entry is not None and t.entry.kind == EMOTION)
    pronoun_count = sum(1 for t in all_tokens if t.entry is not None and t.entry.kind == PRONOUN)
    exclaim, question, ellipsis = _count_marks(text)
    text_stats = _text_stats(text, all_tokens, lines, traditional_chars)

    weights = [_repeat_weight(line) for line in lines]
    total_sal = sum(line.salience * w for line, w in zip(lines, weights))
    aff_total = sum(line.affective_salience * w for line, w in zip(lines, weights))

    if not lines or total_sal <= 0 or aff_total <= 0:
        return _empty_report(title, text, lines, all_tokens, exclaim, question, ellipsis, text_stats)

    valence = sum(line.valence * line.affective_salience * w for line, w in zip(lines, weights)) / aff_total
    mean_valence = valence
    # 只看均值会低估强烈情绪：把"情绪能量"（加权均方根）也纳入，
    # 符号仍由均值决定，因此正负混杂的作品不会被推到极端。
    energy = math.sqrt(
        sum(line.valence ** 2 * line.affective_salience * w for line, w in zip(lines, weights)) / aff_total
    )
    sign = 0.0 if abs(valence) < 1e-6 else (1.0 if valence > 0 else -1.0)
    valence = sign * (0.5 * abs(valence) + 0.5 * energy)
    arousal = sum(line.arousal * line.salience * w for line, w in zip(lines, weights)) / total_sal

    line_count = float(len(lines))
    arousal = _clamp(
        arousal
        + EXCLAIM_AROUSAL * min(exclaim / line_count, 1.0)
        + QUESTION_AROUSAL * min(question / line_count, 1.0)
        + UPPERCASE_AROUSAL * _uppercase_ratio(all_tokens)
        + ELLIPSIS_AROUSAL * min(ellipsis / line_count, 1.0) * 0.5,
        0.0,
        1.0,
    )

    density = total_sal / max(1.0, line_count)
    intensity = density / (density + 0.9)

    emotional_lines = [line for line in lines if line.has_emotion]
    coverage = len(emotional_lines) / line_count

    mean = mean_valence
    numerator = 0.0
    denominator = 0.0
    for line, w in zip(lines, weights):
        if line.affective_salience <= 0:
            continue
        weight = line.affective_salience * w
        numerator += weight * (line.valence - mean) ** 2
        denominator += weight
    std = math.sqrt(numerator / denominator) if denominator > 0 else 0.0
    consistency = math.exp(-std / 0.7)

    # 证据量因子：只命中一两个词时，即便前后一致也不该给出高置信度
    evidence_factor = 1.0 - math.exp(-aff_total / 4.0)
    confidence = _clamp(
        (0.12 + 0.45 * coverage + 0.43 * consistency)
        * (0.35 + 0.65 * intensity)
        * evidence_factor,
        0.05,
        0.97,
    )

    hints = {}
    for line in lines:
        for hit in line.hits:
            if hit.hint:
                hints[hit.hint] = hints.get(hit.hint, 0.0) + hit.salience * _repeat_weight(line)

    mixture = emotion.compose(valence, arousal, hints)
    dominant, tied, label_state = emotion.leading(mixture)
    description = emotion.describe(mixture)
    label_margin = round(emotion.label_margin(mixture), 4)
    polarities = _polarities(lines, weights, total_sal)
    evidence = _evidence(lines, weights)

    stats = {
        "chars": len(text),
        "lines": len(lines),
        "raw_lines": len(segments),
        "repeated_lines": sum(line.repeats - 1 for line in lines),
        "tokens": len(all_tokens),
        "emotion_words": emo_token_count,
        "distinct_emotion_words": len({hit.word for line in lines for hit in line.hits}),
        "density": round(density, 3),
        "coverage": round(coverage, 3),
        "consistency": round(consistency, 3),
        "pronoun_ratio": round(pronoun_count / float(len(all_tokens) or 1), 3),
        "traditional_chars": traditional_chars,
    }

    tags, tag_weights = emotion.tag_summary(
        valence, arousal, intensity, mixture, language=_language_tag(text_stats)
    )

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
        polarities=polarities,
        evidence=evidence,
        lines=lines,
        stats=stats,
        summary="",
        descriptors=descriptors.text_descriptors(text_stats),
        tag_weights=tag_weights,
        tag_groups=emotion.tag_groups(tags),
        label_state=label_state,
        label_margin=label_margin,
        label_confidence=round(emotion.label_confidence(mixture), 3),
        dimension_confidence={
            "valence": round(confidence, 3),
            # 唤醒度比极性更难从文字判断（语气、标点只能给旁证），统一打折
            "arousal": round(confidence * AROUSAL_CONFIDENCE_DISCOUNT, 3),
        },
        tied=tied,
    )
    report.summary = _summarize(report)
    return report


def _language_tag(text_stats):
    """歌词语言标签：只有实际出现汉字/英文词时才给。"""
    cjk = text_stats.get("cjk", 0)
    ascii_words = text_stats.get("ascii_words", 0)
    if cjk and ascii_words:
        return "中文"
    if cjk:
        return "中文"
    if ascii_words:
        return "英文"
    return None


def _repeat_weight(line):
    return min(float(line.repeats), REPEAT_WEIGHT_CAP)


def _text_stats(text, tokens, lines, traditional=0):
    """给描述层用的客观统计：人称、意象、篇幅、重复。与情绪打分无关。"""
    first = second = 0
    for token in tokens:
        entry = token.entry
        if entry is None or entry.kind != PRONOUN:
            continue
        word = token.text.lower()
        if word in descriptors.FIRST_PERSON:
            first += 1
        elif word in descriptors.SECOND_PERSON:
            second += 1

    imagery = {}
    for line in lines:
        for hit in line.hits:
            if hit.hint == "意象":
                imagery[hit.word] = imagery.get(hit.word, 0) + 1
    ordered = sorted(imagery.items(), key=lambda item: (-item[1], item[0]))

    return {
        "first_person": first,
        "second_person": second,
        "imagery": ordered,
        "lines": len(lines),
        "chars": sum(1 for ch in text if not ch.isspace()),
        "repeated_lines": sum(line.repeats - 1 for line in lines),
        "cjk": sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff"),
        "ascii_words": sum(1 for t in tokens if t.is_ascii and t.text.isalpha()),
        "traditional_chars": traditional,
    }


def _polarities(lines, weights, total_sal):
    pos = neg = 0.0
    for line, w in zip(lines, weights):
        for hit in line.hits:
            weighted = hit.salience * w
            if hit.valence > 0.05:
                pos += weighted
            elif hit.valence < -0.05:
                neg += weighted
    if total_sal <= 0:
        return {"positive": 0.0, "negative": 0.0, "neutral": 1.0}
    positive = pos / total_sal
    negative = neg / total_sal
    neutral = max(0.0, 1.0 - positive - negative)
    total = positive + negative + neutral
    return {
        "positive": round(positive / total, 4),
        "negative": round(negative / total, 4),
        "neutral": round(neutral / total, 4),
    }


def _evidence(lines, weights, limit=8):
    """按贡献绝对值排序的关键词证据（只统计有极性的词）。"""
    agg = {}
    for line, w in zip(lines, weights):
        for hit in line.hits:
            if abs(hit.valence) < VALENCE_EPS:
                continue
            item = agg.get(hit.word)
            if item is None:
                item = {
                    "word": hit.word,
                    "count": 0,
                    "score": 0.0,
                    "valence": hit.valence,
                    "context": "",
                }
                agg[hit.word] = item
            item["count"] += 1
            item["score"] += hit.valence * hit.salience * w
            if not item["context"]:
                item["context"] = line.text if len(line.text) <= 24 else line.text[:24] + "…"

    ordered = sorted(agg.values(), key=lambda item: abs(item["score"]), reverse=True)
    result = []
    for item in ordered[:limit]:
        result.append(
            {
                "word": item["word"],
                "count": item["count"],
                "score": round(item["score"], 3),
                "valence": round(item["valence"], 3),
                "context": item["context"],
            }
        )
    return result


def _summarize(report):
    """用一句自然语言概括结论，便于直接放进日志或界面。"""
    polarity = emotion.polarity_label(report.valence)
    level = emotion.arousal_label(report.arousal)
    parts = [
        "整体%s、%s唤醒" % (polarity, level),
        "以%s为主" % report.dominant if report.dominant != "未判定" else "情绪线索不足",
    ]
    if report.stats.get("consistency", 1.0) >= 0.6:
        parts.append("情绪基调统一")
    else:
        parts.append("情绪起伏明显")
    if report.stats.get("repeated_lines", 0) >= 2:
        parts.append("副歌反复强化同一情绪")
    if report.confidence < 0.4:
        parts.append("结论可信度偏低，建议补充更多歌词")
    return "，".join(parts) + "。"


def _empty_report(title, text, lines, all_tokens, exclaim, question, ellipsis, text_stats=None):
    line_count = max(1, len(lines))
    arousal = _clamp(
        0.10
        + EXCLAIM_AROUSAL * min(exclaim / float(line_count), 1.0)
        + QUESTION_AROUSAL * min(question / float(line_count), 1.0),
        0.0,
        0.4,
    )
    stats = {
        "chars": len(text),
        "lines": len(lines),
        "raw_lines": len(lines),
        "repeated_lines": 0,
        "tokens": len(all_tokens),
        "emotion_words": 0,
        "distinct_emotion_words": 0,
        "density": 0.0,
        "coverage": 0.0,
        "consistency": 0.0,
        "pronoun_ratio": 0.0,
        "traditional_chars": (text_stats or {}).get("traditional_chars", 0),
    }
    return MoodReport(
        title=title,
        valence=0.0,
        arousal=round(arousal, 4),
        intensity=0.0,
        confidence=0.08 if lines else 0.05,
        dominant="未判定",
        description="未判定",
        mixture=[],
        tags=["情绪信息不足"],
        polarities={"positive": 0.0, "negative": 0.0, "neutral": 1.0},
        evidence=[],
        lines=lines,
        stats=stats,
        summary="文本中没有命中情绪词，无法给出情绪判断。",
        descriptors=descriptors.text_descriptors(text_stats) if text_stats else [],
        tag_weights=[],
        label_state="undecided",
        label_margin=0.0,
        label_confidence=0.0,
        dimension_confidence={"valence": 0.05, "arousal": 0.05},
    )


def analyze_file(path, encoding="utf-8"):
    with open(path, "r", encoding=encoding) as fh:
        text = fh.read()
    import os

    return analyze_text(text, title=os.path.basename(path))


__all__ = [
    "Hit", "LineAnalysis", "MoodReport",
    "analyze_text", "analyze_line", "analyze_file",
]

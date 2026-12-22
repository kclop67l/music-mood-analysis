"""分词与断句。

中文没有空格，这里用"基于词典的最大正向匹配"切词；英文与数字用正则切分。
分词只服务于情绪打分，因此不需要覆盖全部语言现象：
未收录的字面量会作为 unknown token 丢弃，不影响后续规则。
"""

import re

from .lexicon import INDEX, MAX_WORD_LEN, lookup

# 句子边界：这些字符出现即切段，并作为标点特征保留
SPLIT_CHARS = set("。！？!?；;\n\r")

PUNCT_CHARS = set(
    "，。！？；：、…—～·（）【】《》〈〉「」『』“”‘’\"'()[]{}<>,.!?;:/-_*+=&%$#@~^|\\"
)

_ASCII_RUN = re.compile(r"[A-Za-z0-9]+(?:['\u2019][A-Za-z]+)*")


class Token(object):
    """分词结果。entry 为 None 表示词典未收录（普通字、英文词、标点）。"""

    __slots__ = ("text", "entry", "start", "end", "is_ascii")

    def __init__(self, text, entry, start, end, is_ascii=False):
        self.text = text
        self.entry = entry
        self.start = start
        self.end = end
        self.is_ascii = is_ascii

    @property
    def kind(self):
        return self.entry.kind if self.entry is not None else None

    def __repr__(self):
        return "Token(%r)" % (self.text,)


def tokenize(text):
    """把一段文本切成 Token 列表。

    匹配优先级：词典最长匹配 > 英文正则 > 标点 > 单字兜底。
    """
    tokens = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]

        if ch.isspace():
            i += 1
            continue

        m = _ASCII_RUN.match(text, i)
        if m:
            raw = m.group(0)
            word = raw.lower().replace("\u2019", "'")
            entry = lookup(word)
            tokens.append(Token(raw, entry, i, m.end(), True))
            i = m.end()
            continue

        if ch in PUNCT_CHARS:
            tokens.append(Token(ch, None, i, i + 1))
            i += 1
            continue

        matched = _longest_match(text, i)
        if matched is not None:
            entry = lookup(matched)
            tokens.append(Token(matched, entry, i, i + len(matched)))
            i += len(matched)
            continue

        tokens.append(Token(ch, None, i, i + 1))
        i += 1

    return tokens


def _longest_match(text, i):
    candidates = INDEX.get(text[i])
    if not candidates:
        return None
    limit = min(MAX_WORD_LEN, len(text) - i)
    for word in candidates:
        if len(word) > limit:
            continue
        if text.startswith(word, i):
            return word
    return None


def split_segments(text):
    """把文本切成 (句身, 句尾标点串) 的列表。

    歌词通常一行一句，因此换行也算句界；连续的终止符（如"！！！"）
    会被收集到同一个 terminator 串里，供唤醒度规则使用。
    """
    segments = []
    buf = []
    term = []

    def flush():
        body = "".join(buf)
        if body.strip():
            segments.append((body, "".join(term)))
        del buf[:]
        del term[:]

    for ch in text:
        if ch == "\n" or ch == "\r":
            flush()
        elif ch in SPLIT_CHARS:
            term.append(ch)
        else:
            if term:
                flush()
            buf.append(ch)
    flush()
    return segments


_REPEAT_KEY_STRIP = re.compile(r"[\W_]+", re.UNICODE)


def repeat_key(text):
    """生成用于识别重复句（副歌）的归一化键。"""
    return _REPEAT_KEY_STRIP.sub("", text.lower())


__all__ = ["Token", "tokenize", "split_segments", "repeat_key", "SPLIT_CHARS"]

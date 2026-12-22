"""WAV 解析。"""

import struct

from . import pcm
from .audio_errors import AudioError

PCM = 1
IEEE_FLOAT = 3
ALAW = 6
ULAW = 7
EXTENSIBLE = 0xFFFE

_KIND_BY_TAG = {
    PCM: "pcm",
    IEEE_FLOAT: "float",
    ALAW: "alaw",
    ULAW: "ulaw",
}


class WavFormatError(AudioError):
    """文件不是可分析的 WAV。"""


class WavSource(object):
    """解码后的音频：每声道一份样本序列 + 换算到 [-1, 1] 的系数。"""

    __slots__ = ("channels", "rate", "bits", "format_tag", "scale", "offset",
                 "duration", "container", "codec")

    def __init__(self, channels, rate, bits, format_tag, scale, offset, duration,
                 container="WAV", codec=None):
        self.channels = channels
        self.rate = rate
        self.bits = bits
        self.format_tag = format_tag
        self.scale = scale
        self.offset = offset
        self.duration = duration
        self.container = container
        self.codec = codec or _codec_label(format_tag, bits)

    @property
    def sample_width(self):
        return self.bits

    def __repr__(self):
        return "WavSource(%s, rate=%d, bits=%d, channels=%d, duration=%.2fs)" % (
            self.codec, self.rate, self.bits, len(self.channels), self.duration,
        )


def _codec_label(format_tag, bits):
    if format_tag == ULAW:
        return "µ-law 8 bit"
    if format_tag == ALAW:
        return "A-law 8 bit"
    if format_tag == IEEE_FLOAT:
        return "IEEE float %d bit" % bits
    return "PCM %d bit" % bits


def parse_wav(data):
    if len(data) < 44 or data[0:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise WavFormatError("不是合法的 WAV 文件（缺少 RIFF/WAVE 头）")

    fmt = None
    payload = None
    pos = 12
    while pos + 8 <= len(data):
        chunk_id = data[pos:pos + 4]
        size = struct.unpack("<I", data[pos + 4:pos + 8])[0]
        body = data[pos + 8:pos + 8 + size]
        if chunk_id == b"fmt ":
            fmt = _parse_fmt(body)
        elif chunk_id == b"data":
            payload = body
            if fmt is not None:
                break
        if size == 0:
            break
        pos += 8 + size + (size & 1)  # chunk 按偶数字节对齐

    if fmt is None:
        raise WavFormatError("WAV 缺少 fmt 块")
    if payload is None:
        raise WavFormatError("WAV 缺少 data 块")
    return _to_source(fmt, payload)


def _parse_fmt(body):
    if len(body) < 16:
        raise WavFormatError("fmt 块长度不足")
    format_tag, channels, rate, _byte_rate, block_align, bits = struct.unpack("<HHIIHH", body[:16])
    if format_tag == EXTENSIBLE and len(body) >= 40:
        # WAVE_FORMAT_EXTENSIBLE：真正的格式在子格式 GUID 的头 2 个字节
        format_tag = struct.unpack("<H", body[24:26])[0]
    if channels <= 0 or rate <= 0 or bits <= 0:
        raise WavFormatError("fmt 块参数非法")
    if block_align <= 0:
        block_align = channels * ((bits + 7) // 8)
    return {
        "format_tag": format_tag,
        "channels": channels,
        "rate": rate,
        "bits": bits,
        "block_align": block_align,
    }


def _to_source(fmt, payload):
    channels = fmt["channels"]
    bits = fmt["bits"]
    format_tag = fmt["format_tag"]
    block = fmt["block_align"]

    kind = _KIND_BY_TAG.get(format_tag)
    if kind is None:
        raise WavFormatError(
            "不支持的 WAV 编码（format=%d）。请转成 PCM WAV，或本机装一个 ffmpeg 让程序自动转码"
            % format_tag
        )

    usable = len(payload) - (len(payload) % block)
    payload = payload[:usable]
    total = usable // block
    if total <= 0:
        raise WavFormatError("WAV 没有采样数据")

    sample_bytes = block // channels
    try:
        values, scale, offset = pcm.to_values(
            payload, bits=sample_bytes * 8, kind="unsigned8" if (kind == "pcm" and sample_bytes == 1) else kind,
            endian="little",
        )
    except ValueError as exc:
        raise WavFormatError(str(exc))

    per_channel = [values[index::channels] for index in range(channels)]
    duration = total / float(fmt["rate"])
    return WavSource(
        channels=per_channel,
        rate=fmt["rate"],
        bits=bits,
        format_tag=format_tag,
        scale=scale,
        offset=offset,
        duration=duration,
        container="WAV",
        codec=_codec_label(format_tag, bits),
    )

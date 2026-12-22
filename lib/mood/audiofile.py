"""音频容器识别与解码分派。"""

import os
import shutil
import struct
import tempfile

from . import pcm
from .audio_errors import AudioError, UnsupportedFormat
from .transcode import find_decoder, transcode
from .wavfile import WavFormatError, WavSource, parse_wav

# 裸 PCM 的常见布局：命令行 --raw-format 的取值
RAW_FORMATS = {
    "s16le": {"bits": 16, "kind": "pcm", "endian": "little"},
    "s16be": {"bits": 16, "kind": "pcm", "endian": "big"},
    "s24le": {"bits": 24, "kind": "pcm", "endian": "little"},
    "s32le": {"bits": 32, "kind": "pcm", "endian": "little"},
    "u8": {"bits": 8, "kind": pcm.UNSIGNED8, "endian": "little"},
    "s8": {"bits": 8, "kind": pcm.SIGNED8, "endian": "little"},
    "f32le": {"bits": 32, "kind": "float", "endian": "little"},
    "f32be": {"bits": 32, "kind": "float", "endian": "big"},
    "f64le": {"bits": 64, "kind": "float", "endian": "little"},
}

AUDIO_EXTENSIONS = (
    ".wav", ".wave", ".aif", ".aiff", ".aifc", ".au", ".snd",
    ".mp3", ".flac", ".m4a", ".m4b", ".mp4", ".aac", ".ogg", ".oga",
    ".opus", ".wma", ".wv", ".amr", ".ac3", ".mp2", ".ape", ".pcm", ".raw",
)

RAW_EXTENSIONS = (".pcm", ".raw", ".s16le", ".s16be", ".f32le")

_MAGIC = (
    # (主标识, 主标识偏移, 附加标识, 附加标识偏移, 容器名)
    (b"RIFF", 0, b"WAVE", 8, "WAV"),
    (b"FORM", 0, b"AIFF", 8, "AIFF"),
    (b"FORM", 0, b"AIFC", 8, "AIFF"),
    (b".snd", 0, None, 0, "AU"),
    (b"fLaC", 0, None, 0, "FLAC"),
    (b"OggS", 0, None, 0, "OGG"),
    (b"ID3", 0, None, 0, "MP3"),
)

NATIVE_CONTAINERS = ("WAV", "AIFF", "AU")


def detect(path):
    """按文件头判断容器，返回 "WAV"/"AIFF"/"AU"/"MP3"/"FLAC"/"OGG"/"MP4"，认不出返回 None。"""
    try:
        with open(path, "rb") as handle:
            head = handle.read(32)
    except OSError:
        return None
    if len(head) < 4:
        return None
    for magic, magic_at, tail, tail_at, name in _MAGIC:
        if head[magic_at:magic_at + len(magic)] != magic:
            continue
        if tail is not None and head[tail_at:tail_at + len(tail)] != tail:
            continue
        return name
    if head[4:8] == b"ftyp":
        return "MP4"
    if head[0] == 0xFF and (head[1] & 0xE0) == 0xE0:
        return "MP3"
    return None


def parse_raw_spec(name, rate=44100, channels=1):
    """把 --raw-format 之类的参数整理成 pcm.to_values 需要的描述。"""
    key = (name or "").lower()
    if key not in RAW_FORMATS:
        raise AudioError(
            "不认识的裸 PCM 格式：%s（可选：%s）" % (name, "、".join(sorted(RAW_FORMATS)))
        )
    if rate <= 0 or channels <= 0:
        raise AudioError("裸 PCM 的采样率与声道数必须为正数")
    spec = dict(RAW_FORMATS[key])
    spec["rate"] = int(rate)
    spec["channels"] = int(channels)
    spec["format"] = key
    return spec


def _read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def read_audio(path, raw=None, decoder=None, allow_transcode=True):
    """读任意支持格式的音频，返回 WavSource。"""
    if raw is not None:
        return parse_raw(path, raw)

    container = detect(path)
    if container == "WAV":
        return parse_wav(_read_bytes(path))
    if container == "AIFF":
        return parse_aiff(_read_bytes(path))
    if container == "AU":
        return parse_au(_read_bytes(path))
    if container is None and os.path.splitext(path)[1].lower() in RAW_EXTENSIONS:
        raise AudioError(
            "%s 看起来是裸 PCM，请用 --raw-format 指定采样格式（例如 --raw-format s16le --raw-rate 44100）"
            % os.path.basename(path)
        )

    if not allow_transcode:
        raise UnsupportedFormat(
            "%s 需要外部解码器，但已经用 --no-transcode 关闭了转码"
            % os.path.basename(path)
        )
    chosen = find_decoder(decoder)
    if chosen is None:
        raise UnsupportedFormat(_missing_decoder_hint(path, container))
    return _transcoded(path, chosen, container)


def _missing_decoder_hint(path, container):
    name = os.path.basename(path)
    kind = "（识别为 %s）" % container if container else ""
    return (
        "无法解码 %s%s：本机没有找到 ffmpeg。安装 ffmpeg 后本程序会自动转码，"
        "或用 --decoder 指定 ffmpeg 路径；也可以先手动转成 WAV："
        "ffmpeg -i \"%s\" \"out.wav\"" % (name, kind, name)
    )


def _transcoded(path, decoder, container):
    workdir = tempfile.mkdtemp(prefix="mood-decode-")
    try:
        target = os.path.join(workdir, "decoded.wav")
        transcode(decoder, path, target)
        src = parse_wav(_read_bytes(target))
        label = container or os.path.splitext(path)[1].lstrip(".").upper() or "未知格式"
        src.container = "转码 WAV"
        src.codec = "%s（原格式 %s）" % (src.codec, label)
        return src
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


# --------------------------------------------------------------------------
# AIFF / AIFC
# --------------------------------------------------------------------------
def _parse_extended(raw):
    """AIFF 用 80 bit 扩展精度浮点存采样率。"""
    if len(raw) < 10:
        raise WavFormatError("AIFF 采样率字段不完整")
    exponent = ((raw[0] & 0x7F) << 8) | raw[1]
    mantissa = int.from_bytes(raw[2:10], "big")
    if exponent == 0 and mantissa == 0:
        return 0.0
    value = mantissa * (2.0 ** (exponent - 16383 - 63))
    return -value if raw[0] & 0x80 else value


_AIFC_KINDS = {
    "NONE": ("pcm", "big", "PCM"),
    "sowt": ("pcm", "little", "PCM"),
    "twos": ("pcm", "big", "PCM"),
    "fl32": ("float", "big", "IEEE float"),
    "FL32": ("float", "big", "IEEE float"),
    "fl64": ("float", "big", "IEEE float"),
    "FL64": ("float", "big", "IEEE float"),
    "ulaw": ("ulaw", "big", "µ-law"),
    "ULAW": ("ulaw", "big", "µ-law"),
    "alaw": ("alaw", "big", "A-law"),
    "ALAW": ("alaw", "big", "A-law"),
}


def parse_aiff(data):
    if len(data) < 12 or data[0:4] != b"FORM" or data[8:12] not in (b"AIFF", b"AIFC"):
        raise WavFormatError("不是合法的 AIFF 文件（缺少 FORM/AIFF 头）")

    comm = None
    ssnd = None
    pos = 12
    while pos + 8 <= len(data):
        chunk_id = data[pos:pos + 4]
        size = struct.unpack(">I", data[pos + 4:pos + 8])[0]
        body = data[pos + 8:pos + 8 + size]
        if chunk_id == b"COMM":
            comm = body
        elif chunk_id == b"SSND":
            ssnd = body
        pos += 8 + size + (size & 1)

    if comm is None or len(comm) < 18:
        raise WavFormatError("AIFF 缺少 COMM 块")
    if ssnd is None:
        raise WavFormatError("AIFF 缺少 SSND 块")

    channels, frames, bits = struct.unpack(">hIh", comm[:8])
    rate = int(round(_parse_extended(comm[8:18])))
    if channels <= 0 or rate <= 0:
        raise WavFormatError("AIFF 的 COMM 参数非法")

    compression = "NONE"
    if len(comm) >= 22:
        compression = comm[18:22].decode("latin-1")
    mapping = _AIFC_KINDS.get(compression)
    if mapping is None:
        raise WavFormatError(
            "不支持的 AIFC 压缩类型：%s（请转成 WAV，或让程序用 ffmpeg 转码）" % compression
        )
    kind, endian, label = mapping

    offset, _block = struct.unpack(">II", ssnd[:8])
    payload = ssnd[8 + offset:]
    sample_bytes = max(1, bits // 8)
    block = channels * sample_bytes
    payload = payload[: len(payload) - (len(payload) % block)]

    values, scale, offset_scale = pcm.to_values(
        payload,
        bits=bits,
        kind=pcm.SIGNED8 if (kind == "pcm" and bits == 8) else kind,
        endian=endian,
    )
    per_channel = [values[index::channels] for index in range(channels)]
    return WavSource(
        channels=per_channel,
        rate=rate,
        bits=bits,
        format_tag=0,
        scale=scale,
        offset=offset_scale,
        duration=frames / float(rate) if frames else len(per_channel[0]) / float(rate),
        container="AIFF" if data[8:12] == b"AIFF" else "AIFC",
        codec="%s %d bit" % (label, bits),
    )


# --------------------------------------------------------------------------
# AU / SND
# --------------------------------------------------------------------------
_AU_KINDS = {
    1: ("ulaw", 8, "µ-law", "big"),
    2: ("pcm", 8, "PCM", "big"),
    3: ("pcm", 16, "PCM", "big"),
    4: ("pcm", 24, "PCM", "big"),
    5: ("pcm", 32, "PCM", "big"),
    6: ("float", 32, "IEEE float", "big"),
    7: ("float", 64, "IEEE float", "big"),
    27: ("alaw", 8, "A-law", "big"),
}


def parse_au(data):
    if len(data) < 24 or data[:4] != b".snd":
        raise WavFormatError("不是合法的 AU 文件（缺少 .snd 头）")
    _magic, offset, size, encoding, rate, channels = struct.unpack(">4sIIIII", data[:24])
    mapping = _AU_KINDS.get(encoding)
    if mapping is None:
        raise WavFormatError("不支持的 AU 编码：%d" % encoding)
    kind, bits, label, endian = mapping

    payload = data[offset:] if size in (0, 0xFFFFFFFF) else data[offset:offset + size]
    sample_bytes = max(1, bits // 8)
    block = channels * sample_bytes
    payload = payload[: len(payload) - (len(payload) % block)]

    values, scale, offset_scale = pcm.to_values(
        payload, bits=bits, kind=pcm.SIGNED8 if (kind == "pcm" and bits == 8) else kind, endian=endian
    )
    per_channel = [values[index::channels] for index in range(channels)]
    return WavSource(
        channels=per_channel,
        rate=rate,
        bits=bits,
        format_tag=0,
        scale=scale,
        offset=offset_scale,
        duration=len(per_channel[0]) / float(rate),
        container="AU",
        codec="%s %d bit" % (label, bits),
    )


# --------------------------------------------------------------------------
# 裸 PCM
# --------------------------------------------------------------------------
def parse_raw(path, spec):
    data = _read_bytes(path)
    channels = spec["channels"]
    bits = spec["bits"]
    kind = spec["kind"]
    endian = spec["endian"]

    sample_bytes = max(1, bits // 8)
    block = channels * sample_bytes
    data = data[: len(data) - (len(data) % block)]
    if not data:
        raise AudioError("裸 PCM 数据为空或长度不足一个采样点")

    values, scale, offset = pcm.to_values(data, bits=bits, kind=kind, endian=endian)
    per_channel = [values[index::channels] for index in range(channels)]
    return WavSource(
        channels=per_channel,
        rate=spec["rate"],
        bits=bits,
        format_tag=0,
        scale=scale,
        offset=offset,
        duration=len(per_channel[0]) / float(spec["rate"]),
        container="RAW",
        codec="PCM %d bit %s" % (bits, "大端" if endian == "big" else "小端"),
    )


__all__ = [
    "detect", "read_audio", "parse_aiff", "parse_au", "parse_raw", "parse_raw_spec",
    "RAW_FORMATS", "AUDIO_EXTENSIONS", "NATIVE_CONTAINERS", "WavSource",
]

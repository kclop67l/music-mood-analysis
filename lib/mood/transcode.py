"""外部解码器转码桥。"""

import os
import shutil
import subprocess

from .audio_errors import DecoderError

# 转码目标：单声道 22.05 kHz
TARGET_RATE = 22050
DEFAULT_TIMEOUT = 180

_CANDIDATES = ("ffmpeg", "avconv")


class Decoder(object):
    """一个可用的外部解码器。"""

    __slots__ = ("name", "argv")

    def __init__(self, name, argv):
        self.name = name
        self.argv = list(argv)

    def __repr__(self):
        return "Decoder(%s)" % self.name


def find_decoder(explicit=None):
    """返回显式解码器或 PATH 中的 ffmpeg/avconv。"""
    if isinstance(explicit, Decoder):
        return explicit
    if explicit:
        path = explicit if os.path.isfile(explicit) else shutil.which(explicit)
        if not path:
            raise DecoderError("找不到指定的解码器：%s" % explicit)
        return Decoder(os.path.basename(path), [path])
    for name in _CANDIDATES:
        path = shutil.which(name)
        if path:
            return Decoder(name, [path])
    return None


def transcode_args(decoder, source, target, rate=TARGET_RATE):
    """拼 ffmpeg/avconv 的参数：绝对路径、无 shell、输出单声道 WAV。"""
    return list(decoder.argv) + [
        "-nostdin",
        "-hide_banner",
        "-loglevel", "error",
        "-y",
        "-i", os.path.abspath(source),
        "-ar", str(int(rate)),
        "-ac", "1",
        "-f", "wav",
        os.path.abspath(target),
    ]


def transcode(decoder, source, target, timeout=DEFAULT_TIMEOUT):
    """把 source 解码成 target（WAV/PCM）。失败时抛 DecoderError。"""
    args = transcode_args(decoder, source, target)
    try:
        result = subprocess.run(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise DecoderError("%s 转码超时（%d 秒）：%s" % (decoder.name, timeout, os.path.basename(source)))
    except OSError as exc:
        raise DecoderError("调用 %s 失败：%s" % (decoder.name, exc))

    if result.returncode != 0 or not os.path.isfile(target) or os.path.getsize(target) < 44:
        detail = (result.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        reason = detail[-1] if detail else "退出码 %d" % result.returncode
        raise DecoderError("%s 无法解码 %s：%s" % (decoder.name, os.path.basename(source), reason))
    return target


__all__ = ["Decoder", "find_decoder", "transcode", "transcode_args", "TARGET_RATE"]

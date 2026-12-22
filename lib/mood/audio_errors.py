"""音频异常，均派生自 ValueError。"""


class AudioError(ValueError):
    """音频无法读取或解码。"""


class UnsupportedFormat(AudioError):
    """容器或编码不受支持，且没有可用的外部解码器。"""


class DecoderError(AudioError):
    """调用外部解码器失败。"""

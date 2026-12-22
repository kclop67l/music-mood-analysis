"""PCM 样本解码。"""

import array
import sys


def _build_ulaw_table():
    """G.711 µ-law → 线性 16 bit。"""
    table = []
    for code in range(256):
        value = ~code & 0xFF
        magnitude = ((value & 0x0F) << 3) + 0x84
        magnitude <<= (value & 0x70) >> 4
        table.append(0x84 - magnitude if (value & 0x80) else magnitude - 0x84)
    return tuple(table)


def _build_alaw_table():
    """G.711 A-law → 线性 16 bit。"""
    table = []
    for code in range(256):
        value = code ^ 0x55
        magnitude = (value & 0x0F) << 4
        segment = (value & 0x70) >> 4
        if segment == 0:
            magnitude += 8
        elif segment == 1:
            magnitude += 0x108
        else:
            magnitude = (magnitude + 0x108) << (segment - 1)
        table.append(magnitude if (value & 0x80) else -magnitude)
    return tuple(table)


ULAW_TABLE = _build_ulaw_table()
ALAW_TABLE = _build_alaw_table()

# 8 bit 在 WAV 里是无符号的，在 AU/RAW 里可能是有符号的
UNSIGNED8 = "unsigned8"
SIGNED8 = "signed8"


def decode_ulaw(payload):
    table = ULAW_TABLE
    return [table[code] for code in payload]


def decode_alaw(payload):
    table = ALAW_TABLE
    return [table[code] for code in payload]


def _array_from(payload, typecode, itemsize, endian):
    data = array.array(typecode)
    if data.itemsize != itemsize:
        raise ValueError("本平台 array('%s') 不是 %d 字节" % (typecode, itemsize))
    data.frombytes(payload[: len(payload) - (len(payload) % itemsize)])
    if endian != sys.byteorder:
        data.byteswap()
    return data


def _decode_24(payload, endian):
    samples = []
    for index in range(0, len(payload) - 2, 3):
        raw = payload[index] | (payload[index + 1] << 8) | (payload[index + 2] << 16)
        if raw & 0x800000:
            raw -= 1 << 24
        samples.append(raw)
    if endian == "big":
        samples = [_swap24(value) for value in samples]
    return samples


def _swap24(value):
    return ((value & 0xFF) << 16) | (value & 0xFF00) | ((value >> 16) & 0xFF)


def to_values(payload, bits, kind="pcm", endian="little"):
    """解码样本为 (values, scale, offset)。"""
    if kind == "ulaw":
        return decode_ulaw(payload), 1.0 / 32768.0, 0.0
    if kind == "alaw":
        return decode_alaw(payload), 1.0 / 32768.0, 0.0

    if kind == "float":
        if bits == 32:
            return _array_from(payload, "f", 4, endian), 1.0, 0.0
        if bits == 64:
            return _array_from(payload, "d", 8, endian), 1.0, 0.0
        raise ValueError("不支持的浮点位深：%d bit" % bits)

    if bits == 8:
        values = _array_from(payload, "B" if kind == UNSIGNED8 else "b", 1, endian)
        if kind == UNSIGNED8:
            return values, 1.0 / 128.0, -1.0
        return values, 1.0 / 128.0, 0.0
    if bits == 16:
        return _array_from(payload, "h", 2, endian), 1.0 / 32768.0, 0.0
    if bits == 24:
        return _decode_24(payload, endian), 1.0 / 8388608.0, 0.0
    if bits == 32:
        return _array_from(payload, "i", 4, endian), 1.0 / 2147483648.0, 0.0
    raise ValueError("不支持的位深：%d bit" % bits)


__all__ = ["to_values", "decode_ulaw", "decode_alaw", "ULAW_TABLE", "ALAW_TABLE",
           "UNSIGNED8", "SIGNED8"]

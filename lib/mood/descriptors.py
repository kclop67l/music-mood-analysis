"""描述特征层：声学属性、能量、质地与分段摘要。"""

# 各维度的分档：左侧是上界（None 表示兜底），右侧是标签
# 2.54.0：按 313 首语料频谱质心的 p5 / p25 / p75 / p95 重新标定
BRIGHTNESS_BANDS = ((475.0, "暗淡"), (565.0, "偏暗"), (705.0, "均衡"),
                    (785.0, "偏亮"), (None, "明亮"))
TEXTURE_BANDS = ((600.0, "干净"), (1100.0, "略有颗粒"), (None, "颗粒明显"))
LOW_BANDS = ((0.15, "偏薄"), (0.35, "均衡"), (None, "厚重"))
GROOVE_BANDS = ((0.15, "自由节奏"), (0.45, "律动较弱"), (None, "律动稳定"))
TEMPO_BANDS = ((60.0, "极慢"), (80.0, "慢"), (100.0, "中慢"), (120.0, "中速"),
               (140.0, "快"), (170.0, "很快"), (None, "极快"))
TONAL_BANDS = ((0.15, "调性模糊"), (0.40, "调性中等"), (None, "调性明确"))
# 动态分档：整曲用 1 秒窗 RMS，段落用 15.6 ms 帧
TRACK_DYNAMIC_BANDS = ((8.0, "动态窄"), (14.0, "动态中等"), (None, "动态宽"))
SECTION_DYNAMIC_BANDS = ((8.0, "段内窄"), (14.0, "段内中等"), (None, "段内宽"))
LOUDNESS_BANDS = ((-30.0, "很轻"), (-20.0, "偏轻"), (-12.0, "适中"), (None, "偏响"))
TENSION_BANDS = ((0.30, "松弛"), (0.55, "平稳"), (0.78, "紧绷"), (None, "急促"))
# 频谱平坦度分档
FLATNESS_BANDS = ((0.08, "频谱集中"), (0.20, "频谱较集中"), (0.35, "频谱偏平"),
                  (0.50, "频谱平坦"), (None, "频谱很平"))
# 谐波性分档：谱峰功率占比（20~2000 Hz）
HARMONIC_BANDS = ((0.34, "谐波稀疏"), (0.40, "谐波偏少"), (0.45, "谐波适中"),
                  (0.50, "谐波清晰"), (None, "谐波丰富"))
# 物理层分档（按校准语料分位）
PEAK_DENSITY_BANDS = ((30.0, "谱峰稀疏"), (60.0, "谱峰中等"), (120.0, "谱峰较密"), (None, "谱峰密集"))
CHROMA_SPREAD_BANDS = ((0.92, "音级集中"), (0.97, "音级较集中"), (0.99, "音级较分散"), (None, "音级分散"))
QUIET_FLATNESS_BANDS = ((0.30, "安静处干净"), (0.50, "安静处偏平"), (None, "安静处平坦"))
CLIPPING_BANDS = ((0.00005, "无削波"), (0.0005, "轻微削波"), (None, "明显削波"))
PEAK_BANDS = ((-6.0, "余量充足"), (-0.5, "接近满幅"), (None, "贴顶"))
DC_BANDS = ((0.005, "正常"), (0.02, "有偏移"), (None, "偏移明显"))
SILENCE_BANDS = ((0.05, "几乎无静音"), (0.30, "有静音段"), (None, "静音段较多"))
ATTACK_BANDS = ((25.0, "硬起音"), (80.0, "中性起音"), (150.0, "软起音"), (None, "无明显起音"))
ENERGY_BANDS = ((0.2, "很低"), (0.4, "偏低"), (0.6, "中等"), (0.8, "偏高"), (None, "很高"))

# 细分标签（texture）：每个维度里"不带信息量"的中间档，不参与限定语遴选
TEXTURE_NEUTRAL = {
    ("音色", "亮度"): "均衡",
    ("音色", "颗粒"): "略有颗粒",
    ("音色", "低频"): "均衡",
    ("节奏", "律动"): "律动较弱",
    ("节奏", "速度档"): "中速",
    ("动态", "起伏"): ("中等起伏", "动态中等", "段内中等"),
    ("动态", "响度档"): "适中",
    ("动态", "走向"): "平稳",
    ("质感", "紧张度"): "平稳",
    ("音色", "谐波性"): "谐波适中",
    ("音色", "起音"): "中性起音",
    ("能量", "能量"): "中等",
}

# 调性已经由情绪层的"调式"线索承担，再进限定语只会重复；
# 频谱 / 信号两组物理描述只进报告与详情，不抢"质地标签"的三个名额
TEXTURE_EXCLUDE = (
    ("和声", "调性"),
    ("频谱", "频谱平坦度"), ("频谱", "谱峰密度"), ("频谱", "音级分散"), ("频谱", "安静帧平坦度"),
    ("信号", "削波"), ("信号", "峰值"), ("信号", "直流偏移"), ("信号", "静音比例"),
    ("信号", "声道"),
)

def _pick(value, bands):
    for limit, label in bands:
        if limit is None or value < limit:
            return label
    return bands[-1][1]


def dynamic_value(features, scope="track"):
    """整曲用宏观动态（1 秒窗），段落用段内电平跨度（帧级）。"""
    if scope == "section":
        return features.frame_dynamic_db
    return features.dynamic_db


def dynamic_label(value, scope="track"):
    bands = SECTION_DYNAMIC_BANDS if scope == "section" else TRACK_DYNAMIC_BANDS
    return _pick(value, bands)


def _band_position(value, bands):
    """在所属档位里的大致位置，0~1，仅用于展示排序。"""
    low = 0.0
    for limit, label in bands:
        if limit is None or value < limit:
            high = limit if limit is not None else low * 2.0 + 1.0
            if high <= low:
                return 0.5
            return max(0.0, min(1.0, (value - low) / (high - low)))
        low = limit
    return 0.5


def _item(source, group, name, value, detail, strength):
    return {
        "source": source,
        "group": group,
        "name": name,
        "value": value,
        "detail": detail,
        "strength": round(max(0.0, min(1.0, strength)), 3),
    }


def tension(features):
    """返回紧张度（0~1，仅描述层使用）。"""
    # 归一化锚点复用 audio_mood，避免两处各写一套区间
    from .audio_mood import normalized

    cue = normalized(features)
    return round(
        0.40 * cue["zcr"] + 0.30 * cue["flux"] + 0.18 * cue["onset"] + 0.12 * cue["tempo"],
        3,
    )


# 能量：物理/感知强度。响度占大头，起音密度给"密"，低频占比给"重"。
ENERGY_WEIGHTS = (("loud", 0.40), ("onset", 0.30), ("low", 0.30))


def energy(features):
    """返回能量（0~1，仅描述层使用）。"""
    from .audio_mood import normalized

    cue = normalized(features)
    return round(sum(weight * cue[name] for name, weight in ENERGY_WEIGHTS), 3)


def energy_label(value):
    """能量分档：很低 / 偏低 / 中等 / 偏高 / 很高。"""
    return _pick(value, ENERGY_BANDS)


def _attack_hardness(features):
    """起音硬度 0~1：0 = 没有明确击点（持续音），1 = 极硬的瞬态。"""
    if getattr(features, "attack_ms", 0.0) <= 0:
        return 0.0
    return round(1.0 - min(1.0, features.attack_ms / 150.0), 3)


def _attack_label(features):
    if getattr(features, "attack_ms", 0.0) <= 0:
        return "无明显起音"
    return _pick(features.attack_ms, ATTACK_BANDS)


# 走向词只描述响度包络，不描述段落角色
TREND_RISE = "响度持续上升"
TREND_FALL = "响度持续下降"


def _is_rise(features):
    """有没有一段够长、够陡的连续爬升（≥8 秒且 ≥6 dB）。"""
    from .audio_features import RISE_MIN_GAIN_DB, RISE_MIN_SECONDS

    return (getattr(features, "rise_seconds", 0.0) >= RISE_MIN_SECONDS
            and getattr(features, "rise_gain_db", 0.0) >= RISE_MIN_GAIN_DB)


def _trend_label(features):
    """动态走向：先看有没有持续爬升，再看整体斜率。"""
    if _is_rise(features):
        return TREND_RISE
    slope = getattr(features, "trend_slope", 0.0)
    if slope <= -0.15:
        return TREND_FALL
    if abs(slope) < 0.12:
        return "平稳"
    return "起伏"


def trend_strength(features):
    """走向强度 0~1：爬升段给增益强度，其余按整体斜率的绝对值。"""
    if _is_rise(features):
        return getattr(features, "rise_strength", 0.0)
    return min(1.0, abs(getattr(features, "trend_slope", 0.0)) / 0.4)


def _trend_detail(features):
    seconds = getattr(features, "rise_seconds", 0.0)
    gain = getattr(features, "rise_gain_db", 0.0)
    if _is_rise(features):
        return "响度最长连续上升 %.1f 秒 / %+.1f dB（自 %.1f 秒起）" % (
            seconds, gain, getattr(features, "rise_start", 0.0))
    return "响度整体斜率 %+.2f dB/秒" % getattr(features, "trend_slope", 0.0)


TIMBRE_AXES = ("明亮度", "谐波性", "颗粒", "起音", "低频", "能量")

# 坐标轴与描述层分档共用同一组阈值：轴上一个档位对应 1/N 的区间，
# 这样"速写"和"描述特征"不会出现"均衡"与"偏暗"互相打架的情况。
AXIS_POINTS = {
    "明亮度": (250.0, 475.0, 565.0, 705.0, 785.0, 950.0),
    "颗粒": (150.0, 600.0, 1100.0, 2200.0),
    "低频": (0.0, 0.15, 0.35, 0.55),
    "谐波性": (0.31, 0.40, 0.445, 0.485, 0.54),   # 谱峰功率占比（2.41.0 重做；语料 p1/p25/p50/p75/p95）
    "起音": (0.0, 25.0, 80.0, 150.0, 300.0),
    # 能量本身已经是 0~1，等距锚点让它原样通过（每个档位刚好 0.2）
    "能量": (0.0, 0.2, 0.4, 0.6, 0.8, 1.0),
}


def _axis(value, points):
    """按分档边界做分段线性映射，返回 0~1；每档占 1/(n-1)。"""
    if len(points) < 2:
        return 0.0
    if value <= points[0]:
        return 0.0
    if value >= points[-1]:
        return 1.0
    steps = len(points) - 1
    for index in range(steps):
        left, right = points[index], points[index + 1]
        if value <= right:
            width = right - left
            inner = 0.0 if width <= 0 else (value - left) / width
            return min(1.0, (index + inner) / steps)
    return 1.0


def timbre_axes(features):
    """六条可测的音色坐标（0~1），给 viewer 画小条形图，也是速写的输入。"""
    if getattr(features, "is_silent", False) or features.windows < 1:
        return {}
    attack = 0.0
    if getattr(features, "attack_ms", 0.0) > 0:
        # 起音越快，"硬度"越高
        attack = round(1.0 - _axis(features.attack_ms, AXIS_POINTS["起音"]), 3)
    return {
        "明亮度": round(_axis(features.centroid_hz, AXIS_POINTS["明亮度"]), 3),
        "谐波性": round(_axis(getattr(features, "harmonicity", 0.0), AXIS_POINTS["谐波性"]), 3),
        "颗粒": round(_axis(features.zcr, AXIS_POINTS["颗粒"]), 3),
        "起音": attack,
        "低频": round(_axis(features.low_ratio, AXIS_POINTS["低频"]), 3),
        "能量": round(_axis(energy(features), AXIS_POINTS["能量"]), 3),
    }


def timbre_summary(axes):
    """返回音色速写（最多 3 个分句）。"""
    if not axes:
        return ""
    order = {name: index for index, name in enumerate(TIMBRE_AXES)}
    offers = []

    def offer(family, name, clause):
        value = axes.get(name)
        if value is None:
            return
        offers.append({
            "family": family,
            "order": order[name],
            "score": abs(value - 0.5),
            "clause": clause,
        })

    brightness = axes.get("明亮度")
    if brightness is not None:
        if brightness < 0.4:
            offer("color", "明亮度", "音色偏暗")
        elif brightness > 0.6:
            offer("color", "明亮度", "音色明亮")

    harmonic = axes.get("谐波性")
    if harmonic is not None:
        if harmonic < 0.25:
            offer("grain", "谐波性", "谐波结构弱")
        elif harmonic > 0.75:
            offer("grain", "谐波性", "音高清晰")

    grain = axes.get("颗粒")
    if grain is not None:
        if grain > 0.67:
            offer("grain", "颗粒", "颗粒明显")
        elif grain < 0.33:
            offer("grain", "颗粒", "颗粒干净")

    attack = axes.get("起音")
    if attack is not None:
        if attack < 0.25:
            offer("attack", "起音", "起音不明显")
        elif attack < 0.50:
            offer("attack", "起音", "起音柔和")
        elif attack > 0.75:
            offer("attack", "起音", "起音硬朗")

    low = axes.get("低频")
    if low is not None:
        if low > 0.67:
            offer("low", "低频", "低频厚重")
        elif low < 0.33:
            offer("low", "低频", "低频偏薄")

    energy_value = axes.get("能量")
    if energy_value is not None:
        if energy_value < 0.35:
            offer("energy", "能量", "能量低")
        elif energy_value > 0.65:
            offer("energy", "能量", "能量高")

    chosen = []
    used = set()
    for item in sorted(offers, key=lambda item: (-item["score"], item["order"])):
        if item["family"] in used:
            continue
        used.add(item["family"])
        chosen.append(item)
        if len(chosen) == 3:
            break
    if not chosen:
        return "音色没有突出特征。"
    chosen.sort(key=lambda item: item["order"])
    return "，".join(item["clause"] for item in chosen) + "。"


def audio_descriptors(features, scope="track"):
    """返回音频描述项列表。"""
    if getattr(features, "is_silent", False) or features.windows < 1:
        return [
            _item("audio", "信号", "可用性", "接近静音", "%.1f dBFS" % features.rms_db, 0.0),
        ]

    tempo_note = "%.0f BPM" % features.tempo_bpm
    if getattr(features, "tempo_source", "detected") == "manual":
        tempo_note += "（手动指定）"
    key_note = "%s · 明确度 %.2f" % (features.key_label, features.mode_strength)
    if getattr(features, "key_source", "detected") == "manual":
        key_note += "（手动指定，自动判定为 %s）" % (features.key_detected or "—")
    tension_value = tension(features)
    energy_value = energy(features)
    dynamic = dynamic_value(features, scope)
    dynamic_bands = SECTION_DYNAMIC_BANDS if scope == "section" else TRACK_DYNAMIC_BANDS
    dynamic_detail = ("段内电平跨度 %.1f dB" if scope == "section" else "整曲动态 %.1f dB") % dynamic
    harmonicity = getattr(features, "harmonicity", 0.0)
    harmonic_value = _pick(harmonicity, HARMONIC_BANDS)
    harmonic_detail = "谱峰功率占比 %.2f（20~2000 Hz）" % harmonicity
    harmonic_strength = _axis(harmonicity, AXIS_POINTS["谐波性"])
    peaks = getattr(features, "peak_count", 0.0)
    entropy = getattr(features, "chroma_entropy", 0.0)
    floor_flat = getattr(features, "floor_flatness", 0.0)
    clipping = getattr(features, "clipping_ratio", 0.0)
    peak_dbfs = getattr(features, "peak_dbfs", -12.0)
    dc_offset = getattr(features, "dc_offset", 0.0)
    silence = getattr(features, "silence_ratio", 0.0)
    channels = getattr(features, "channels", 2)
    channel_value = "单声道" if channels <= 1 else ("立体声" if channels == 2 else "多声道")

    return [
        _item("audio", "音色", "亮度", _pick(features.centroid_hz, BRIGHTNESS_BANDS),
              "质心 %.0f Hz" % features.centroid_hz,
              _band_position(features.centroid_hz, BRIGHTNESS_BANDS)),
        _item("audio", "音色", "颗粒", _pick(features.zcr, TEXTURE_BANDS),
              "过零 %.0f 次/秒" % features.zcr,
              _band_position(features.zcr, TEXTURE_BANDS)),
        _item("audio", "音色", "低频", _pick(features.low_ratio, LOW_BANDS),
              "低频占比 %.0f%%" % (features.low_ratio * 100.0),
              _band_position(features.low_ratio, LOW_BANDS)),
        _item("audio", "节奏", "律动", _pick(features.tempo_strength, GROOVE_BANDS),
              "节拍稳定度 %.2f" % features.tempo_strength,
              _band_position(features.tempo_strength, GROOVE_BANDS)),
        _item("audio", "节奏", "速度档", _pick(features.tempo_bpm, TEMPO_BANDS),
              tempo_note, _band_position(features.tempo_bpm, TEMPO_BANDS)),
        _item("audio", "和声", "调性", _pick(features.mode_strength, TONAL_BANDS),
              key_note, features.mode_strength),
        _item("audio", "动态", "起伏", dynamic_label(dynamic, scope),
              dynamic_detail,
              _band_position(dynamic, dynamic_bands)),
        _item("audio", "动态", "响度档", _pick(features.rms_db, LOUDNESS_BANDS),
              "%.1f dBFS" % features.rms_db,
              _band_position(features.rms_db, LOUDNESS_BANDS)),
        _item("audio", "能量", "能量", energy_label(energy_value),
              "响度 %.1f dBFS · 起音 %.1f 次/秒 · 低频 %.0f%%" % (
                  features.rms_db, features.onset_rate, features.low_ratio * 100.0),
              energy_value),
        _item("audio", "动态", "走向", _trend_label(features),
              _trend_detail(features), trend_strength(features)),
        _item("audio", "质感", "紧张度", _pick(tension_value, TENSION_BANDS),
              "过零 %.0f 次/秒 · 通量 %.2f" % (features.zcr, features.flux),
              tension_value),
        _item("audio", "音色", "谐波性", harmonic_value,
              harmonic_detail, harmonic_strength),
        _item("audio", "音色", "起音", _attack_label(features),
              "上升 %.0f ms" % features.attack_ms if features.attack_ms > 0 else "没有明确击点",
              _attack_hardness(features)),
        _item("audio", "频谱", "频谱平坦度", _pick(features.flatness, FLATNESS_BANDS),
              "谱平坦度 %.3f" % features.flatness,
              1.0 - min(1.0, features.flatness / 0.5)),
        _item("audio", "频谱", "谱峰密度", _pick(peaks, PEAK_DENSITY_BANDS),
              "%.0f 个/帧（20~2000 Hz）" % peaks,
              min(1.0, peaks / 100.0)),
        _item("audio", "频谱", "音级分散", _pick(entropy, CHROMA_SPREAD_BANDS),
              "音级分散度 %.2f（0 单一 · 1 均匀）" % entropy,
              entropy),
        _item("audio", "频谱", "安静帧平坦度", _pick(floor_flat, QUIET_FLATNESS_BANDS),
              "最安静 20%% 帧 · 谱平坦度 %.2f" % floor_flat,
              floor_flat),
        _item("audio", "信号", "削波", _pick(clipping, CLIPPING_BANDS),
              "满幅样本 %.2f%% · 峰值 %.1f dBFS" % (clipping * 100.0, peak_dbfs),
              min(1.0, clipping / 0.01)),
        _item("audio", "信号", "峰值", _pick(peak_dbfs, PEAK_BANDS),
              "峰值 %.1f dBFS" % peak_dbfs,
              min(1.0, max(0.0, (peak_dbfs + 30.0) / 30.0))),
        _item("audio", "信号", "直流偏移", _pick(abs(dc_offset), DC_BANDS),
              "均值 %+.4f（占满幅 %+.2f%%）" % (dc_offset, dc_offset * 100.0),
              min(1.0, abs(dc_offset) / 0.02)),
        _item("audio", "信号", "静音比例", _pick(silence, SILENCE_BANDS),
              "低于 -60 dBFS 的包络帧 %.1f%%" % (silence * 100.0),
              silence),
        _item("audio", "信号", "声道", channel_value,
              "%d 声道" % channels,
              1.0 if channels >= 2 else 0.0),
    ]


def texture(features, limit=3, scope="track"):
    """返回质地签名、六条音色坐标与速写。"""
    if getattr(features, "is_silent", False) or features.windows < 1:
        return {"signature": "", "qualifiers": [], "axes": {}, "summary": ""}

    ranked = []
    for position, item in enumerate(audio_descriptors(features, scope=scope)):
        key = (item["group"], item["name"])
        if scope == "section" and key == ("动态", "起伏"):
            continue  # 段内刻度不进整曲的纹理签名，尺度不混用
        neutral = TEXTURE_NEUTRAL.get(key)
        is_neutral = (item["value"] in neutral) if isinstance(neutral, tuple) else (neutral == item["value"])
        if key in TEXTURE_EXCLUDE or is_neutral:
            continue
        # 离中间越远越能说明问题；距离相同按描述层原有顺序，保证确定性
        ranked.append((-abs(item["strength"] - 0.5), position, item))
    ranked.sort()
    chosen = [item for _weight, _position, item in ranked[:limit]]
    axes = timbre_axes(features)
    return {
        "signature": " · ".join(item["value"] for item in chosen),
        "qualifiers": [item["value"] for item in chosen],
        "axes": axes,
        "summary": timbre_summary(axes),
    }


def group_by_source(items):
    """把描述按 (来源, 分组) 归类，供报告渲染成"一行一组"。"""
    order = []
    buckets = {}
    for item in items or []:
        key = (item.get("source"), item.get("group"))
        if key not in buckets:
            buckets[key] = []
            order.append(key)
        buckets[key].append(item)
    return [(key, buckets[key]) for key in order]


# 分段表里要铺开的那几维：把六条坐标里最能区分段落的挑出来交给表/热力条
SECTION_FEATURE_AXES = ("明亮度", "颗粒", "起音", "低频")


def section_features(features):
    """返回段级描述摘要（各维 0~1）。"""
    axes = timbre_axes(features)
    if not axes:
        return {}
    out = {name: axes[name] for name in SECTION_FEATURE_AXES}
    out["走向"] = round(trend_strength(features), 3)
    return out


__all__ = [
    "audio_descriptors", "group_by_source",
    "tension", "energy", "energy_label", "texture", "timbre_axes", "timbre_summary",
    "section_features", "trend_strength", "TIMBRE_AXES", "SECTION_FEATURE_AXES", "ENERGY_BANDS",
    "BRIGHTNESS_BANDS", "TEMPO_BANDS", "TENSION_BANDS", "HARMONIC_BANDS", "ATTACK_BANDS",
    "FLATNESS_BANDS",
    "PEAK_DENSITY_BANDS", "CHROMA_SPREAD_BANDS", "QUIET_FLATNESS_BANDS",
    "CLIPPING_BANDS", "PEAK_BANDS", "DC_BANDS", "SILENCE_BANDS",
]

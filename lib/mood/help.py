"""集中帮助文本：按主题提供详细说明，供 CLI / GUI / 调用方查询。"""

TOPICS = {
    "overview": {
        "title": "项目概览",
        "text": (
            "纯 Python 标准库的音频情绪/音色分析。\n"
            "入口：analyze_audio、analyze_features、extract、read_audio、"
            "analyze_sections、parse_sections。\n"
            "输出：效价 valence、唤醒度 arousal、能量 energy、主导情绪、标签、"
            "音色描述与音色指纹。"
        ),
    },
    "valence": {
        "title": "效价 valence",
        "text": (
            "范围 -1~1，由四条规则线索加权得到：\n"
            "  +0.62 × 调式信号（大调 +mode_strength，小调 -mode_strength）\n"
            "  +0.16 × 明亮度信号（频谱质心 250~2000 Hz 归一后映射到 -1~1）\n"
            "  -0.10 × 粗糙度信号（过零率 150~1500 次/秒归一后映射到 -1~1）\n"
            "  +0.10 × 速度信号（BPM 55~165 归一后映射到 -1~1）\n"
            "调式明确度 mode_strength = (最佳调性相关 - 另一调式最佳相关) / 0.35，截断 0~1。\n"
            "手动 --key / 段内 key 覆盖调式，并把 mode_strength 下限抬到 0.75。\n"
            "静音或过短音频返回 valence=0、confidence=0.05。"
        ),
    },
    "arousal": {
        "title": "唤醒度 arousal",
        "text": (
            "范围 0~1，加权线索：速度 0.34、起音密度 0.24、响度 0.22、"
            "明亮度 0.12、频谱通量 0.08。\n"
            "分维度置信度同时参考节拍稳定度与分析时长。"
        ),
    },
    "energy": {
        "title": "能量 energy",
        "text": (
            "范围 0~1：0.40 响度 + 0.30 起音密度 + 0.30 低频占比。\n"
            "属于描述层，只读，不参与效价/唤醒度计算。"
        ),
    },
    "emotion": {
        "title": "情绪原型与标签",
        "text": (
            "在效价-唤醒度平面上放置 7 个音频原型：喜悦、激昂、温柔、平静、伤感、愤怒、紧张。\n"
            "用二维高斯核计算构成比例；占比差小于 0.06 时判为并列。\n"
            "场景标签：派对、健身、通勤、散步、专注、助眠；整曲要求 ≥40% 时长。\n"
            "标签名额：情绪 3 + 场景 2；段落报告 tag_groups 只含 emotion，整曲含 emotion / scene。"
        ),
    },
    "fingerprint": {
        "title": "音色指纹与相似度",
        "text": (
            "七维固定顺序：明亮度、谐波性、颗粒、起音、低频、能量、走向，范围 0~1。\n"
            "不含效价/唤醒度；只比较两边都有的维度。\n"
            "相似度 = 1 - 逐维平均绝对差（归一化曼哈顿距离）。"
        ),
    },
    "formats": {
        "title": "音频格式",
        "text": (
            "原生支持：WAV（PCM 8/16/24/32 bit、float 32/64、µ-law、A-law）、"
            "AIFF/AIFC、AU/SND、裸 PCM（需 --raw-format）。\n"
            "其它格式（MP3 / FLAC / M4A / OGG / OPUS 等）需要本机 ffmpeg 或 avconv；"
            "没有时可用 --no-transcode 明确拒绝转码。"
        ),
    },
    "sections": {
        "title": "结构化分段文本",
        "text": (
            "每行一段：标题=起始-结束[, bpm=N][, key=Gm]。\n"
            "时间支持 秒 / 分:秒 / 时:分:秒；区间分隔符支持 -、–、—、~。\n"
            "参数优先级：段内 bpm > --bpm > 自动；段内 key > --key > 自动。\n"
            "允许重叠与空隙，汇总按时间轴覆盖加权；--strict-sections 拒绝重叠/空隙/乱序。\n"
            "--whole 生成 wholeReport 与 reconcile（只对账，不合并标签）。"
        ),
    },
    "auto_sections": {
        "title": "自动分段草稿",
        "text": (
            "lib/tools/auto_sections.py：按响度、频谱质心、过零率的新颖度猜边界，输出 --struct 文本。\n"
            "参数：--min-seconds（最短段长，默认 8）、--threshold（均值 + kσ，默认 1.0）、"
            "--min-confidence（边界置信门槛，默认 0.15）、--window / --hop。\n"
            "边界定稿后按段写入 bpm / key；低于置信门槛的边界不导出，两侧段合并。\n"
            "--no-bpm / --no-key 分别关闭 bpm / key 的自动补充（已有值保留）。\n"
            "--draft PATH：加工半成品草稿，保留标题、区间原文与已有 bpm/key，只补缺失字段。\n"
            "--json 输出 boundaries / candidates / merged / sections；--draft 模式额外有 "
            "mode=refine、tool、added、skipped。"
        ),
    },
    "auto_sections_high_precision": {
        "title": "高精度自动分段",
        "text": (
            "lib/tools/auto_sections_high_precision.py：在标准版之上默认开启三项增强：\n"
            "  边界时间精修（--no-boundary-refine 关闭）\n"
            "  重复段落一致性（--no-repeat-consistency 关闭）\n"
            "  稳定 bpm/key 继承（--no-key-consistency 关闭）\n"
            "支持与标准版相同的 --draft 草稿补全；--no-bpm / --no-key 分别关闭元数据补充。\n"
            "JSON 多 repeat 字段；--draft 模式下 tool=auto_sections_high_precision。"
        ),
    },
    "sections_gen": {
        "title": "按乐段生成分段文本",
        "text": (
            "输入 --duration、--bpm、--time、--bars（支持 8x2 重复）、--names。\n"
            "小节秒数 = 拍数 × (BPM 所指音符 / 拍号分母) × 60 / BPM；默认按拍号分母。\n"
            "不足时长补尾声；超出时长截断并告警（--strict 报错）；--uniform 反复铺满时长。\n"
            "--embed-bpm / --embed-key 把段内元数据写进每行。"
        ),
    },
    "compact_json": {
        "title": "JSON 提纯",
        "text": (
            "lib/tools/compact_json.py：--profile full / lean / mini。\n"
            "full 只去空白（无损）；lean 去 descriptors / segments / cues / chroma；\n"
            "mini 只留结论字段。--gzip 写 .json.gz（mtime=0）；输入可为 .json.gz。"
        ),
    },
    "library": {
        "title": "库模式",
        "text": (
            "lib/tools/library.py：扫描音频并按音色指纹或情绪向量聚类（LEADER 算法，确定、无随机种子）。\n"
            "输出索引 JSON、CSV、每簇一个 M3U 歌单。\n"
            "--by timbre|mood；默认相似度阈值：音色 0.89、情绪 0.93；--from-index 可复用索引重聚类。"
        ),
    },
    "sections_editor": {
        "title": "分段草稿编辑器",
        "text": (
            "lib/tools/sections_editor.html：打开音频与草稿，拖选区间、编辑名称 / 起止 / bpm / key、"
            "合并与删除段落，导出 --struct 文本。\n"
            "快捷键：空格 播放/暂停，T 敲击测 BPM，Delete 删除选中段，Ctrl+Z / Ctrl+Y 撤销重做。\n"
            "双击列表段落（暂停时）把播放指针跳到段首；Ctrl+点击定位列表行。"
        ),
    },
    "gui": {
        "title": "桌面 GUI",
        "text": (
            "python gui.py（需要 PyQt5）：流水线 5 步 + 工具箱 6 页，调用 lib/main.py 与 lib/tools/*。\n"
            "流水线：选音频 → 分段草稿（自动分段 标准版/高精度版、按乐段生成、补全已有草稿、手写）"
            " → 分析 → 查看结果 → 提纯/导出。\n"
            "工具箱：单曲/批量分析、结构化分段、相似度/库模式、分段草稿工具、JSON 提纯/审计、网页工具。"
        ),
    },
}


def topics():
    """返回全部帮助主题 id。"""
    return list(TOPICS)


def get(topic):
    """返回主题的 {title, text} 字典。"""
    key = str(topic or "").strip().lower()
    if key not in TOPICS:
        raise KeyError("未知帮助主题：%s（可选：%s）" % (topic, " / ".join(TOPICS)))
    return TOPICS[key]


def text(topic):
    """返回主题的纯文本帮助。"""
    entry = get(topic)
    return "%s\n%s" % (entry["title"], entry["text"])


def render(topic):
    """返回适合直接打印的主题帮助（含标题行）。"""
    return text(topic)


def render_topics():
    """返回主题列表。"""
    lines = ["帮助主题："]
    for key, entry in TOPICS.items():
        lines.append("  %-28s %s" % (key, entry["title"]))
    return "\n".join(lines)

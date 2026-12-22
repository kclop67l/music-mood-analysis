"""情绪词典：中英文情绪词、否定词、程度副词。

词的数值含义（valence / arousal 采用 Russell 环形情绪模型的二维坐标）：

    valence   效价，[-1, 1]，-1 极度负面，+1 极度正面
    arousal   唤醒度，[0, 1]，0 极平静，1 极激昂
    salience  显著度（权重），越大表示该词对整体情绪判断影响越大

数据以文本表的形式维护，格式为：

    分组 | valence arousal salience | 词 词 词 ...

分组名同时作为"情绪类别提示"（hint），用于在效价-唤醒度接近时
区分诸如"愤怒"与"恐惧"这类坐标相邻但语义不同的情绪。
"""

from typing import Dict, List

# 词条目类型
EMOTION = "emotion"
NEGATOR = "negator"
INTENSIFIER = "intensifier"
DIMINISHER = "diminisher"
PRONOUN = "pronoun"
FILLER = "filler"

# 否定词对情绪词的衰减系数：被否定后仍保留部分强度
NEGATION_DAMPING = 0.7


class Entry(object):
    """词典条目。"""

    __slots__ = ("word", "kind", "valence", "arousal", "salience", "hint")

    def __init__(self, word, kind, valence=0.0, arousal=0.0, salience=1.0, hint=None):
        self.word = word
        self.kind = kind
        self.valence = valence
        self.arousal = arousal
        self.salience = salience
        self.hint = hint

    def __repr__(self):
        return "Entry(%s, %s, v=%.2f, a=%.2f, w=%.2f)" % (
            self.word, self.kind, self.valence, self.arousal, self.salience,
        )


# --------------------------------------------------------------------------
# 词表
# --------------------------------------------------------------------------
_RAW = r"""
# ===== 情绪词：喜悦 =====
喜悦 | 0.90 0.60 1.4 | 快乐 开心 高兴 雀跃 欢快 欢腾 喜出望外 心花怒放
喜悦 | 0.85 0.52 1.3 | 喜悦 欢喜 欢笑 笑脸 笑声 笑眯眯 嘻嘻
喜悦 | 0.80 0.45 1.3 | 甜蜜 甜美 甜甜
喜悦 | 0.90 0.40 1.5 | 幸福 满足 圆满 美满
喜悦 | 0.75 0.55 1.2 | 阳光 晴朗 明媚 明亮
喜悦 | 0.70 0.45 1.1 | 彩虹 鲜花 盛开 绽放 花园
喜悦 | 0.65 0.55 1.1 | 希望 期待 憧憬 相信 梦想 向往
喜悦 | 0.60 0.65 1.2 | 勇敢 无畏 坚强 坚持 拼搏 努力 咬牙
喜悦 | 0.70 0.65 1.2 | 胜利 荣耀 骄傲 成功 冠军 登顶
喜悦 | 0.75 0.70 1.2 | 庆祝 干杯 派对 舞会 举杯
喜悦 | 0.60 0.60 1.1 | 青春 少年 年轻 朝气 热望
喜悦 | 0.80 0.35 1.2 | 美好 美妙 幸运 珍贵
喜悦 | 0.78 0.52 1.3 | 爱 爱情 喜欢 心动 心跳 表白 初恋 恋人 相恋
喜悦 | 0.72 0.45 1.2 | 拥抱 亲吻 牵手 依恋
喜悦 | 0.55 0.30 1.0 | 陪伴 相伴 守护 守候 依靠 港湾 归家
喜悦 | 0.50 0.10 1.1 | 安宁 宁静 安然 惬意 舒适 悠闲 自在
喜悦 | 0.40 0.10 1.0 | 平静 安静 寂静 柔和
喜悦 | 0.45 0.15 1.0 | 月光 星光 晚风 微风 云朵 海风 清晨 晨光
喜悦 | 0.60 0.35 1.0 | 谢谢 感谢 祝福 平安 珍重
喜悦 | 0.65 0.60 1.1 | 自由 飞翔 起飞 奔跑 出发 远行
喜悦 | 0.55 0.40 0.8 | 好 棒 赞 妙 美

# ===== 情绪词：激昂 =====
激昂 | 0.70 0.90 1.5 | 热血 激情 狂欢 澎湃 沸腾 高歌
激昂 | 0.58 0.88 1.4 | 燃烧 炽热 闪耀 轰炸
激昂 | 0.30 0.90 1.2 | 疯狂 爆炸 躁动 失控
激昂 | 0.62 0.80 1.2 | 呐喊 嘶吼 大声 放声
激昂 | 0.65 0.75 1.2 | 飞跃 飞奔 冲刺 起跳
激昂 | 0.30 0.80 0.9 | 冲 撞 闯 躁

# ===== 情绪词：温柔 =====
温柔 | 0.70 0.22 1.2 | 温柔 柔软 轻柔 呢喃 依偎 呵护
温柔 | 0.62 0.28 1.0 | 细语 耳语 慢慢 轻抚
温柔 | 0.68 0.18 1.1 | 安心 放心 体贴 厮守

# ===== 情绪词：平静 =====
平静 | 0.30 0.08 1.1 | 静默 无声无息 风平浪静
平静 | 0.35 0.12 1.0 | 呼吸 缓慢 平稳 静止
平静 | 0.25 0.05 0.9 | 淡然 无欲 空明

# ===== 情绪词：怀旧 =====
怀旧 | 0.10 0.30 1.1 | 回忆 记忆 从前 那年 当年 小时候 童年 旧照片 老歌 旧时光 时光 岁月 往事 曾经 旧梦
怀旧 | -0.10 0.35 1.1 | 思念 想念 惦记 牵挂 怀念 怀旧 好想
怀旧 | -0.05 0.25 1.0 | 故乡 老家 老屋 老街 车站 老地方
怀旧 | 0.15 0.28 0.9 | 明信片 日记 旧信 名字

# ===== 情绪词：伤感 =====
伤感 | -0.80 0.35 1.4 | 悲伤 悲哀 忧伤 忧郁 心酸 酸楚 凄凉
伤感 | -0.80 0.45 1.3 | 伤心 难过 难受 痛苦 痛哭 哭泣 哭 流泪 眼泪 泪 泪流 泪痕
伤感 | -0.85 0.60 1.4 | 心痛 心碎 破碎 裂开 崩裂
伤感 | -0.95 0.50 1.6 | 绝望 无望 生不如死 万念俱灰
伤感 | -0.70 0.30 1.2 | 失落 沮丧 低潮 惆怅 怅然 遗憾 可惜 不舍
伤感 | -0.60 0.35 1.2 | 离别 分别 告别 再见 离开 远去 送别 散场 挥别
伤感 | -0.55 0.30 1.1 | 错过 放手 失去 遗失 遗忘 忘记 消失 走散 落空
伤感 | -0.35 0.22 0.9 | 雨 下雨 阴天 落叶 枯萎 凋零 黄昏 冬天 萧瑟 空荡 冷
伤感 | -0.45 0.25 1.0 | 尽头 终点 末路 荒芜 空白 废墟

# ===== 情绪词：孤独 =====
孤独 | -0.65 0.25 1.3 | 孤独 孤单 寂寞 空虚 无处 无人 一个人 独自 孤影
孤独 | -0.50 0.20 1.0 | 冷清 空房 深夜 夜深 无眠 失眠 醒来 半夜
孤独 | -0.40 0.15 1.0 | 影子 无声 角落 窗口 面具 回声

# ===== 情绪词：愤怒 =====
愤怒 | -0.85 0.85 1.5 | 愤怒 怒火 恨 仇恨 憎恨 怒吼 咆哮
愤怒 | -0.75 0.80 1.4 | 背叛 欺骗 谎言 虚伪 出卖 骗 甩
愤怒 | -0.70 0.70 1.2 | 讨厌 厌恶 恶心 反感 烦躁 恼火
愤怒 | -0.60 0.90 1.2 | 滚 吼 吵 争 砸 摔 炸 爆发
愤怒 | -0.50 0.75 1.1 | 挣扎 反抗 不甘 凭什么 不公平 委屈
愤怒 | -0.70 0.80 1.3 | 毁灭 粉碎 报复 诅咒 撕裂

# ===== 情绪词：恐惧 =====
恐惧 | -0.65 0.75 1.3 | 恐惧 害怕 惊恐 惊慌 颤抖 发抖 战栗
恐惧 | -0.60 0.70 1.2 | 噩梦 阴影 危险 深渊 坠落 坠 崩塌 崩溃
恐惧 | -0.55 0.60 1.1 | 窒息 压抑 逼迫 囚 牢笼 困住 逃亡 躲藏
恐惧 | -0.40 0.50 1.0 | 未知 迷雾 荒原 荒野 迷路 迷失 漩涡

# ===== 意象词（弱情绪，主要用于凑语境） =====
意象 | 0.00 0.20 0.6 | 天空 大海 河流 山 风 云 星 月亮 太阳 灯 火光 城市 街 路 桥 房间 白天 花 树 沙 雪 烟
意象 | 0.05 0.25 0.7 | 世界 时间 人生 命运 生活 明天 未来 远方

# ===== 否定词 =====
否定 | 0.00 0.00 0.00 | 不 没 没有 别 莫 勿 无 未 非 未曾 无法 不能 不会 不必 不用 不再 从不 从未 绝不 并非 并不 不是 毫无 未必 不需要

# ===== 程度副词（salience 字段存放大系数） =====
程度 | 0.00 0.00 1.80 | 超级 极其 极度 无比 万分 太
程度 | 0.00 0.00 1.50 | 非常 十分 特别 格外 尤其 格外地 真的 真是 多么 如此
程度 | 0.00 0.00 1.30 | 很 更 越发 越来越 真 挺 
程度 | 0.00 0.00 1.15 | 最 一再 一直 始终

# ===== 削弱词（salience 字段存放小系数） =====
削弱 | 0.00 0.00 0.60 | 有点 有些 稍微 稍稍 略微 略 几分 微微 些许 一点点
削弱 | 0.00 0.00 0.75 | 一点 稍微地 勉强 差不多

# ===== 人称代词（用于计算主观沉浸度） =====
代词 | 0.00 0.00 0.00 | 我 你 他 她 它 我们 你们 他们 自己 咱 咱们 我的 你的

# ===== 填充词 =====
# 这些词含"不 / 没 / 别 / 无 / 未 / 非"，若被拆成否定词会误翻转极性，
# 因此优先按整词吞掉（最长匹配保证它们先于单字否定词命中）。
填充 | 0.00 0.00 0.00 | 不同 不管 不过 不断 不仅 不久 不但 不少 不停 不住 不觉 不由 不如 不只 别人 别的 差别 特别地 认真 真实 真正 无限 无尽 无数 无论 无所谓 无声 莫名 差不多地 未来 未知 难免 非但 非要 的 地 得 了 着 是 在 和 与 就 也 都 又 还 把 被 让 给 而 但 但是 可是 所以 因为 如果 然后 只是 已经 依然 总会 吗 呢 吧 啊 呀 哦 嗯 啦 哈
"""

# 英文词表：与中文共享同一套数值口径
_RAW_EN = r"""
喜悦 | 0.90 0.60 1.4 | happy joy joyful glad cheerful delight
喜悦 | 0.85 0.45 1.3 | smile smiles smiling laugh laughing laughter
喜悦 | 0.75 0.50 1.2 | sunshine bright sunrise sunlight
喜悦 | 0.78 0.40 1.3 | sweet lovely beautiful wonderful perfect
喜悦 | 0.85 0.55 1.4 | love loved loving adore heart
喜悦 | 0.65 0.55 1.1 | hope hopeful dream dreams believe faith
喜悦 | 0.60 0.65 1.2 | brave courage strong fight win
喜悦 | 0.70 0.65 1.2 | victory glory champion pride proud
喜悦 | 0.75 0.70 1.2 | celebrate celebration party dancing
喜悦 | 0.65 0.60 1.1 | free freedom fly flying rise rising
喜悦 | 0.70 0.30 1.0 | warm warmth home safe
喜悦 | 0.60 0.35 0.9 | thank thanks grateful
激昂 | 0.70 0.90 1.5 | fire burn burning flame ignite
激昂 | 0.60 0.88 1.3 | scream shouting louder loud
激昂 | 0.30 0.90 1.2 | wild crazy insane riot
激昂 | 0.55 0.80 1.2 | run running rush jump
激昂 | 0.65 0.75 1.2 | power powerful energy
温柔 | 0.70 0.20 1.2 | gentle tender softly intimate
温柔 | 0.62 0.28 1.0 | whisper hold holding hug
温柔 | 0.68 0.18 1.1 | calm peaceful quiet slowly
平静 | 0.30 0.08 1.0 | silence still breath breathing
怀旧 | 0.10 0.30 1.1 | remember memory memories yesterday
怀旧 | 0.05 0.25 1.0 | old childhood photograph past
怀旧 | -0.10 0.35 1.1 | miss missing longing
伤感 | -0.80 0.30 1.4 | sad sadness sorrow blue
伤感 | -0.75 0.50 1.3 | cry crying tears tear weep
伤感 | -0.80 0.60 1.4 | pain hurt ache broken broke
伤感 | -0.60 0.35 1.2 | goodbye farewell away leaving left
伤感 | -0.55 0.30 1.1 | lost lose losing fade fading gone
伤感 | -0.35 0.22 0.9 | rain raining cold winter
伤感 | -0.50 0.35 1.0 | dark darkness shadow shadows night
伤感 | -0.60 0.25 1.1 | regret sorry fault
孤独 | -0.70 0.25 1.3 | lonely alone emptiness hollow
孤独 | -0.50 0.20 1.0 | nobody midnight sleepless
愤怒 | -0.85 0.85 1.5 | anger angry hate hatred rage furious
愤怒 | -0.75 0.80 1.4 | betray betrayal liar lies lie fake
愤怒 | -0.70 0.70 1.2 | sick wrong blame injustice
愤怒 | -0.60 0.90 1.2 | damn hell destroy
恐惧 | -0.65 0.75 1.3 | fear afraid scared terrified
恐惧 | -0.60 0.70 1.2 | nightmare danger abyss falling
恐惧 | -0.55 0.60 1.1 | trapped trap choke drowning drown
恐惧 | -0.40 0.50 1.0 | maze ghost hiding hide
否定 | 0.00 0.00 0.00 | not no never without hardly don't doesn't isn't can't won't aren't didn't ain't wasn't
程度 | 0.00 0.00 1.80 | extremely totally completely absolutely
程度 | 0.00 0.00 1.50 | very really so too such much
程度 | 0.00 0.00 1.30 | more most quite pretty
削弱 | 0.00 0.00 0.60 | slightly barely almost kinda sorta little
代词 | 0.00 0.00 0.00 | i me my mine you your yours we us our they them he she
"""


def _parse(raw, table):
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) != 3:
            raise ValueError("词表格式错误: %r" % line)
        group, nums, words = parts
        v, a, w = [float(x) for x in nums.split()]
        if group in ("否定", "代词"):
            kind = NEGATOR if group == "否定" else PRONOUN
        elif group == "程度":
            kind = INTENSIFIER
        elif group == "削弱":
            kind = DIMINISHER
        elif group == "填充":
            kind = FILLER
        else:
            kind = EMOTION
        for word in words.split():
            if word in table:
                continue
            table[word] = Entry(
                word,
                kind,
                valence=v,
                arousal=a,
                salience=w,
                hint=group if kind == EMOTION else None,
            )


ENTRIES = {}  # type: Dict[str, Entry]
_parse(_RAW, ENTRIES)
_parse(_RAW_EN, ENTRIES)

# 首字索引：首字 -> 该首字开头的词（按长度降序，用于最长匹配）
INDEX = {}  # type: Dict[str, List[str]]
for _w in ENTRIES:
    INDEX.setdefault(_w[0], []).append(_w)
for _k in INDEX:
    INDEX[_k].sort(key=len, reverse=True)

MAX_WORD_LEN = max(len(w) for w in ENTRIES)


def lookup(word):
    """按词查条目，英文自动转小写、统一撇号。"""
    if not word:
        return None
    if word in ENTRIES:
        return ENTRIES[word]
    return ENTRIES.get(word.lower().replace("\u2019", "'"))


def emotion_entries():
    """返回全部情绪词条目（调试/统计用）。"""
    return [e for e in ENTRIES.values() if e.kind == EMOTION]


def entry_count():
    return len(ENTRIES)


__all__ = [
    "Entry", "ENTRIES", "INDEX", "MAX_WORD_LEN",
    "EMOTION", "NEGATOR", "INTENSIFIER", "DIMINISHER", "PRONOUN", "FILLER",
    "NEGATION_DAMPING", "lookup", "emotion_entries", "entry_count",
]

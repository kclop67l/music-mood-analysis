"""器乐识别：数据、特征与模型（3.0.0 起）。"""

OPENMIC_CLASSES = (
    "accordion", "banjo", "bass", "cello", "clarinet", "cymbals", "drums",
    "flute", "guitar", "mallet_percussion", "mandolin", "organ", "piano",
    "saxophone", "synthesizer", "trombone", "trumpet", "ukulele", "violin",
    "voice",
)

INSTRUMENT_LABELS = {
    "accordion": "手风琴",
    "banjo": "班卓琴",
    "bass": "贝斯",
    "cello": "大提琴",
    "clarinet": "单簧管",
    "cymbals": "钹",
    "drums": "鼓",
    "flute": "长笛",
    "guitar": "吉他",
    "mallet_percussion": "槌击打击乐",
    "mandolin": "曼陀林",
    "organ": "风琴",
    "piano": "钢琴",
    "saxophone": "萨克斯",
    "synthesizer": "合成器",
    "trombone": "长号",
    "trumpet": "小号",
    "ukulele": "尤克里里",
    "violin": "小提琴",
    "voice": "人声",
}

__all__ = ["OPENMIC_CLASSES", "INSTRUMENT_LABELS"]

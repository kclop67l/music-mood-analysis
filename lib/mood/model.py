"""报告数据模型。"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass
class MoodReport(object):
    """一段音频（整首或一个乐段）的情绪报告。"""

    title: str
    valence: float
    arousal: float
    intensity: float
    confidence: float
    dominant: str
    description: str
    mixture: List[Tuple[str, float]]
    tags: List[str]
    polarities: Dict[str, float]
    summary: str
    source_kind: str = "audio"          # audio | sections
    audio: Optional[Dict] = None         # 音频特征（含线索）
    # 描述特征层：只说明"这是什么"，绝不参与效价/唤醒度计算
    descriptors: List[Dict] = field(default_factory=list)
    # 歌单标签的权重（与 tags 同序）
    tag_weights: List[Dict] = field(default_factory=list)
    # 标签分层：{"emotion": [...], "scene": [...]}
    tag_groups: Dict[str, List[str]] = field(default_factory=dict)
    # 标签作用域：section = 只对本段成立（局部感受）；track = 对整首成立（场景/用法）
    tag_scope: str = "track"
    # 标签状态：decided / mixed / undecided；margin 越小，"主导"越站不住
    label_state: str = "decided"
    label_margin: float = 1.0
    label_confidence: float = 1.0
    # 分维度把握：效价与唤醒度各自的可信度
    dimension_confidence: Dict[str, float] = field(default_factory=dict)
    # 能量 0~1：响度 + 起音密度 + 低频重量的物理强度（描述层，不参与 V/A）
    energy: float = 0.0
    # 音色指纹：六条坐标 + 走向（0~1），只用于相似度检索，不含 V/A
    fingerprint: Dict[str, float] = field(default_factory=dict)
    # 音频分段情绪（--segments 时填充）
    segments: List[Dict] = field(default_factory=list)
    # 与第一名并列、区分度不足的情绪名；此时 dominant 写作"喜悦 / 激昂"
    tied: List[str] = field(default_factory=list)
    # 细分标签：情绪名之外的限定语
    texture: Optional[Dict] = None
    # 分段汇总时各标签的时长占比：[{"label", "share", "seconds", "sections"}]
    label_distribution: List[Dict] = field(default_factory=list)
    # 主导情绪的判定来源：mixture（坐标构成）或 sections（各段标签的时长占比）
    dominant_source: str = "mixture"


__all__ = ["MoodReport"]

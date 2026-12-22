"""音频情绪分析包（纯标准库）。"""

from .audio_features import AudioFeatures, extract
from .audio_mood import analyze_audio, analyze_features
from .audiofile import read_audio
from .emotion import PROTOTYPES, compose, tags_for
from .model import MoodReport
from .sections import analyze_sections, load_sections, parse_sections
from .version import __version__

__all__ = [
    "analyze_audio", "analyze_features", "extract", "read_audio",
    "analyze_sections", "parse_sections", "load_sections",
    "MoodReport", "AudioFeatures",
    "compose", "tags_for", "PROTOTYPES",
    "__version__",
]

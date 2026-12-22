"""输入路径分派（音频任务）。"""

import os

from .audio_mood import analyze_audio
from .audiofile import AUDIO_EXTENSIONS, detect

AUDIO_EXT = AUDIO_EXTENSIONS


class MediaError(ValueError):
    """输入文件类型被判定为不可处理。"""


def _ext(path):
    return os.path.splitext(path)[1].lower()


def kind_of(path):
    """判断一个文件是不是音频；不是就报错。"""
    ext = _ext(path)
    if ext in AUDIO_EXT:
        return "audio"
    # 扩展名不认识时再看文件头：很多音频文件的扩展名并不可靠
    if detect(path):
        return "audio"
    raise MediaError("不支持的文件类型：%s（本项目只分析音频）" % os.path.basename(path))


def scan_dir(path):
    """目录里所有可分析的音频文件（按名字排序）。"""
    files = []
    for name in sorted(os.listdir(path)):
        full = os.path.join(path, name)
        if not os.path.isfile(full):
            continue
        if _ext(full) in AUDIO_EXT:
            files.append(full)
        else:
            try:
                if detect(full):
                    files.append(full)
            except (OSError, ValueError):
                continue
    return files


def collect(paths):
    """把命令行给的路径整理成任务列表（每个文件一个任务）。"""
    jobs = []
    for path in paths:
        if os.path.isdir(path):
            found = scan_dir(path)
            if not found:
                raise MediaError("目录里没有可分析的音频：%s" % path)
            for item in found:
                jobs.append({
                    "label": os.path.splitext(os.path.basename(item))[0],
                    "audio": item,
                    "paths": [item],
                    "origin": "dir",
                })
        elif os.path.isfile(path):
            kind_of(path)
            jobs.append({
                "label": os.path.splitext(os.path.basename(path))[0],
                "audio": path,
                "paths": [path],
                "origin": "explicit",
            })
        else:
            raise MediaError("找不到输入文件：%s" % path)
    return jobs


def describe(job):
    """给报告用的来源描述。"""
    return job["audio"].replace(os.sep, "/")


def analyze_job(job, max_seconds=None, audio_options=None):
    """执行一个音频任务，返回 (展示用来源, MoodReport)。"""
    options = dict(audio_options or {})
    return describe(job), analyze_audio(
        job["audio"], max_seconds=max_seconds, title=job["label"], **options
    )


__all__ = ["MediaError", "kind_of", "scan_dir", "collect", "describe", "analyze_job", "AUDIO_EXT"]

# API 参考 · Python 库接口

> 基线 **3.5.1**（`mood.__version__`）。核心包在 `lib/mood/`，工具函数在 `lib/tools/`，
> 测试/示例用的合成器在 `lib/tools/dev/synth.py`。
> 命令行用法见 [README.md](README.md)；本文只讲 `import` 之后能调什么、返回什么。

## 1. 如何导入

核心包在 `<项目根>/lib/mood/`。项目当前**没有** `pyproject.toml` / `setup.py`，不能 `pip install`，
需要把 `lib` 放进 `sys.path`：

```python
import sys
sys.path.insert(0, "<项目根>/lib")          # 或设环境变量 PYTHONPATH=<项目根>/lib
from mood import analyze_audio, analyze_sections, parse_sections

report = analyze_audio("examples/audio/dark.wav", max_seconds=10)
print(report.dominant, report.valence)
```

项目内的脚本都是这么引导的（`LIB = .../lib; sys.path.insert(0, LIB)`）；
可运行的 API 示例在 `examples/py/`：`library_usage.py`（最小用法）、`api_core.py`（顶层公开面）、
`api_similarity.py`（相似度三件套）、`api_tools.py`（`lib/tools` 的函数式入口）；命令行例子见 `examples/README.md`。

**约定**：纯标准库、不联网（除非你允许并装有 ffmpeg 转码）；报告/文档里没有不可复现的字段；
同一输入、同一参数永远同一输出；没有全局可变状态，可以在多进程里同时调用。

## 2. 顶层 API（`mood.__all__`，13 个名字）

| 名字 | 签名 | 返回 | 说明 |
| --- | --- | --- | --- |
| `analyze_audio` | `(path, max_seconds=None, title=None, raw=None, decoder=None, allow_transcode=True, bpm=None, start=None, end=None, segments=None, full=False, key=None)` | `MoodReport` | 分析一个音频文件。原生支持 WAV/AIFF/AU/裸 PCM，其余容器走 ffmpeg 转码 |
| `analyze_features` | `(title, features, scope='track')` | `MoodReport` | 把已经提取好的 `AudioFeatures` 转成报告；`scope='track'` 或 `'section'` |
| `extract` | `(path, max_seconds=None, raw=None, decoder=None, allow_transcode=True, bpm=None, start=None, end=None, full=False, key=None)` | `AudioFeatures` | 只解码并提特征，不算情绪 |
| `read_audio` | `(path, raw=None, decoder=None, allow_transcode=True)` | `WavSource` | 只解码，返回采样数据与格式信息 |
| `analyze_sections` | `(audio_path, sections, bpm=None, key=None, raw=None, decoder=None, allow_transcode=True, title=None, strict=False, whole=False)` | `dict` | 逐段分析并汇总，返回可直接写 JSON 的文档 |
| `parse_sections` | `(text)` | `list[dict]` | 解析结构化分段文本 → `[{title, start, end, line, bpm?, key?}]` |
| `load_sections` | `(path, encoding='utf-8')` | `list[dict]` | 读文件版 `parse_sections` |
| `compose` | `(valence, arousal, hint_weights=None, top=4, floor=0.03, exclude=(), sigma=None)` | `list[(情绪名, 占比)]` | 情绪原型核 → 占比（之和为 1） |
| `tags_for` | `(valence, arousal, intensity, mixture=None, **kwargs)` | `list[str]` | 只要标签名；没有足够证据时返回 `情绪信息不足` |
| `MoodReport` | 数据类 | — | 报告对象，见 §3.1 |
| `AudioFeatures` | 数据类 | — | 特征对象，见 §3.3 |
| `PROTOTYPES` | `list[Prototype]` | — | 7 个情绪原型（`name` / `valence` / `arousal` / `aliases`） |
| `__version__` | `str` | — | 版本号（唯一来源 `lib/mood/version.py`） |

### 2.1 分析窗口的优先级

`start/end` > `full=True` > `max_seconds` > 默认 `60` 秒。

- `start` / `end` 显式给区间：只受文件长度约束，**不受 60 秒限制**；`end` 超出会截到音频末尾。
- `full=True`：整首。
- `max_seconds=0`：等价整首（保留的旧行为）。
- 都不给：只分析前 60 秒。

### 2.2 手动覆盖 `bpm` / `key`

- `bpm`：20~400 的数；覆盖自动节拍（`audio["tempo_source"] == "manual"`），自动检测值仍在 `audio["tempo_detected"]`。
- `key`：调性写法同命令行（`G`、`Gm`、`F#m`、`Bb`、`Db 大调`、`c minor`…）；覆盖自动判定
  （`audio["key_source"] == "manual"`），自动判定仍在 `audio["key_detected"]`。
- 分段时优先级：**段内 `bpm`/`key` > 函数参数 > 自动**。

### 2.3 解码选项（`analyze_audio` / `extract` / `analyze_sections` 通用）

- `raw`：裸 PCM 规格。用 `mood.audiofile.parse_raw_spec("s16le", rate=8000, channels=1)` 生成，或直接给同形 dict。
- `decoder`：`None`（按 PATH 自动找 ffmpeg）｜ 路径/名字 ｜ `mood.transcode.Decoder` 实例。
- `allow_transcode=False`：只用原生解码，绝不调用外部转码器（读到不认识的容器会抛 `UnsupportedFormat`）。

### 2.4 `analyze_features` 的 `scope`

- `'track'`：单曲报告，允许场景标签（`tag_scope='track'`）；
- `'section'`：分段报告，不出现场景（`tag_scope='section'`），`tag_groups` 只含 `emotion` 键；`--struct` 的每段就是这样生成的。

## 3. 返回的数据结构

### 3.1 `MoodReport`（`analyze_audio` / `analyze_features` 返回）

| 分组 | 字段 |
| --- | --- |
| 坐标与结论 | `title`、`source_kind`、`valence`、`arousal`、`energy`、`intensity`、`confidence`、`dominant`、`description`、`summary` |
| 构成与标签 | `mixture`（`[(情绪, 占比)]`）、`tags`、`tag_weights`、`tag_groups`、`tag_scope`、`tied`、`label_state`、`label_margin`、`label_confidence`、`label_distribution`、`polarities`、`dominant_source` |
| 证据与派生 | `audio`（dict，见 §3.2）、`descriptors`（list）、`dimension_confidence`、`texture`（dict 或 `None`）、`fingerprint`（七维 dict）、`segments`（`--segments` 时才有） |

序列化（`mood.report`）：

| 函数 | 说明 |
| --- | --- |
| `to_dict(report, source="")` | → JSON 可写的 dict；顶层比 `MoodReport` 多 `labels`（`{'polarity','arousal','quadrant'}`）、`source`、`version` |
| `render_text(report, source="")` | 终端文本 |
| `render_markdown(report, source="")` | Markdown 表格 |
| `render_json(report, source="", indent=2)` | JSON 字符串 |

`to_dict` 的顶层键：`arousal`、`audio`、`confidence`、`description`、`descriptors`、`dimension_confidence`、
`dominant`、`dominant_source`、`energy`、`fingerprint`、`intensity`、`label_confidence`、`label_distribution`、
`label_margin`、`label_state`、`labels`、`mixture`、`polarities`、`segments`、`source`、`source_kind`、
`summary`、`tag_groups`、`tag_scope`、`tag_weights`、`tags`、`texture`、`tied`、`title`、`valence`、`version`。

### 3.2 `report.audio`（dict，49 个键）

- 时长/格式：`duration`、`analyzed`、`analyzed_seconds`、`sample_rate`、`analysis_rate`、`channels`、`bits`、`container`、`codec`
- 速度：`tempo_bpm`、`tempo_strength`、`tempo_source`、`tempo_detected`、`onset_rate`、`windows`
- 响度/动态：`rms_db`、`frame_dynamic_db`、`dynamic_db`、`attack_ms`、`decay_s`、`trend_slope`、`rise_seconds`、`rise_gain_db`、`rise_start`、`rise_strength`
- 频谱/音色：`centroid_hz`、`low_ratio`、`high_ratio`、`zcr`、`flux`、`flatness`、`harmonicity`、`peak_count`、`floor_flatness`、`chroma_entropy`、`chroma`、`clipping_ratio`、`peak_dbfs`、`dc_offset`、`silence_ratio`
- 调性：`key`（如 `A 小调`）、`key_corr`、`mode_strength`、`key_source`、`key_detected`、`mode_strength_detected`
- 区间与线索：`segment_start`、`segment_end`、`cues`（`[{name, effect, value}]`，每条结论的证据）

### 3.3 `AudioFeatures`（`extract` 返回）

字段：`duration`、`analyzed_seconds`、`sample_rate`、`analysis_rate`、`channels`、`bits`、`windows`、
`tempo_bpm`、`tempo_strength`、`onset_rate`、`rms_db`、`frame_dynamic_db`、`dynamic_db`、`centroid_hz`、
`low_ratio`、`high_ratio`、`zcr`、`flux`、`key_root`、`mode`、`key_corr`、`mode_strength`、`chroma`、
`container`、`codec`、`tempo_source`、`tempo_detected`、`key_source`、`key_detected`、
`mode_strength_detected`、`segment_start`、`segment_end`、`flatness`、`harmonicity`、`peak_count`、`floor_flatness`、`chroma_entropy`、`clipping_ratio`、`peak_dbfs`、`dc_offset`、`silence_ratio`、`attack_ms`、`decay_s`、
`trend_slope`、`rise_seconds`、`rise_gain_db`、`rise_start`、`rise_strength`。

### 3.4 `WavSource`（`read_audio` 返回）

属性：`rate`、`bits`、`channels`、`sample_width`、`offset`、`scale`、`format_tag`、`container`、`codec`、`duration`。

### 3.5 分段文档（`analyze_sections` 返回的 dict）

顶层键：`source`、`version`、`section_count`、`analysis`、`finalReport`；
`whole=True` 时另有 `wholeReport` 与 `reconcile`。

- `analysis`：`{"0": {"title", "range", "report"}}`，`report` 是 `to_dict` 结果；
- `finalReport`：汇总报告（`to_dict` 的全部字段 + `total_duration`、`sections`、`contrast`、`highlights`、`coverage`）；
- `coverage`：`audio_coverage`、`audio_duration`、`coverage_ratio`、`covered_duration`、`gaps`、`out_of_order`、
  `overlaps`、`span_duration`、`sum_duration`；
- `strict=True`：重叠 / 空隙 / 乱序直接抛 `mood.sections.SectionError`；不传则只记进 `coverage`；
- 段起点超出音频、或有效长度不足 0.5 秒也会抛 `SectionError`。

## 4. 子模块 API

### 4.1 相似度（`mood.fingerprint` / `mood.emotion_vector` / `mood.vectors`）

| 模块 | 名字 | 说明 |
| --- | --- | --- |
| `mood.fingerprint` | `DIMENSIONS = ('明亮度','谐波性','颗粒','起音','低频','能量','走向')` | 七维音色指纹 |
| | `fingerprint(features)` | 从 `AudioFeatures` 算指纹；静音/过短返回 `{}` |
| | `of(report)` | 从 `MoodReport` 或报告 JSON dict 取指纹 |
| | `similarity(a, b)` | 0~1；1 = 完全一致；无公共维度返回 `None` |
| | `differences(a, b, limit=None)` | `[{"dim", "delta"}]`，按差从大到小 |
| | `rank(target, candidates)` | `candidates=[(标签, 向量)]` → `[(标签, 分数)]`，分数降序 |
| `mood.emotion_vector` | `DIMENSIONS = ('效价', '唤醒')`；`of` / `similarity` / `differences` / `rank` | 两维 V/A 空间 |
| `mood.vectors` | `similarity(dimensions, left, right)`、`differences(dimensions, left, right, limit=None)`、`rank(dimensions, target, candidates)` | 两套向量共用的唯一度量口径（1 − 平均绝对差） |

### 4.2 描述层（`mood.descriptors`）

| 函数 | 说明 |
| --- | --- |
| `audio_descriptors(features, scope='track')` | 分档标签列表（`[{group, name, value, detail}]`）；含 `音色` / `节奏` / `和声` / `动态` / `能量` / `质感` 与 `频谱` / `信号` 两组物理描述（`noise_form` 已在 2.34.0 退役；2.41.0 起谐波性来自谱峰功率占比，平坦度归入频谱平坦度） |
| 档位表 | `HARMONIC_BANDS`、`FLATNESS_BANDS`、`PEAK_DENSITY_BANDS`、`CHROMA_SPREAD_BANDS`、`QUIET_FLATNESS_BANDS`、`CLIPPING_BANDS`、`PEAK_BANDS`、`DC_BANDS`、`SILENCE_BANDS` |
| `section_features(features)` | 段落的多维坐标（明亮度/颗粒/起音/低频/走向） |
| `timbre_axes(features)` | 六条音色轴（含能量） |
| `texture(features, limit=3, scope='track')` | 质地：`axes` / `signature` / `summary` / `qualifiers` |
| `timbre_summary(axes)` | 速写文字 |
| `group_by_source(items)` | 按来源分组 |

### 4.3 情绪层（`mood.emotion`）

`PROTOTYPES`（7 个原型，坐标为效价/唤醒度）、`compose(valence, arousal, ...)`（原型核 → `[(情绪, 占比)]`）、
`tags_for(...)`（只要标签名）；底层还有 `scene_scores`、`tag_profile`、`dominant` 等，一般不必直接调。

### 4.4 音频与格式（`mood.audiofile` / `mood.audio_errors` / `mood.wavfile`）

- `read_audio(...)` → `WavSource`；`parse_raw_spec(name, rate=44100, channels=1)` → 裸 PCM 规格 dict；
  `RAW_FORMATS`、`AUDIO_EXTENSIONS` 常量。
- 异常：`AudioError(ValueError)` 为基类；`UnsupportedFormat`、`WavFormatError`、`DecoderError`、
  `SectionError` 都派生自它；`mood.media.MediaError` 继承 `ValueError`。

### 4.5 分段（`mood.sections`）

`parse_sections(text)` / `load_sections(path)` / `analyze_sections(...)` / `SectionError`
（+ `check_coverage` 等内部函数）。文档里各段的 `title`、`start`、`end`、可选 `bpm`、`key` 由 `parse_sections` 给出。

### 4.6 帮助（`mood.help`）

`TOPICS`（主题字典）、`topics()`（主题 id 列表）、`get(topic)`（`{title, text}`）、
`text(topic)`（纯文本）、`render(topic)`、`render_topics()`。CLI 对应
`--list-help-topics` / `--help-topic TOPIC`。

## 5. 工具函数 API（`lib/tools/` 与 `lib/tools/dev/`，非 HTML）

导入方式：把 `<项目根>/lib` 放进 `sys.path` 后 `from tools import library, sections_gen, ...`；审计/素材类在 `tools.dev`（`from tools.dev import corpus_audit, tag_audit, make_demo_audio, synth`）。
每个工具都是「**核心函数 + `main(argv=None)` + `if __name__ == '__main__'`**」；
`main()` 是命令行入口（打印 stdout、可能写文件、出错走 `SystemExit`），要返回值请用核心函数。

| 工具 | 可直接调用的函数 |
| --- | --- |
| `tools.sections_gen` | `parse_time_signature(text)`、`parse_bars(text)`、`bar_seconds(bpm, num, den, bpm_note=None)`、`format_timestamp(seconds)`、`plan_sections(duration, bpm, time_signature='4/4', bars=None, names=None, tail_name='尾声', allow_tail=True, bpm_note=None, strict=False, uniform=False)` → `(sections, warnings)`、`render(sections, bpm=None, key=None)` → 文本 |
| `tools.library` | `scan(paths, max_seconds=None, audio_options=None, by='timbre')` → `(tracks, failed)`、`cluster(tracks, threshold=None, dimensions=..., by=None)` → 簇列表、`build_index(tracks, groups, failed, threshold, by='timbre')` → 索引 dict、`load_index(path)`、`write_index / write_csv / write_playlists`、`default_threshold(by)`、`vector_of(track, by)` |
| `tools.auto_sections` | `detect(features, duration, min_seconds=8.0, sigma=1.0)` → `(sections, boundaries, candidates)`、`prune_boundaries(sections, boundaries, min_confidence)` → `(sections, kept, merged)`、`attach_metadata(sections, src, include_bpm=True, include_key=True)`（给每段补自动 `bpm` / `key`，可分别关闭）、`render_text(sections, source, duration, params, merged=None)`、`build_document(source, duration, sections, boundaries, candidates, params, merged=None)`；半成品草稿加工：`load_draft(path)`、`parse_draft(text)`（保留标题/区间/已有元数据原文）、`fill_draft_metadata(entries, src, include_bpm=True, include_key=True)`（只补缺失的 bpm/key，返回未补全记录）、`render_refined_text(entries, source, duration, draft_path, skipped=None, program=..., include_bpm=True, include_key=True)`、`build_refined_document(source, duration, draft_path, entries, skipped=None, tool=..., include_bpm=True, include_key=True)`、`run_draft_mode(args, program=..., tool=...)`（`--draft` 分支的完整执行） |
| `tools.auto_sections_high_precision` | 高精度版：`detect` / `prune_boundaries` / `attach_metadata(..., include_bpm=True, include_key=True)` / `render_text` / `build_document`（参数额外含 `repeat_info`），加 `key_regions`、`attach_region_metadata(..., include_bpm=True, include_key=True)`、`refine_boundaries`、`harmonize_boundaries`；草稿补全复用标准版：`load_draft`、`parse_draft`、`fill_draft_metadata`、`render_refined_text`、`build_refined_document`（输出头程序名与 JSON `tool` 为高精度版；均支持 `--no-bpm` / `--no-key`） |
| `tools.dev.corpus_audit` | `load_rows(paths)`、`scan_files(root)`、`load_aliases(path)`、`match(files, rows, threshold=0.55, aliases=None)`、`measure(path, title, max_seconds=60.0, full=False)`、`render_text(document)`、`write_mapping(pairs, path)`；CLI 支持 `--jobs` / `--cache` |
| `tools.dev.audit_runner` | `cache_key(path, seconds, full)`、`load_cache(path)`、`save_cache(path, cache)`、`run_measures(tasks, worker, jobs=1, cache_path=None, progress=None, worker_spec=None)`；子进程分片执行 + 测量缓存 |
| `tools.dev.netease` | `parse_cookie`、`score_match` / `best_match` / `status_of`、`search(keyword, limit=10)`、`song_details(ids)`、`row_from_resolution`、`export_lines` / `export_rows`；CLI：`search` / `resolve` / `push` / `export` / `lists` / `doctor` |
| `tools.dev.netease_playlist` | `resolve_row(row, limit=10)`；CLI：`resolve INPUT --out ... [--cache ...]`、`download INPUT --dir ... [--cookie ...]` |
| `tools.dev.mtg_jamendo` | `load_meta_files(meta_dir, refresh=False, timeout=120, keys=None)`、`load_tracks(path, meta_path, license_path, min_duration=30, tag_prefix=None, min_tags=1)`、`row_tags(row)`、`build_tag_quotas(tracks, tags=None, target_total=1500, min_per_tag=20, max_per_tag=100)`、`select_tracks(tracks, tags=None, per_tag=20, max_per_artist=3, limit=0, tag_quotas=None)`、`download_track(row, directory, timeout=30, min_bytes=20000)`；CLI：`--metadata moodtheme|full`、`--tag-prefix`、`--min-tags`、`--balance-mode proportional|uniform`、`--target-total`、`--min-per-tag`、`--max-per-tag`、`--per-tag`、`--workers`（默认 4）、`--select-only`、`--log` |
| `instruments.inference` | `analyze_audio(path, model_path=None, window_seconds=10.0, hop_seconds=5.0, max_windows=0, aggregate="mean", min_confidence=0.5, top_k=5, include_windows=False, start=None, end=None, source=None, whitelist=None, blacklist=None, policy_path=None, min_window_support=0.5)`；滑窗推理、区间推理、黑白名单过滤、窗口支持率门槛、证据不足状态与组合解码 |
| `instruments.policy` | `parse_names(value)`、`load_policy(path)`、`resolve_policy(classes, whitelist=None, blacklist=None, policy_path=None)`、`is_allowed(name, policy)`；黑名单优先、未知类别报错 |
| `instruments.model` | `normalize(vector, mean, std)`、`forward(model, vector)`、`decode(model, probabilities, min_confidence=0.0)`、`load(path)`；输出 20 类 sigmoid 概率并按阈值解码为器乐组合 |
| `tools.dev.openmic_features_v2` | OpenMIC `instrument-features-v2` 缓存提取；CLI：`--manifest`、`--out`、`--jobs`、`--window-seconds`、`--hop-seconds`、`--max-windows`、`--limit`；输出 `openmic_features_v2.jsonl` |
| `tools.dev.instrument_training_experiments` | `load_dev_features`、`evaluate_dev`、`CONFIGS`；CLI：`--config`、`--epochs`、`--out`、`--dev-limit`；在 OpenMIC val/test + FSD dev 上比较训练策略候选，不使用 benchmark v1 |
| `instruments.features_v2` | `FEATURE_VERSION="instrument-features-v2"`、`FEATURE_NAMES`、`HIGH_FEATURES`、`feature_vector_v2`、`extract_windows_v2`、`extract_file_v2`；v1 42 维 + 12 维高采样率频谱特征，仅实验用 |
| `tools.dev.train_instruments` | `load_data`、`normalize_rows`、`evaluate`、`calibrate`、`train`；CLI：`--manifest`、`--features`、`--out`、`--hidden`、`--epochs`、`--batch-size`、`--lr`、`--l2`、`--seed`、`--limit` |
| `instruments.features` | `feature_vector(features)`、`descriptor_axes_from_vector(values)`、`window_specs(duration, window_seconds=10.0, hop_seconds=5.0, max_windows=0, start=None, end=None)`、`extract_windows(..., start=None, end=None, source=None)`、`extract_file(..., start=None, end=None, source=None)`、`aggregate_windows`；特征 schema `instrument-features-v1`（30 项基础量 + 12 维 chroma） |
| `tools.dev.instrument_robustness` | 校准、拒识/覆盖率、描述轴增益审计；CLI：`--manifest`、`--features`、`--model`、`--out`、`--hidden`、`--epochs`、`--limit`、`--skip-descriptor` |
| `tools.dev.instrument_descriptor_seeds` | 多随机种子基线/描述轴对比；CLI：`--manifest`、`--features`、`--out`、`--seeds`、`--epochs`、`--hidden` |
| `tools.dev.instrument_external_audit` | MTG 弱标签外部域诊断与长音频窗口一致性；`load_tag_map`、`load_audio_index`；CLI：`--meta`、`--audio-dir`、`--out`、`--limit`、`--seconds`、`--seed`、`--min-confidence`、`--min-window-support` |
| `tools.dev.instrument_external_download` | `plan_ranges(total_size, chunk_size, threads)`、`safe_join(base_dir, relative_path)`、`probe(url, timeout)`、`download_one(url, target, threads=4, chunk_size=1048576, timeout=60, retries=3, overwrite=False, quiet=False, probe_result=None)`、`load_tasks(manifest, out_dir, url_template=None, limit=0)`；CLI：`--manifest`、`--out-dir`、`--url-template`、`--threads`、`--file-workers`、`--chunk-size`、`--timeout`、`--retries`、`--limit`、`--overwrite`、`--quiet`；Range 可用时单文件分块多线程、文件顺序；Range 不可用时多文件线程回退；输出进度 |
| `tools.dev.instrument_external_calibration` | `logit`、`sigmoid`、`calibrate_probability`、`load_dev_manifest`、`build_probability_cache`、`masked_bce`、`choose_threshold`、`score_items`；在 FSD50K dev 上拟合温度与每类阈值，输出 `calibration_v1.json/.txt` |
| `tools.dev.instrument_external_calibration_eval` | `predict_file`、`evaluate_with_calibration`；在冻结 benchmark v1 上验收校准参数，输出 `instrument_external_calibration_eval.json/.txt` |
| `tools.dev.instrument_external_error_analysis` | `analyze_dataset(details, metric, mask_classes, limit=8)`；CLI：`--input`、`--out`；错误分析、FP/FN 类别排行、置信度对比、标签审计 |
| `tools.dev.instrument_external_benchmark` | `midi_programs(path)`、`map_midi_programs(programs)`、`load_fsd_labels(path)`、`load_slakh_expected(base_dir)`、`evaluate(rows, classes, mask_classes)`；CLI：`--fsd-dir`、`--fsd-labels`、`--slakh-dir`、`--model`、`--out`、`--slakh-seconds`、`--fsd-limit`、`--slakh-limit`；FSD50K/Slakh 外部 benchmark |
| `tools.dev.instrument_external_subset` | `read_fsd50k(eval_csv, metadata_csv=None, split="eval")`、`read_slakh(metadata_dir, include_stems=False, include_midi=True)`、`map_labels(labels)`、`select_balanced(rows, field, max_total, max_per_class, seed=42)`、`write_manifest(rows, path)`；CLI：`--fsd-eval-csv`、`--fsd-metadata-csv`、`--fsd-split`、`--slakh-metadata-dir`、`--out-dir`、`--fsd-max-total`、`--fsd-max-per-class`、`--slakh-max-tracks`、`--slakh-include-stems`、`--slakh-no-midi`、`--slakh-mb-per-track`、`--slakh-stems-mb-per-track`、`--seed`；Slakh 默认 mix+MIDI+metadata，不含 stems；只生成目标类清单，不下载音频 |
| `tools.dev.instrument_gating_sweep` | 置信度/窗口支持率多档位扫描；`_predictions`；CLI：`--manifest`、`--features`、`--model`、`--meta`、`--audio-dir`、`--out`、`--limit`、`--seconds`、`--seed`、`--confidence-levels`、`--support-levels` |
| `tools.dev.openmic_data` | `load_openmic`、`make_splits`、`prepare(openmic_dir, out_dir, seed=42, val_ratio=0.15, limit=0)`；CLI：`--openmic-dir`、`--out`、`--seed`、`--val-ratio`、`--limit` |
| `tools.dev.openmic_features` | `extract_one`；CLI：`--manifest`、`--out`、`--jobs`、`--window-seconds`、`--hop-seconds`、`--max-windows`、`--limit`；JSONL 断点缓存 |
| `tools.dev.mtg_baseline` | `reaudit(tracks, out_dir, seconds, full, jobs=4, chunk_size=50)`；CLI：`--out`、`--jobs`、`--chunk-size`；用当前引擎重算旧 313/303 首的 60 秒与整首审计基线 |
| `tools.dev.mtg_stage4` | `load_features(path)`、`load_records(master_path, features)`、`epic_conditions(features)`、`evaluate(...)`；CLI：`--audit`、`--features`、`--out`；冻结史诗感规则外部验证，不改阈值 |
| `tools.dev.mtg_stage3` | `load_success`、`select_sample(rows, size=36, seed=42)`、`run_track(row, out_dir, no_metadata=False)`、`summarize(rows, results, tolerances)`；CLI：`--audit`、`--out`、`--sample-size`、`--seed`、`--no-metadata`、`--prepare-only`；抽样运行自动分段 + `--whole` 对账 |
| `tools.dev.mtg_stage2` | `load_mtg_records(audit_dir)`、`pair_auc(records, space="timbre", seed=42, max_between=50000)`、`cluster_quality(records, by, threshold, seed=42)`；CLI：`--audit`、`--out`、`--thresholds`、`--max-between`、`--seed`；输出同/跨标签 AUC 与库模式门槛质量 |
| `tools.dev.mtg_audit` | `build_master(data_dir, out_dir, hash_audio=True, limit=0)`、`measure(path, title, max_seconds=60.0, full=False)`、`summarize_tracks(tracks)`、`run_audit(master, out_dir, seconds=60.0, jobs=4, chunk_size=100)`；CLI：`--data-dir`、`--out`、`--seconds`、`--jobs`、`--chunk-size`、`--prepare-only`、`--audit-only` |
| `tools.dev.train_labels` | `load_task_rows`、`assign_artist_splits`、`prepare_datasets`、`feature_vector`、`extract_one`、`run_feature_extraction`、`train_softmax`、`train_sigmoid`、`calibrate_thresholds`；CLI：`--data-dir`、`--single-manifest`、`--multi-manifest`、`--out`、`--jobs`、`--seconds`、`--full`、`--prepare-only` |
| `tools.dev.mtg_jamendo_repair` | `plan_repair(rows, tracks, max_per_artist=3)`、`take_candidates(tag, gap, pool, pointer, used, artist_counts, max_per_artist)`、`repair_progress_line(replaced, initial_gaps, failed_attempts, elapsed, round_index, current)`；CLI：`--dir`、`--metadata moodtheme|full`、`--tag-prefix`、`--min-tags`、`--dry-run`、`--workers`、`--max-rounds`、`--log`；按同标签未使用候选替换失败曲目 |
| `tools.dev.tag_audit` | `load_document(path)` → `(reports, final)`、`load_reports(path)`、`audit(reports, final=None)` → 结果 dict、`render_text(result, source='')` |
| `tools.dev.make_demo_audio` | `main()`（无参数，固定写 `<项目根>/data/sample_audio` 与 `data/sample_sections`） |
| `tools.compact_json` | `compact(data, profile='lean')` → 新对象（分段文档 / 单曲报告 / 报告数组）、`trim_report(report, profile='lean', keep=())`、`encode(data, pretty=False)` → 文本、`default_out(path, use_gzip=False)`、`main(argv=None)`；档位 `full`（只去空白）/ `lean`（去明细）/ `mini`（只要结论） |
| `tools.dev.synth` | `write_wav(path, samples, rate=8000, channels=1)`、`chord_track(rate=8000, duration=10.0, notes=..., bass=..., bpm=120.0, amplitude=..., decay=..., partials=..., peak=...)`、`silence(rate=8000, duration=1.0)`、`demo_tracks(rate=8000)` |

### 5.1 两步式调用（与 CLI 同源）

```python
import sys; sys.path.insert(0, "<项目根>/lib")
from tools import sections_gen, library

sections, warnings = sections_gen.plan_sections(96, 128, bars=[4, 4, 8, 8, 8])
text = sections_gen.render(sections, bpm=128, key="Gm")     # 与 --embed-bpm --embed-key 同结果

tracks, failed = library.scan(["a.wav", "b.wav"], max_seconds=5.0)
groups = library.cluster(tracks)
index = library.build_index(tracks, groups, failed, library.default_threshold())
```

注意：`scan` 返回的是 `(tracks, failed)`，`plan_sections` 返回 `(sections, warnings)`，`detect` 返回
三元组、`prune_boundaries` 返回三元组——都是"先算再渲染"的两/三步式；`main()` 只是把它们串起来。

## 6. 典型流程

```python
import json, sys
sys.path.insert(0, "<项目根>/lib")

from mood import analyze_audio, analyze_sections, parse_sections
from mood import fingerprint, emotion_vector, report as report_mod

# 1) 单曲 → 对象 / JSON
report = analyze_audio("track.wav", max_seconds=30, bpm=96, key="Am")
print(report.dominant, report.audio["key_source"])          # manual
data = report_mod.to_dict(report, "track.wav")
print(json.dumps(data, ensure_ascii=False)[:80])

# 2) 分段 → 文档
sections = parse_sections("前奏=0:00-0:12\n主歌=0:12-0:32\n尾声=0:32-0:48")
doc = analyze_sections("demo.wav", sections, whole=True)
print(doc["section_count"], doc["finalReport"]["dominant"], doc["reconcile"]["agreement"])

# 3) 相似度排名
pool = [("a", analyze_audio("a.wav")), ("b", analyze_audio("b.wav"))]
ranked = fingerprint.rank(fingerprint.of(pool[0][1]),
                          [(k, fingerprint.of(r)) for k, r in pool])
print(ranked[:3])

# 4) 手动覆盖
r2 = analyze_audio("track.wav", bpm=68, key="Gm")
print(r2.audio["tempo_source"], r2.audio["key_source"])     # manual manual
```

## 7. 限制与注意事项

- **没有打包**：不能 `pip install`，`import mood` 前要 `lib` 在 `sys.path`（`PYTHONPATH=<根>/lib` 最省事）。
  加 `pyproject.toml` 属于另一项工作（见 `ROADMAP.md` 的开放接口讨论）。
- `tools` 是顶层包名（`lib/tools/`），与别的项目里的 `tools` 可能撞名；如需分发建议收进 `mood.tools`。
- `tools.*.main(argv=None)` 会打印并可能写文件、抛 `SystemExit`；库调用请用核心函数。
- 默认数据路径依赖项目根：`tools.dev.corpus_audit` 默认读 `<根>/data/corpus/seed_queries_v2.csv`，
  `tools.dev.make_demo_audio` 固定写 `<根>/data/...`；纯函数调用时显式传路径即可绕开。
- 版本号唯一来源：`lib/mood/version.py` → `mood.__version__`；报告/文档顶层都带 `version`。
- 测试：`python -m unittest discover -s tests -t .`（562 项，其中直接调用本文多数函数）；
  一条命令跑全部：`python dev/run_checks.py`。

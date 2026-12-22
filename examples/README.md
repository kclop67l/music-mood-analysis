# examples · 项目功能巡览

这里把项目里每个能用起来的功能都跑了一遍：**37 个示例、一条命令全跑完**，产物落在 `examples/output/`。

```bash
python examples/make_assets.py     # 只需一次：生成素材（可重复执行，字节级确定）
python examples/run_examples.py    # 跑全部示例，打印 PASS/FAIL 表
```

`run_examples.py` 会先自动生成素材，再逐条执行、把每条命令的 stdout/stderr 存成
`output/<编号>.log`，最后写一份 `output/summary.json`。任何一条失败都会写明原因并以退出码 1 结束，
所以它同时是**功能冒烟测试**。默认每次重建 `output/`，想保留上一次的产物加 `--keep`。

素材全部用 `lib/tools/dev/synth.py` 现场合成（8 kHz / 单声道 / 16 bit）：

| 文件 | 内容 |
| --- | --- |
| `audio/bright.wav` | 72 秒 · C 大调 · 144 BPM · 明亮响亮（比默认 60 秒窗口长，用来演示 `--full`） |
| `audio/dark.wav` | 24 秒 · A 小调 · 58 BPM · 暗淡安静 |
| `audio/noise.wav` | 16 秒 · 无调性噪声铺底（定长 LCG，可复现） |
| `audio/demo.wav` | 48 秒 · 安静前奏 → 明亮主体 → 安静尾声（分段/动态用） |
| `audio/raw.pcm` | bright 的前 6 秒，s16le 单声道 8 kHz（裸 PCM 用） |
| `corpus/audio/*.wav` | 3 首 12 秒"语料"，文件名按"歌手 - 歌名"起（语料审计用） |

---

## 1. 单曲分析

| # | 功能 | 命令 | 看什么 |
| --- | --- | --- | --- |
| 01 | 文本报告 | `python lib/main.py examples/audio/bright.wav` | 效价/唤醒/能量/置信、音频特征、描述特征、线索 |
| 02 | JSON | `python lib/main.py examples/audio/bright.wav --json` | 顶层 `version`、`audio.key` / `key_source`，可直接喂 `viewer.html` |
| 03 | Markdown | `python lib/main.py examples/audio/bright.wav -m` | `## 音频特征` 表格 |
| 04 | 分析窗口 | `--json --seconds 10` | `audio.analyzed_seconds ≤ 10`（默认窗口是 60 秒） |
| 05 | 整首 | `--json --full` | 72 秒全都分析（默认只到 60 秒，所以这条能看出差别） |
| 06 | 指定区间 | `--json --start 8 --end 16` | `segment_start = 8`、时长 8 秒 |
| 07 | 手动 BPM | `--json --bpm 96` | `tempo_source = manual`、`tempo_bpm = 96`，自动检测值留在 `tempo_detected` |
| 08 | 手动调性 | `--json --key Am` | `key_source = manual`、`key = A 小调`，自动判定值留在 `key_detected` |
| 09 | 等分分段 | `--json --segments 4` | `segments` 4 条，整曲标签由各段标签分布决定 |
| 24 | 裸 PCM | `examples/audio/raw.pcm --raw-format s16le --raw-rate 8000 --json` | 没有容器头也能读 |
| 25 | 内置示例 | `python lib/main.py --demo` | 跑 `data/` 下的示例素材 |
| 26 | 版本 | `python lib/main.py --version` | `lib/mood/version.py` 是唯一来源 |
| 34 | 物理描述 | `python lib/main.py examples/audio/noise.wav --json` | `谐波性`=`频谱很平`、`谱峰密集`、`音级分散`、`安静处平坦`；速写写「频谱平坦」 |

## 2. 结构化分段（`--struct`）

| # | 功能 | 命令 | 看什么 |
| --- | --- | --- | --- |
| 10 | 基本分段 | `python lib/main.py examples/audio/demo.wav --struct examples/drafts/01-basic.sections.txt --out examples/output/10-struct.json` | 逐段报告 + `finalReport` 汇总 |
| 11 | 段内 bpm / key | 同上，换成 `02-bpm-key.sections.txt` | 第一段 60 BPM、第二段 C 大调、第三段 132 BPM + A 小调；行内参数可省略逗号 |
| 12 | 重叠与空隙 | 同上，换成 `03-overlap-gap.sections.txt` | 终端告警 + `finalReport.coverage` 里的 overlaps/gaps，覆盖按时间轴加权 |
| 13 | 严格分区 | 加 `--strict-sections` | **预期失败**：退出码 2，提示重叠/空隙 |
| 14 | 全曲参照 | 加 `--whole` | `wholeReport` + `reconcile`；`finalReport` 一个字段都不变（只对账、不融合） |

草稿写在 `examples/drafts/`，可以直接用 `lib/tools/sections_editor.html` 打开编辑。

## 3. 相似度与库模式

| # | 功能 | 命令 | 看什么 |
| --- | --- | --- | --- |
| 15 | 音色指纹 | `python lib/main.py examples/audio/bright.wav examples/audio/dark.wav --similar` | 七维指纹的最近邻与差异项 |
| 16 | 情绪向量 | 同上加 `--by mood` | 换成两维 V/A 空间 |
| 17 | 库模式 | `python lib/tools/library.py examples/audio --csv … --m3u …` | LEADER 聚类 + 索引 JSON + CSV + 每簇一个 M3U |
| 18 | 库模式（情绪） | 加 `--by mood` | 同一批音频按情绪空间重新聚类 |
| 27 | 从索引重聚类 | `--from-index examples/output/17-library.json --by mood` | 不重扫音频，直接换空间 |

17 的产物：`output/17-library.json`（索引）、`17-library.csv`（表格）、`17-m3u/cluster-NN.m3u`（歌单）。

## 4. 分段工具链

| # | 工具 | 命令 | 看什么 |
| --- | --- | --- | --- |
| 19 | 自动分段草稿 | `python lib/tools/auto_sections.py examples/audio/demo.wav --json …` | 猜边界、给置信度、备选边界（**默认门槛 0.15**，弱边界并掉）；输出 `--struct` 兼容文本 |
| 20 | 更粗/更细的门槛 | 加 `--min-confidence 0.2`（默认 0.15；传 `0` 全量导出） | 弱边界不导出、两侧的段合并，`merged` 里逐条交代并到哪一段 |
| 21 | 按小节生成文本 | `python lib/tools/sections_gen.py --duration 96 --bpm 128 --bars 4,4,8,8,8 --embed-bpm --key Gm --embed-key` | 时间按小节算，`bpm=` / `key=` 写进每一行 |
| 23 | 标签审计 | `python lib/tools/dev/tag_audit.py examples/output/10-struct.json` | 场景隶属度、标签覆盖率、频次 |
| 35 | 加工半成品草稿 | `python lib/tools/auto_sections.py examples/audio/demo.wav --draft examples/drafts/04-partial-meta.sections.txt --json …` | 标签、区间与已有 bpm/key 原样保留，只补缺失字段；`sections[].added` 记每段补了什么 |
| 36 | 高精度自动分段 | `python lib/tools/auto_sections_high_precision.py examples/audio/demo.wav --json …` | 边界精修 / 重复段落一致性 / 稳定 bpm/key 默认开启；草稿头标明高精度版 |
| 37 | 高精度版补全草稿 | 同上加 `--draft examples/drafts/04-partial-meta.sections.txt` | 与标准版同一套补全逻辑，`--json` 的 `tool` 为 `auto_sections_high_precision` |

19/20/35/36/37 的草稿可以直接跑（35/37 分别是标准版 / 高精度版把半成品草稿 `examples/drafts/04-partial-meta.sections.txt` 经 `--draft` 补全后的结果）：

```bash
python lib/main.py examples/audio/demo.wav --struct examples/output/19-auto.sections.txt --out auto.json
```

## 5. 语料审计（自带小语料）

```bash
python lib/tools/dev/corpus_audit.py --dir examples/corpus/audio \
    --corpus examples/corpus/seed_queries.csv \
    --out examples/output/22-audit.json --mapping examples/output/22-mapping.csv
```

`examples/corpus/audio/` 里 3 个文件的命名是"歌手 - 歌名"，和 `seed_queries.csv` 的三行语料对上；
审计会做归一化模糊匹配，输出逐首测量值 + 各 stratum 统计 + 匹配表。放一个对不上语料的文件进去，
它会出现在"未匹配"列表里，而不是被静默丢掉。

## 6. 作为库使用（Python API）

| # | 文件 | 演示什么 |
| --- | --- | --- |
| 28 | `examples/py/library_usage.py` | 最小用法：`analyze_audio` / `analyze_sections` / `parse_sections` + 两套向量相似度 |
| 29 | `examples/py/api_core.py` | `mood.__all__` 全部 13 个名字：`analyze_audio` 各参数、`extract` / `read_audio` / `analyze_features`、裸 PCM、分段（`strict` / `whole`）、`compose` / `tags_for` / `PROTOTYPES`、`descriptors`、`to_dict` / `render_*` |
| 30 | `examples/py/api_similarity.py` | `fingerprint` / `emotion_vector` / `vectors` 的 `of` / `similarity` / `differences` / `rank`，以及“无公共维度返回 `None`” |
| 31 | `examples/py/api_tools.py` | `lib/tools`（+ `lib/tools/dev`）的函数式入口：`plan_sections → render`、`scan → cluster → build_index`、`prune_boundaries` / `render_text` / `build_document`、`parse_draft` / `fill_draft_metadata` / `render_refined_text`、`match` / `measure`、`tag_audit`、`synth` |

```bash
python examples/py/library_usage.py     # 28
python examples/py/api_core.py          # 29
python examples/py/api_similarity.py    # 30
python examples/py/api_tools.py         # 31
```

完整的 API 参考（含 tools 的函数式入口）在项目根的 [API.md](../API.md)。

## 7. JSON 提纯 / 压缩

| # | 功能 | 命令 | 看什么 |
| --- | --- | --- | --- |
| 32 | 提纯（lean） | `python lib/tools/compact_json.py examples/output/14-whole.json --out examples/output/32-compact.json` | 去掉 `descriptors` / `audio.cues` 等明细，文件显著变小，结论与 `finalReport.sections` 保留 |
| 33 | 提纯 + gzip（mini） | 加 `--profile mini --gzip` | 只留结论（无 `audio` / `wholeReport`），`.json.gz` 可直接再读入 |

档位与体积对照见 README 的「JSON 提纯与压缩」一节。

## 8. 三个 HTML 工具（不在命令里跑）

| 工具 | 用法 |
| --- | --- |
| `lib/tools/viewer.html` | 打开后把任意报告 JSON（02 的输出、10/14 的分段文档）拖进去 |
| `lib/tools/player.html` | 打开后载入 `examples/audio/demo.wav` 和 `examples/output/10-struct.json`（先跑第 10 条），播放时下方自动显示当前段的分析；点段落地图色块可跳转 |
| `lib/tools/sections_editor.html` | 打开后**拖入** `examples/audio/demo.wav` 和 `examples/drafts/01-basic.sections.txt`，在时间轴上改标签、导出草稿 |

两个都是单文件、无依赖，双击即可。

# 音频情绪分析（纯代码逻辑实现）

输入一段音频，输出它的**情绪坐标**、**情绪类别**、**细分标签**、**使用场景**与**判断依据**。
默认情绪分析链路全部是 Python 标准库写的确定性规则；3.0.0 起新增可选、默认关闭的纯 Python 器乐多标签模型，项目仍然没有第三方 Python 依赖、不联网。
桌面 GUI（根目录 `gui.py`）是唯一的可选项，需要 PyQt5；不用 GUI 时项目仍零依赖。
FFT、自相关、调性轮廓、WAV/AIFF/AU 解码全部自己实现，同样的输入永远得到同样的输出。

- 运行环境：Python 3.8+
- Python 依赖：无（只有 `gui.py` 可选依赖 PyQt5）
- 版本：3.5.2（更新日志见 [CHANGELOG.md](CHANGELOG.md)）
- 支持素材：音频（WAV / AIFF / AU / 裸 PCM 原生支持；MP3 / FLAC / M4A / OGG 走本机 ffmpeg 转码）
- 2.0.0 起只做音频分析；歌词与融合路径已归档到 [`archive/lyrics/`](archive/lyrics/README.md)

三层输出，互不污染：

- **情感层**：效价 / 唤醒度 / 主导情绪，带总置信度、分维度把握、"两强并列"判定
- **描述层**：音色、节奏、和声、动态、质感（紧张度）、能量——只回答"这是什么"，不参与情绪计算；
  并派生出**音色速写**（一句人话）与**质地标签**（三个词）。其中「动态 · 走向」只说
  **响度在怎么变**（持续上升 / 持续下降 / 平稳 / 起伏），**不判段落角色**（build / drop 需要
  和声、配器、段落边界一起看，不在纯音频的证明范围内）
- **证据层**：音频线索、逐段情绪、标签分布、场景依据，每条结论都能追到具体特征值
- **器乐层（可选，默认关闭）**：`--instruments` 开启 OpenMIC 20 类多标签器乐识别，支持整曲、段落级组合、黑白名单；不参与情绪计算

## 快速开始

```bash
# 纯音乐
python lib/main.py data/sample_audio/sad_slow.wav
python lib/main.py data/sample_audio --json          # 批量

# 压缩格式：本机有 ffmpeg 就会自动转码，没有会给出安装提示
python lib/main.py 一首歌.mp3
python lib/main.py 专辑目录/                          # 目录里 mp3/flac/m4a 混着也行

# 裸 PCM（没有文件头，必须显式给格式）
python lib/main.py 录音.pcm --raw-format s16le --raw-rate 44100 --raw-channels 2

# 时长：默认分析前 60 秒（这是默认值，不是上限）
python lib/main.py 一首五分钟的歌.mp3
python lib/main.py 一首五分钟的歌.mp3 --full          # 分析整首
python lib/main.py 一首五分钟的歌.mp3 --seconds 30    # 自定义默认窗口

# 只分析某一段：显式区间不受 60 秒限制
python lib/main.py 一首歌.mp3 --start 75 --end 190

# 自动节拍检测不准时，手动指定 BPM（切分音、慢歌、自由节奏常被检成一半或两倍）
python lib/main.py 慢歌.mp3 --bpm 68

# 调式判定不准时，手动指定调性（写法：根音 + 可选的大/小调后缀）
python lib/main.py 一首歌.mp3 --key Gm

# 把分析范围均分成 4 段，各给一份情绪小结
python lib/main.py 一首歌.mp3 --segments 4

# 按结构化文本分段（每行 "标题=起始-结束"），逐段分析后写入 JSON
python lib/main.py data/sample_sections/段落对比.wav \
    --struct data/sample_sections/段落对比.sections.txt --out result.json

# 只知道每段多少小节？先生成分段文本
python lib/tools/sections_gen.py --duration 96 --bpm 128 --bars 4,4,8,8,8 > 分段.txt
```

想先造示例音频（用标准库合成，不需要任何外部素材）：

```bash
python lib/tools/dev/make_demo_audio.py
```

## 帮助主题

详细说明集中在 `lib/mood/help.py`，可按主题查询：

```bash
python lib/main.py --list-help-topics
python lib/main.py --help-topic valence
python lib/main.py --help-topic auto_sections
```

GUI 顶栏的「帮助」按钮可浏览全部主题；各功能分组悬停显示对应帮助。Python 调用：
`from mood import help as help_mod; help_mod.text("valence")`。

## 一键示例（`examples/`）

`examples/` 把项目里每个能用起来的功能都串成了**37 个可执行示例**，素材现场合成、产物落到
`examples/output/`：

```bash
python examples/make_assets.py     # 生成素材（确定性，可重复）
python examples/run_examples.py    # 跑全部示例，打印 PASS/FAIL 表
```

覆盖：单曲报告（文本 / JSON / Markdown）、分析窗口与 `--full`、`--start/--end`、手动 `--bpm`
与 `--key`、`--segments`、`--struct`（含段内 bpm/key、重叠/空隙、`--strict-sections`、`--whole`）、
`--similar`（音色 / 情绪）、库模式（聚类 / CSV / M3U / `--from-index`）、`lib/tools/auto_sections.py`
（含 `--min-confidence`）、`lib/tools/sections_gen.py`、`lib/tools/dev/corpus_audit.py`（自带小语料）、
`lib/tools/dev/tag_audit.py`、`lib/tools/compact_json.py`（JSON 提纯/压缩）、裸 PCM、`--demo`、物理描述（`noise.wav` → 谐波稀疏 / 频谱很平 / 谱峰密集 / 音级分散 / 安静处平坦），以及 4 个纯 Python API 的例子（`examples/py/`）。

`run_examples.py` 同时是冒烟测试：每条命令都断言退出码与产物字段（其中一条是**预期失败**的严格模式），
失败即以退出码 1 结束。目录与逐条说明见 [examples/README.md](examples/README.md)。

## 支持哪些音频格式

分两层，都是"能读就自己读，读不了才借外力"：

| 格式 | 支持方式 | 说明 |
| --- | --- | --- |
| `.wav` PCM 8/16/24/32 bit | 原生（纯标准库） | 立体声自动混单声道 |
| `.wav` IEEE float 32/64 bit | 原生 | |
| `.wav` µ-law / A-law | 原生 | 电话录音常见 |
| `.wav` WAVE_FORMAT_EXTENSIBLE | 原生 | 按子格式解析 |
| `.aiff` / `.aifc`（PCM、sowt、float、µ-law、A-law） | 原生 | macOS 录音常见 |
| `.au` / `.snd`（µ-law、A-law、PCM、float） | 原生 | 老式 Unix 音频 |
| `.pcm` / `.raw` 裸 PCM | 原生 | 需要 `--raw-format` 指明布局 |
| `.mp3` / `.flac` / `.m4a` / `.mp4` / `.aac` / `.ogg` / `.opus` / `.wma` / `.wv` / `.amr` / `.ac3` | 本机 ffmpeg 转码 | 标准库没有解码器，交给 ffmpeg 解成 PCM |

转码只发生在"把压缩流还原成 PCM"这一步，之后的特征提取与情绪判断仍然是同一套纯 Python 逻辑。
找不到 ffmpeg 时不会静默降级，而是明确告错：

```
无法解码 song.mp3（识别为 MP3）：本机没有找到 ffmpeg。安装 ffmpeg 后本程序会自动转码，
或用 --decoder 指定 ffmpeg 路径；也可以先手动转成 WAV：ffmpeg -i "song.mp3" "out.wav"
```

相关开关：

| 参数 | 作用 |
| --- | --- |
| `--full` | 分析整首（默认只分析前 60 秒） |
| `--bpm N` | 手动指定 BPM，覆盖自动节拍检测（20~400，超出直接报错） |
| `--key KEY` | 手动指定调性，覆盖自动判定：`C`、`Am`、`F#m`、`Bb`、`Db 大调` 都认 |
| `--start` / `--end` | 只分析音频的这一段（秒），**长度不受 60 秒限制**；`--end` 超出时长会自动截到结尾 |
| `--segments N` | 把分析范围均分成 N 段，逐段给完整报告，并按与 `--struct` 相同的规则汇总 |
| `--similar` | 比较多个文件的相似度（需要 ≥2 个音频），输出最近邻排序；配 `--json` 输出相似度文档 |
| `--by timbre\|mood` | `--similar` 用哪套向量：`timbre` 音色指纹（默认）、`mood` 情绪向量（V/A 侧） |
| `--struct PATH` | 按结构化文本分段分析，输出逐段报告 + 综合结论的 JSON；PATH 写 `-` 表示从标准输入读草稿（不必落盘） |
| `--out PATH` | `--struct` 的 JSON 输出路径（默认 `<音频名>.sections.json`）；写 `-` 表示输出到标准输出、不写文件（摘要走 stderr）；可视化用 `lib/tools/viewer.html`，边听边看用 `lib/tools/player.html` |
| `--strict-sections` | `--struct` 的分段必须严格分区：重叠 / 空隙 / 乱序都直接报错 |
| `--whole` | `--struct` 时额外做一次**整首单次分析**，与分段汇总对账（不改 `finalReport`，不合并标签） |
| `--decoder PATH` | 指定 ffmpeg/avconv 路径（默认在 PATH 里找） |
| `--no-transcode` | 禁用外部转码，只接受标准库能直接解码的格式 |
| `--raw-format s16le\|u8\|f32le\|…` | 把输入当裸 PCM 读，可选 `s16le s16be s24le s32le u8 s8 f32le f32be f64le` |
| `--raw-rate` / `--raw-channels` | 裸 PCM 的采样率与声道数 |
| `--version` | 打印版本号 |

区间的确定顺序是：**显式 `--start/--end` > `--full` > `--seconds` > 默认 60 秒**。

## 输出示例

```
════════════════════════════════════════════════════════════════════
 音乐情绪分析 · sad_slow
════════════════════════════════════════════════════════════════════
 文件     data/sample_audio/sad_slow.wav
 音频     10.0 秒（分析 10.0 秒）· 8000 Hz · 单声道 · WAV PCM 16 bit
────────────────────────────────────────────────────────────────────
 效价    -0.66     负向          ██░░░░░░░░
 唤醒    0.11      低唤醒        █░░░░░░░░░
 能量    0.41      中等          ████░░░░░░
 强度    0.11      情绪密度      █░░░░░░░░░
 置信    0.74      中            ███████░░░
────────────────────────────────────────────────────────────────────
 音频特征
   速度       58 BPM · 节拍稳定 0.55 · 起音 0.9 次/秒
   响度       -26.9 dBFS · 动态范围 0.2 dB
   音色       质心 272 Hz · 高频占比 1% · 过零 452 次/秒
   调式       A 小调 · 明确度 0.75
   线索       速度↓唤醒 · 起音密度↓唤醒 · 响度↓唤醒 · 音色↓正向 · 调式↓正向 · 整曲动态窄
────────────────────────────────────────────────────────────────────
 描述特征（不参与情绪计算）
   音色         暗淡 · 干净 · 厚重 · 谐波丰富 · 中性起音  质心 272 Hz；过零 452 次/秒；低频占比 49%；谱峰功率占比 0.60（20~2000 Hz）；上升 47 ms
   节奏         律动稳定 · 极慢       节拍稳定度 0.55；58 BPM
   和声         调性明确              A 小调 · 明确度 0.75
   动态         动态窄 · 偏轻 · 平稳  整曲动态 0.2 dB；-26.9 dBFS；响度整体斜率 -0.04 dB/秒
   能量         中等                  响度 -26.9 dBFS · 起音 0.9 次/秒 · 低频 49%
   质感         松弛                  过零 452 次/秒 · 通量 0.20
   频谱         频谱集中 · 谱峰稀疏 · 音级集中 · 安静处干净  谱平坦度 0.028；7 个/帧（20~2000 Hz）；音级分散度 0.66（0 单一 · 1 均匀）；最安静 20% 帧 · 谱平坦度 0.00
   信号         无削波 · 余量充足 · 正常 · 几乎无静音 · 单声道  满幅样本 0.00% · 峰值 -13.2 dBFS；峰值 -13.2 dBFS；均值 +0.0002（占满幅 +0.02%）；低于 -60 dBFS 的包络帧 0.0%；1 声道
────────────────────────────────────────────────────────────────────
 主导情绪  伤感
 标签把握  1.00（次选 紧张 16%）
 维度把握  效价 0.82 · 唤醒 0.71
 音色速写  音色偏暗，音高清晰，低频厚重。
 质地标签  谐波丰富 · 动态窄 · 极慢
 情绪象限  低唤醒 · 负向
 音乐标签  #伤感 #抒情 #紧张
 情绪构成  伤感 84.3% · 紧张 15.7%
 效价分布  正向 17% · 负向 83% · 中性 0%
────────────────────────────────────────────────────────────────────
 结论      整体负向、低唤醒，以伤感为主（A 小调 · 10.0 秒音频 · 58 BPM）。
────────────────────────────────────────────────────────────────────
```

同一首歌转成 MP3 后，报告会自己标出走了转码：

```
 音频     10.0 秒（分析 10.0 秒）· 5512 Hz · 单声道 · 转码 WAV PCM 16 bit（原格式 MP3）
```

内置示例的整体判定：

| 示例 | 效价 | 唤醒 | 能量 | 主导情绪 | 置信度 |
| --- | --- | --- | --- | --- | --- |
| happy_fast.wav | +0.32 | 0.60 | 0.48 | 激昂（混入 平静） | 0.77 |
| sad_slow.wav | -0.66 | 0.11 | 0.41 | 伤感 | 0.74 |

其中 `happy_fast.wav` 转成 mp3 / flac / m4a / ogg 后结论保持一致（效价波动 < 0.02，主导情绪相同），
这条有专门的测试守着——**换容器不能换情绪**。

## 结构化分段分析（`--struct`）

有些素材本身就是分段的（前奏 / 主歌 / 副歌 / 尾奏），整首平均会把段间差异抹平。
给一份"标题=区间"的文本，程序会逐段分析并给出跨段对比。

```
# 注释行以 # 开头，空行忽略
intro=0:00-0:12.1, bpm=120
主歌=0:12.1-0:32.5, key=Gm
副歌=0:32.5-1:01.44, bpm=125 key=G
```

时间写法：`秒`（12.5）、`分:秒`（0:12.5）、`时:分:秒`（1:02:03）；
区间分隔符支持 `-` `–` `—` `~`。文件带 BOM 也能读（Windows 记事本存盘常见）。

区间后面的 `, bpm=120` 是**段内速度覆盖**、`, key=Gm` 是**段内调性覆盖**（根音 + 可选的大/小调后缀），
优先级都是"段内 > 命令行 > 自动"：

```
段内 bpm  >  命令行 --bpm  >  自动检测
段内 key  >  命令行 --key  >  自动判定
```

参数之间用逗号分隔，逗号可以省略（`, bpm=125 key=G` 与 `, bpm=125, key=G` 等价）。
写了 bpm 的段会用它计算速度线索，报告里标注"手动指定"，自动检测值仍留在
`report.audio.tempo_detected` 里；没写 bpm 的段回落到 `--bpm`，再回落到检测值。
调性同理：手动指定时 `report.audio.key_source` 是 `manual`、`key_detected` 留自动判定值，
`mode_strength` 抬到 0.75 的下限（检测值另存 `mode_strength_detected`）——
调式是效价的主线索（权重 0.62），所以**手动改调性会实打实改变效价**。
不认识的参数（比如 `, tempo=120`）会带着行号报错，而不是被静默忽略。

段内 bpm 直接进唤醒度（权重 0.34），所以**按旧报告复现分析时必须把每段的 bpm 带回来**：
如果统一写成同一个值，速度线索被抹平，`viewer.html` 的唤醒度曲线会明显变平，
"留白段落突然减速"这类起伏就看不见了。

### 用乐段生成分段文本（`lib/tools/sections_gen.py`）

只知道"每个乐段多少小节"时，不用手算时间：

```bash
python lib/tools/sections_gen.py --duration 96 --bpm 128 --time 4/4 \
    --bars 4,4,8,8,8 --names 引子,主歌,预副歌,副歌,间奏

# 已知调性、想让分段文本自带 key：
python lib/tools/sections_gen.py --duration 96 --bpm 128 --bars 4,4,8,8,8 \
    --key Gm --embed-key --embed-bpm
```

```
引子=0:00-0:07.5
主歌=0:07.5-0:15
预副歌=0:15-0:30
副歌=0:30-0:45
间奏=0:45-1:00
尾声=1:00-1:36
```

一小节的秒数 = `拍数 × (BPM 所指音符 / 拍号分母) × 60 / BPM`。默认 BPM 按拍号分母计
（4/4 是四分音符，6/8 是八分音符）；6/8 里习惯用附点四分音符数拍时加 `--bpm-note 4`。

| 参数 | 作用 |
| --- | --- |
| `--duration` / `--bpm` / `--time` | 音频时长（秒）、速度、拍号（默认 4/4） |
| `--bars` | 各乐段小节数，逗号或空格分隔，支持 `8x2` 这样的重复 |
| `--uniform` | 把 `--bars` 当成重复单元，按同一乐段长度铺满整段时长 |
| `--names` | 乐段标题；省略时用"乐段 1、乐段 2…"，重名会自动编号 |
| `--tail-name` / `--no-tail` | 补足剩余时长的那一段的标题（默认"尾声"）；`--no-tail` 不补，留下空隙 |
| `--embed-bpm` | 每行追加 `, bpm=N`；不写则由命令行 `--bpm` 决定 |
| `--key KEY` / `--embed-key` | 调性（写法同命令行 `--key`）；加 `--embed-key` 后每行追加 `, key=Gm`，交给 `--struct` 时段内 key 优先 |
| `--strict` | 计划超出时长、或段落短于 0.5 秒时直接报错，不截断/合并 |
| `--out` | 写文件（默认打印到标准输出，摘要与警告走 stderr） |

几条硬性保证：

- **严格连续**：每段起点就是上一段终点，边界四舍五入到毫秒，不产生重叠或空隙；
- **不足时长**自动补尾声；剩余不足 0.5 秒时并入最后一段并告警；
- **超出时长**截断并告警，`--strict` 时报错；
- 生成结果能被 `mood.sections.parse_sections` 原样读回（有专门的往返测试）。

### 输出 JSON

```json
{
  "source": "E:\\music\\段落对比.wav",
  "version": "3.5.2",
  "section_count": 2,
  "analysis": {
    "0": {
      "title": "主歌",
      "range": "0-5",
      "report": { "…": "该区间的完整音频报告（与单曲报告同结构）" }
    },
    "1": {
      "title": "副歌",
      "range": "5-10",
      "report": { "…": "…" }
    }
  },
  "finalReport": {
    "valence": -0.1608,
    "arousal": 0.3578,
    "intensity": 0.3917,
    "confidence": 0.6784,
    "energy": 0.4557,
    "dominant": "伤感 / 激昂",
    "description": "伤感 / 激昂（难以区分）",
    "mixture": [["伤感", 0.4819], ["激昂", 0.2818], ["平静", 0.1416], ["紧张", 0.0947]],
    "tags": ["伤感", "抒情", "燃"],
    "tag_groups": {"emotion": ["伤感", "抒情", "燃"], "scene": []},
    "tag_scope": "track",
    "label_distribution": [
      {"label": "伤感", "share": 0.5, "seconds": 5.0, "sections": 1},
      {"label": "激昂", "share": 0.5, "seconds": 5.0, "sections": 1}
    ],
    "tied": ["伤感", "激昂"],
    "texture": {"signature": "偏薄 · 很快 · 律动稳定", "qualifiers": ["偏薄", "很快", "律动稳定"], "share": 0.5,
                "axes": {"明亮度": 0.215, "谐波性": 0.776, "颗粒": 0.496, "起音": 0.686, "低频": 0.619, "能量": 0.453},
                "summary": "音色偏暗，音高清晰。"},
    "dominant_source": "sections",
    "total_duration": 10.0,
    "sections": [
      {"index": 1, "title": "主歌", "start": 0.0, "end": 5.0, "share": 0.5, "weight_seconds": 5.0,
       "valence": -0.6461, "arousal": 0.1156, "energy": 0.426,
       "features": {"明亮度": 0.026, "颗粒": 0.225, "起音": 0.651, "低频": 0.906, "走向": 0.772},
       "dominant": "伤感", "confidence": 0.679},
      {"index": 2, "title": "副歌", "start": 5.0, "end": 10.0, "share": 0.5, "weight_seconds": 5.0,
       "valence": 0.3244, "arousal": 0.6, "energy": 0.479,
       "features": {"明亮度": 0.403, "颗粒": 0.768, "起音": 0.722, "低频": 0.331, "走向": 0.557},
       "dominant": "激昂", "confidence": 0.6778}
    ],
    "coverage": { "audio_duration": 10.0, "covered_duration": 10.0, "coverage_ratio": 1.0,
                  "overlaps": [], "gaps": [], "out_of_order": false },
    "contrast": {"valence_range": 0.9705, "arousal_range": 0.4844, "consistent": false},
    "highlights": {
      "most_intense":  {"title": "副歌", "range": "5-10", "valence": 0.3244, "arousal": 0.6},
      "most_positive": {"title": "副歌", "range": "5-10", "valence": 0.3244, "arousal": 0.6},
      "most_negative": {"title": "主歌", "range": "0-5", "valence": -0.6461, "arousal": 0.1156},
      "largest_shift": {"from": "主歌", "to": "副歌",
                        "delta_valence": 0.9705, "delta_arousal": 0.4844}
    },
    "summary": "「主歌 / 副歌」2 段共 10.0 秒：主歌 伤感，副歌 激昂；整体在 伤感 / 激昂 之间难以区分（伤感 50% · 激昂 50%），段间起伏明显（效价跨度 0.97）。"
  }
}
```

`finalReport` 是各段的**按时间轴覆盖加权**汇总：

- 权重不是"段长"，而是"该段在时间轴上实际覆盖了多少秒"：重叠区间按覆盖它的段数均分；
- 坐标、强度、置信度按这个权重加权；情绪构成（`mixture`）按权重混合；
- **主导情绪不按平均坐标反推**：`label_distribution` 统计各段标签的时长占比，
  `dominant` / `description` / `label_state` 由它决定；`dominant_source` 写明来源；
- `tied` 列出与第一名区分度不足的标签；非空时 `dominant` 写作"伤感 / 激昂"；
- `texture` 是整首歌最常见的细分标签与按时间加权的六条音色坐标（含 `能量`）；
- 每个段条目都带 `energy`（0~1）与 `features` 小字典（明亮度 / 颗粒 / 起音 / 低频 / 走向），
  用来横向比段；`features.走向` 只给强度，方向看该段描述层的「动态 · 走向」；
- 整曲标签（`tag_scope: "track"`）中，情绪按各段标签的时长加权，场景要求 ≥40% 时长成立。

### 可视化：viewer.html

分段结果固定输出 JSON，可视化交给一个独立的单文件页面 `viewer.html`（HTML + CSS + JS，无外部资源、无需构建）：

```bash
python lib/main.py 歌.mp3 --struct 分段.txt --out 报告.json
# 双击打开 lib/tools/viewer.html，把 报告.json 拖进去（或点「打开 JSON」）
```

页面上能看到：

- **KPI 卡片**：效价 / 唤醒度 / 能量 / 强度 / 置信度，带进度条
- **整体结论**：主导情绪（并列时显示"A / B（难以区分）"）、音色速写与六条音色条形图（含能量）、
  标签分布（时长占比）、情绪构成、标签权重、标签把握与分维度把握
- **覆盖口径**：重叠 / 空隙 / 乱序逐条列出，严格分区时显示"覆盖率 100%"
- **歌曲地图**：每段一个色块，颜色=主导情绪、宽度=时长，点击跳到该段
- **情绪曲线**：效价与唤醒度两条 SVG 折线，按段落中点连线
- **分段一览**：可排序（点表头）、可按情绪筛选（点情绪 chip）、可按标题搜索；带能量列
- **分段详情**：该段的完整报告、多维条（明亮度 / 颗粒 / 起音 / 低频 / 走向 / 能量）、
  描述特征、音频特征与线索、以及**原始 JSON 字段树**
- **原始 JSON**：整个文档的完整字段树，可复制、可下载

它支持分段文档、单曲报告与报告数组三种输入。也可以嵌进自己的页面：
在加载 viewer 脚本前定义 `window.__MOOD_DATA__ = 报告对象`，打开即渲染。
主题跟随系统（`prefers-color-scheme`），右上角可手动切换。

### 跟播播放器：player.html

`viewer.html` 用来看整份报告；要边听边看，用另一个单文件页面 `player.html`（同样无外部资源、无需构建，支持明暗主题）：

```bash
python lib/main.py 歌.mp3 --struct 分段.txt --out 报告.json
# 双击打开 lib/tools/player.html，载入音频与 报告.json（拖进窗口，或用右上角两个按钮）
```

- 上方是播放器：播放 / 暂停、进度滑块、时间与**段落地图**（每段一个色块：颜色=主导情绪、宽度=时长）；
- 下方固定显示「当前段落」：进度进入哪一段，就自动换成那一段的效价 / 唤醒度 / 能量 / 强度 / 置信度、
  描述层（音色速写、质地标签、六维条形图、标签）、标签分布、情绪构成、描述特征（含 2.34.0 的
  `频谱` / `信号` 物理描述）、该段音频特征与原始 JSON；
- 点击段落地图的色块可跳转并开始播放；滑动进度条也会实时切换内容；
- 段落之间有空隙、或播放位置超出末段时，显示"当前不在已标注段落内"与下一段起点；
- 输入支持 `--struct` 生成的分段文档、任意单曲报告（整首当作一段），以及 `compact_json.py` 的
  lean / mini 档（缺失的字段区块会自动省略）。段落地图按 `analysis[*].range` 建（缺失时回退
  `report.audio.segment_start/end`），所以**分段文档应与音频是同一首歌**；单曲报告只分析了前 60 秒时，
  之后会显示为未覆盖。区间按左闭右开判定，重叠段取开始较晚的那一段。

纯逻辑（区间解析、文档解析、当前段查找、下一段、空隙检测）在 `#core` 的 `PlayerCore` 里，
`dev/player_smoke.js` 在 Node 下验证它和静态自包含；真实浏览器里已用手动流程验证过切歌段落跟随。

### 桌面 GUI：gui.py

根目录的 `gui.py` 把项目收进一个 PyQt5 窗口（核心分析仍是纯标准库；PyQt5 只是可选桌面前端）：

```bash
python -m pip install PyQt5      # 只有用 GUI 才需要
python gui.py
```

主入口是「流水线」标签页，按 5 步往前推，前一步的结果自动带进下一步；**前 4 步的半成品都留在内存里，不写临时文件、不自动落盘**：

| 步骤 | 做什么 |
| --- | --- |
| 1 选音频 | 选择音频文件（或点「用示例跑一遍」：`demo.wav` + 3 段草稿）；显示文件名与大小 |
| 2 分段草稿 | 四种来源：自动分段（`auto_sections --out -`，可选标准版 / 高精度版 `auto_sections_high_precision.py`，草稿自带每段 bpm / key、从 stdout 回填）、按乐段生成（`sections_gen` 不写 `--out`，同样走 stdout）、**补全已有草稿**（把草稿框里的半成品经 stdin 交给 `auto_sections --draft -`，只补缺失 bpm / key，结果从 stdout 回填）、手写或加载草稿；也可勾选「不分段，整首分析」直接走单曲报告；草稿只存在草稿框里 |
| 3 分析 | 分段模式：草稿经**标准输入**传给 `main.py 音频 --struct -`；输出路径留空时再加 `--out -`，报告 JSON 从 stdout 收进内存（不走临时文件），填了路径才直接写文件。单曲模式：`main.py 音频 --json`，同样先收进内存；底部主按钮变成「开始分析」 |
| 4 查看结果 | 分析成功后自动进入此步：**下方文本框直接显示完整报告 JSON**（可复制，或「保存 JSON…」另存，保存的就是完整 JSON）；「在查看器中打开」「用播放器跟播」经预览服务读取（内存报告不落盘）；「打开输出所在文件夹」只在已有文件时可用 |
| 5 提纯 / 导出 | 两个都是主动动作：**导出**才把内存报告写成文件（可选路径，默认 `<音频名>.sections.json`，整首分析为 `.report.json`）；**提纯**用 `compact_json.py - --out …`（stdin 读、写文件；或对已有文件）产出 full / lean / mini（可 gzip / pretty）。「重新开始」清空整条流水线 |

想直接调某个工具的全部参数（批量分析 / 相似度 / 库模式 / 两个草稿工具 / 提纯与审计 / 网页工具 /
`--demo` / `--segments` / 裸 PCM / `--decoder` / `--no-transcode` / `--from-index` 等），切到第二个标签页
**「工具箱（全部命令）」**：里面是六个完整功能页，和流水线一样调用 `lib/main.py` 与 `lib/tools/*`（同参数、同输出）。

- 子进程在后台线程跑（`subprocess.Popen`），stdout / stderr 分开读取：stdout 用于「不落盘」回传（草稿 / JSON），两路都实时写进文本区；有任务运行时再点其它运行动作会提示稍等。
- 为此给 CLI 补了几种通用管道模式：`main.py --struct -` 从 stdin 读草稿、`--out -` 把 JSON 写到 stdout（摘要走 stderr）；`auto_sections.py --draft -` 从 stdin 读半成品草稿、`--out -` 与 `sections_gen.py`（省略 `--out`）把草稿写到 stdout；`compact_json.py - --out …` 从 stdin 读、`--out -` 写 stdout。
- `player.html` 支持 URL 参数（`?audio=…&report=…`），viewer 支持 `?src=`；预览服务既能读文件也能提供内存里的报告字节。
- 拼命令行参数的函数是不依赖 Qt 的纯函数（`gui.build_*_args`）。`dev/gui_smoke.py` 在无显示器环境（`QT_QPA_PLATFORM=offscreen`）验证：13 个拼参函数、顶层两个标签页与工具箱 6 页、流水线 5 步；端到端「示例 → 分析（内存 JSON、无文件）→ 预览路由（内存报告）→ 直接提纯（不先导出）→ 主动导出」「单曲模式内存报告 + 导出」「sections_gen / auto_sections 草稿经 stdout 回填且不留文件」「补全已有草稿经 stdin → stdout 回填且保留标签/区间/已有元数据」、以及工具箱各页与预览服务，共 144 项；没有 PyQt5 时该层在 `run_checks.py` 里记 SKIP。

### 重叠、空隙与乱序

人工标的段落边界本来就含糊（过渡段、淡入淡出），所以默认**不拒绝**这几种情况，
但必须把口径说清楚：

| 情况 | 默认行为 | `--strict-sections` |
| --- | --- | --- |
| 相邻（误差 < 10 ms） | 正常 | 正常 |
| 重叠 | stderr 警告 + 按覆盖加权 + `coverage.overlaps` 列出 | 退出码 2 |
| 空隙 | stderr 警告 + `coverage_ratio` < 1 | 退出码 2 |
| 乱序 | stderr 警告 + 跨段走向按时间重排 | 退出码 2 |

### 全曲参照与对账（`--whole`）

分段结论是"按各段时长占比汇总"出来的，它回答"整首歌听起来怎样"；但它**没有**回答
"如果把整首当成一段来听，结论会不会不一样"。`--whole` 补上这一问：

```bash
python lib/main.py 歌.mp3 --struct 分段.txt --whole --out 报告.json
```

```
 对账  全曲单次 紧张 · 效价 -0.14 · 唤醒 0.50 ｜ 分段汇总 伤感 / 激昂 · 效价 -0.16 · 唤醒 0.36
        差值 效价 -0.02 · 唤醒 -0.14 · 能量 +0.05 ｜ 见下方提示
        提示 主导情绪不同：全曲单次「紧张」vs 分段汇总「伤感 / 激昂」
        提示 分段里有手动 bpm，全曲参照用的是同一条命令的 bpm 或自动检测，速度线索可能对不上
```

口径（这是 `--whole` 的全部意义）：

- **`finalReport` 一个字段都不改**：它仍然由各段结论按覆盖时长汇总而来；
- 整首单次分析单独放在 `wholeReport` 里，是"参照系"，不是"更权威的结论"；
- `reconcile` 只列两侧的坐标差、标签是否有交集、各自多出来的标签、以及需要人看的提示；
- **标签不合并、不平均、不互相覆盖**——冲突本身就是结论，谁对谁错由人判断；
- 对账里还写明了口径原文（`policy` 字段），避免下游误以为这是"融合后的结论"。

`reconcile.agreement` 的三个布尔值分别是：`dominant`（主导情绪完全一致）、`labels`
（两侧标签有交集）、`coordinates`（效价/唤醒/能量差值都在 0.15 以内）。

## 音色指纹与相似度（`--similar`）

2.4.0 起每份报告都带一条**音色指纹**：七个维度固定顺序、全部 0~1，只来自描述层。
| 维度 | 含义 |
| --- | --- |
| 明亮度 / 谐波性 / 颗粒 / 起音 / 低频 / 能量 | 六条音色坐标（`TIMBRE_AXES`），与音色速写、viewer 的条形图同源 |
| 走向 | 响度包络的变化强度（0~1；方向看「动态 · 走向」） |

**不含效价与唤醒度**：情绪像不像和音色像不像是两个问题，指纹只答后者，
所以相似度高不代表情绪标签相同。

相似度用**归一化曼哈顿距离**：`1 − 七维平均绝对差`，1 = 完全一样，0 = 七维都差满。
不用余弦，是因为这类全正向量在余弦下会挤在 0.9 以上，几乎分不出东西。

```bash
# 按音色指纹排序：每个文件给出最接近 / 次接近的文件
python lib/main.py 歌单目录/ --similar
python lib/main.py a.wav b.wav c.wav --similar --json    # 机器可读的相似度文档
python lib/main.py 歌单目录/ --similar --by mood         # 换成"情绪像不像"（V/A 侧）
```

```
音色指纹相似度 · 3 个文件
 维度：明亮度 / 谐波性 / 颗粒 / 起音 / 低频 / 能量 / 走向（六条音色坐标 + 走向，不含效价/唤醒）
 --------------------------------------------------------------
 文件                   最接近                 相似度   次接近                 相似度
 happy_fast             段落对比               0.783    sad_slow               0.724
 sad_slow               happy_fast             0.724    段落对比               0.693
 段落对比               happy_fast             0.783    sad_slow               0.693
 --------------------------------------------------------------
 happy_fast ↔ 段落对比：走向 差 0.86、颗粒 差 0.21
 sad_slow ↔ happy_fast：低频 差 0.56、颗粒 差 0.55
```

`--similar --json` 输出的是相似度文档（不是逐首报告）。`by` 说明用的是哪套向量，
`vector` 是逐文件的向量本体：

```json
{
  "kind": "similarity",
  "version": "3.5.2",
  "by": "timbre",
  "dimensions": ["明亮度", "谐波性", "颗粒", "起音", "低频", "能量", "走向"],
  "files": [
    {
      "source": "…\\happy_fast.wav",
      "title": "happy_fast",
      "vector": {"明亮度": 0.403, "…": "…", "走向": 0.137},
      "nearest": [
        {"source": "…\\段落对比.wav", "title": "段落对比", "similarity": 0.783,
         "differences": [{"dim": "走向", "delta": 0.86}, {"dim": "颗粒", "delta": 0.21}]}
      ]
    }
  ]
}
```

几条口径：

- 指纹跟着**分析窗口**走：默认只看前 60 秒，`--full` / `--start/--end` 会改变指纹；
- `--struct` / `--segments` 的整曲指纹是各段指纹的**时长加权**结果；
- 静音或过短的段没有指纹，不参与比较（`similarity` 返回 `null`）；
- **七维等权是"试过后保留"的结果**：313 首语料上同/跨 stratum 的 AUC 等权 0.571，
  优化权重最多到 0.616，且会把明亮度/低频/走向压到 0——收益弱、可解释性差，故不采纳；
  指纹只做库内相对排序/粗聚类，不承担风格分类（详见 HANDOFF 5.6）；
- 2.3.0 及更早的报告没有 `fingerprint` 字段，库里会自动退回 `texture.axes`（六维，
  缺"走向"），相似度只比较公共维度。

### 情绪向量：另一套相似度（`--similar --by mood`）

2.7.0 起有第二套向量，回答"**情绪**像不像"。它和音色指纹是**故意分开**的两个空间：

| 空间 | 维度 | 回答的问题 | 典型分歧 |
| --- | --- | --- | --- |
| `timbre`（默认） | 明亮度/谐波性/颗粒/起音/低频/能量/走向 | 听起来音色像不像 | 同编制、不同调式 → 音色像、情绪不像 |
| `mood` | 效价（`(v+1)/2`）/ 唤醒 | 情绪坐标像不像 | 都悲伤，一个钢琴一个失真吉他 → 情绪像、音色不像 |

```bash
python lib/main.py 歌单目录/ --similar --by mood
python lib/main.py a.wav b.wav --similar --by mood --json
```

```
情绪向量相似度 · 2 个文件
 维度：效价 / 唤醒（V/A 侧，不含音色）
 --------------------------------------------------------------
 happy_fast             sad_slow               0.512
 sad_slow               happy_fast             0.512
 --------------------------------------------------------------
 happy_fast ↔ sad_slow：效价 差 0.49、唤醒 差 0.49
```

几条口径：

- 只有两维，因为项目的情绪模型本身就是二维的；**不塞"情绪构成"**——单段报告里它是
  (效价, 唤醒) 的确定性函数，分段汇总里又依赖切段方式，加进来只是同一信息的重编码；
- **不塞 intensity**：它由速度/响度/起音算出，属于音色侧，混进来会让两套空间重新纠缠；
- 两维等权是默认值，**未在真实素材上验证**；和音色指纹一样只给排序，不给绝对判定；
- 两个空间可以给出相反的结论（上例：音色 0.72、情绪 0.51），这不是 bug，是两者存在的理由。

## 库模式：批量扫描、聚类、导出歌单（`lib/tools/library.py`）

2.5.0 起可以把"一个目录"当输入：批量分析 → 按音色指纹聚类 → 导出索引、表格与歌单。
索引同时保存**两套向量**（音色七维 + 情绪两维）；`--by` 只决定这次按哪套聚类，
另一套原样留在索引里，`--from-index` 可以直接换空间重聚类。

```bash
python lib/tools/library.py 音乐目录/
python lib/tools/library.py 音乐目录/ --csv 库.csv --m3u 歌单/
python lib/tools/library.py 音乐目录/ --threshold 0.9 --full
# 索引里同时带两套向量：换空间重聚类不必重扫音频
python lib/tools/library.py --from-index 库.json --by mood --out 库.mood.json
```

```
库模式 · 6 首 / 2 组（相似度门槛 0.89，音色指纹七维）
 --------------------------------------------------------------
 组 1（3 首）开场 Ambient、雨夜钢琴、无鼓段落
 组 2（3 首）失真吉他 1、副歌推进、金属鼓组
 已写入 …\音乐目录.library.json
 表格   …\库.csv
 歌单   …\歌单\cluster-01.m3u
 歌单   …\歌单\cluster-02.m3u
```

| 产物 | 内容 |
| --- | --- |
| `--out`（默认 `<目录名>.library.json`） | 索引：每首的路径/时长/主导情绪/能量/**两套向量**（`vectors.timbre` / `vectors.mood`）+ 所属簇，以及各簇的成员与质心、被跳过的文件 |
| `--csv` | 同一份索引的表格版（UTF-8 带 BOM，Excel 直接能开） |
| `--m3u DIR` | 每个簇一个 `cluster-NN.m3u`（`#EXTM3U` + `#EXTINF` + 绝对路径） |

| 参数 | 作用 |
| --- | --- |
| `--by timbre\|mood` | 用哪套向量聚类：`timbre` 音色指纹（默认，七维）或 `mood` 情绪向量（V/A 两维） |
| `--from-index PATH` | 从已有索引重聚类，不重扫音频；`--by` 省略时沿用索引里的空间 |
| `--threshold 0~1` | 并簇门槛，默认 **音色 `0.89` / 情绪 `0.93`**（293 首校准语料上按聚类结构定的；音色门槛随 2.41.0 谐波性重算而重定；换语料要重定） |
| `--seconds` / `--full` | 每首分析多少秒（默认 60）；库模式和单曲分析用同一套窗口规则 |
| `--bpm` | 统一指定 BPM（自由节奏的整张专辑才需要） |
| `--key` | 统一指定调性（调式判定不准的整张专辑才需要） |

**聚类算法是 LEADER（领头者）**：按路径顺序，把每首跟已有簇的质心比相似度，
够像就并入最像的那簇并更新质心，否则自成一簇。选它而不是 k-means，是因为纯规则项目要的是
**确定、可解释**——不需要指定簇数、不需要随机种子，同样的输入永远同样的分组。
代价是**结果对输入顺序敏感**（所以扫描前先按路径排序），且簇数由阈值间接决定，不是拟合出来的。

`--by mood` 时改按情绪向量聚类：同一份索引里的 `by` 会是 `"mood"`，`dimensions` 变成
`["效价", "唤醒"]`，CSV 的向量列也跟着换。两套空间可以给出完全不同的分组——
"按音色分类"适合找同类音源，"按情绪分类"适合排歌单，不要混为一谈。

**双向量索引**：`--by mood` 输出的索引里，每首仍同时带着 `vectors.timbre` 与 `vectors.mood`；
`vector` 字段只表示"这次聚类用的是哪套"。旧索引（只有 `vector`、没有 `vectors`）仍能读，
会按它当初声明的空间认那一条向量。

几条口径：

- 聚类依据由 `--by` 决定：默认音色指纹（不含 V/A），所以"同一簇"= 听起来音色像，
  不等于情绪标签相同；`--by mood` 则相反，只看情绪坐标；
- 像素合成器铺底与失真吉他可能因为频谱形状接近而落在一簇，这类"错并"靠提高阈值或人工拆分处理；
- 扫描耗时 ≈ 单曲分析 × 曲目数（纯 Python），几百首的库建议先 `--seconds 30` 试跑；
- 索引里不含时间戳，同样的输入重跑得到**逐字节相同**的 JSON。

## 自动分段草稿（`lib/tools/auto_sections.py`）

手工标段落最费时间的是"先听一遍找边界"。这个工具把这一步变成草稿：

```bash
python lib/tools/auto_sections.py 歌.mp3                      # 写 歌.sections.txt（默认弱边界并掉）
python lib/tools/auto_sections.py 歌.mp3 --json 草稿.json      # 带置信度与备选边界
python lib/tools/auto_sections.py 歌.mp3 --min-seconds 12     # 段落更长、切得更少
python lib/tools/auto_sections.py 歌.mp3 --min-confidence 0   # 不裁：全量导出所有候选边界
# 加工半成品草稿：保留标签、区间与已有 bpm/key，只补缺失项（默认写回草稿本身）
python lib/tools/auto_sections.py 歌.mp3 --draft 草稿.txt --out 补全.sections.txt
# 只补缺失的 key / 只补缺失的 bpm
python lib/tools/auto_sections.py 歌.mp3 --draft 草稿.txt --no-bpm
python lib/tools/auto_sections.py 歌.mp3 --draft 草稿.txt --no-key
# 高精度版：边界精修 + 重复段落一致性 + 稳定 bpm/key（也支持同样的 --draft 补全）
python lib/tools/auto_sections_high_precision.py 歌.mp3 --json 草稿.json
# 人工改完草稿后，交给主流程做正式分析：
python lib/main.py 歌.mp3 --struct 歌.sections.txt --out 报告.json
```

```
自动分段草稿 · three.wav
 时长 30.0 秒 · 3 段 · 2 个边界（最短段 8 秒，阈值 1.0σ，置信门槛 0.15）
 段 1  0:00.00–0:10.00  bpm=58.2  key=C 大调
 段 2  0:10.00–0:20.00  bpm=75.3  key=C 大调 （边界置信 0.67）
 段 3  0:20.00–0:30.00  bpm=58.2  key=C 大调 （边界置信 0.63）
 最可信的边界：0:10.00（0.67）、0:20.00（0.63）
 已写入 …\three.sections.txt
 下一步 python lib/main.py "three.wav" --struct "three.sections.txt"
```

**它只回答"哪里变了"，不回答"这是什么段落"。** 产出的是草稿：
边界带置信度、可疑处列在 JSON 的 `candidates` 里当备选，人工用配套的标记程序改完再分析。
工具**不进入分析主链路**，也不是 `--struct` 的隐藏分支。

**每段 bpm / key 元数据（2.42.0）**：边界定稿后，工具按每段音频自动提取 BPM 与调性，写进草稿行尾
（如 `段 1=0:00.00-0:10.00, bpm=58.2, key=C 大调`）和 `--json` 的 `sections[]`（`bpm` / `key` 字段）。
它们与 `--struct` 不写元数据时的自动判定同源；写进草稿后，后续 `--struct` 会按段内手动覆盖生效
（`tempo_source/key_source` 为 `manual`）。静音段不写；改边界后请重跑 auto_sections，或手动同步/删掉旧元数据。
代价是生成草稿时每段多一遍特征提取，长音频会比之前慢一些。

**元数据开关（2.53.0）**：`--no-bpm` 关闭 BPM 自动补充，`--no-key` 关闭调性自动补充；两者可单独使用。
生成草稿时对应字段不写入；`--draft` 模式下关闭的字段既不补也不报缺，草稿里已有的对应值保持原样。
GUI 流水线第 2 步和工具箱 auto_sections 页都有「补充 BPM」「算法补充 key」两个复选框（默认勾选），
取消勾选分别映射到 `--no-bpm` / `--no-key`。

**加工半成品草稿（2.47.0）**：`--draft PATH` 读一份已有的半成品草稿（`sections_editor.html` 导出的、
手写的、或上一次 auto_sections 生成的都行），**标签、时间区间原文和已写好的 `bpm` / `key` 一律不动**，
只对每段缺失的字段按该段音频补自动检测值：

```text
半成品                              补全后
前奏=0:00-0:12, bpm=60              前奏=0:00-0:12, bpm=60, key=A 小调
主歌=0:12-0:32, key=C         →     主歌=0:12-0:32, key=C, bpm=137.1
尾声=0:32-0:48                      尾声=0:32-0:48, bpm=137.1, key=A 小调
```

原样保留的部分包含区间写法（`0:00-0:12` 不会改写成 `0:00.00-0:12.00`）和已有参数的写法；
静音 / 过短 / 超出音频时长的段补不了就保持原样，终端与 `--json` 的 `skipped` 里逐条交代。
`--draft -` 从标准输入读草稿（GUI 流水线的「补全已有草稿」模式用这个，不写临时文件）。
给 `--draft` 时不做边界检测与合并，`--min-seconds` / `--threshold` / `--min-confidence` /
`--window` / `--hop` 不生效。

**高精度版（2.48.0）**：同目录的 `auto_sections_high_precision.py` 在标准版检测之上默认多做三步：
边界时间精修（短窗变化起点，`--no-boundary-refine` 关闭）、重复段落一致性（相同音频区间共用相对切分，
`--no-repeat-consistency` 关闭）、按旧式粗分段区域继承稳定的 `bpm` / `key`（`--no-key-consistency` 关闭）。
它的 `--draft` 补全能力与标准版共用同一套实现（保留标签、区间原文与已有元数据，只补缺失的 `bpm` / `key`），
输出头标明是 `auto_sections_high_precision.py`，`--json` 多 `repeat` 记录并在 `--draft` 模式下带
`"tool": "auto_sections_high_precision"`。GUI 工具箱的 auto_sections 页有「工具版本」下拉、三个关闭开关与
「补充 BPM」「算法补充 key」两个复选框，流水线的自动分段 / 补全已有草稿也共用这个版本选择和元数据开关。

| 参数 | 作用 |
| --- | --- |
| `--out PATH` | 分段文本（默认 `<音频名>.sections.txt`；带 `--draft` 时默认写回草稿本身），格式与 `--struct` 完全兼容，每段附带 `bpm=…, key=…`；`-` 表示打印到标准输出、不写文件（摘要走 stderr，GUI 流水线用这个） |
| `--draft PATH` | 加工已有半成品草稿：保留标题、区间原文与已有元数据，只补缺失的 `bpm` / `key`；`-` 从标准输入读 |
| `--json PATH` | 草稿 JSON：`boundaries`（置信度、新颖度、是否保留）、`candidates`（含未采用的备选）、`merged`（合并记录）、`sections`（含每段 `bpm` / `key`）；`--draft` 模式下 `mode="refine"`，`sections[].added` 列出该段补了哪些字段、`skipped` 列出没补成的段 |
| `--min-seconds N` | 最短段长（默认 8 秒），也就是边界之间的最小距离 |
| `--threshold K` | 新颖度门槛"均值 + Kσ"（默认 1.0），越大切得越少 |
| `--min-confidence C` | 边界置信门槛 0~1（**默认 0.15**，弱边界不导出；传 `0` 才是全量导出）；低于它的边界不写入，两侧的段合并 |
| `--window` / `--hop` | 帧长与步进（默认 1.5 / 0.5 秒），`hop` 越小边界越细也越慢 |
| `--no-bpm` / `--no-key` | 分别关闭 BPM / 调性的自动补充；已有值保持原样，`--draft` 模式同样适用 |
| `--no-boundary-refine` / `--no-repeat-consistency` / `--no-key-consistency` | **仅高精度版**：分别关闭边界时间精修 / 重复段落一致性 / key·bpm 稳定继承（默认全开） |

### 置信门槛：弱边界并给谁

两条门槛管两件事：`--threshold` 决定**要不要把某个变化点当候选**，`--min-confidence`
决定**这条边界写不写进草稿**。低于门槛的边界不导出，它两侧的段随之合并。

合并到左边还是右边，**由边界决定，不由段决定**：一段两侧各有一条边界，砍掉哪一条，
这段的时长就并给"保留下来的那条"那一侧——也就是永远丢掉更弱的那个结构关节、
保留更可靠的变化点。所以"段 2 该并给段 1 还是段 3"不需要额外启发式，比较它两侧的置信度即可。
以 76 段的实测草稿为例：

```
 段 1  0:00.00–0:08.50
 段 2  0:08.50–0:25.50 （边界置信 0.07）
 段 3  0:25.50–1:15.49 （边界置信 0.29）
```

| 门槛 | 结果 |
| --- | --- |
| 0（显式） | 全量导出：3 段 |
| 0.15（默认） | 砍掉 0:08.50（0.07 < 0.15），**段 1 + 段 2 合并**；0:25.50 保留 |
| 0.35 | 两条都砍 → 3 段并成 1 段 |

反过来若 0:08.50 更强（0.40）、0:25.50 只有 0.07，则砍后者 → 段 2 并入段 3。
每次砍掉哪条、并成了哪一段，终端会逐条打印，`--json` 的 `merged` 里也留档，不做静默处理。

经验门槛（同一首 31 分钟曲子的实测，76 个边界的置信 p50 = 0.29）：

| 门槛 | 保留段数 | 适合 |
| --- | --- | --- |
| 0.10 | 63 | 只去掉几乎无变化的噪声边界 |
| 0.15 | 55 | **默认**：日常草稿的起点 |
| 0.25 | 46 | 结构感更粗，适合长曲速览 |
| 0.35 | 32 | 只留明显的段落关节 |

这几个数是经验值，不是语料校准结果——置信度是 σ 的倍数，不同素材的分布本来就会漂。

算法（纯标准库、无随机种子，同样的输入永远同样的边界）：

1. 解码后降采样成单声道，按 `--hop` 步进取 `--window` 长的帧；
2. 每帧算响度 dB、频谱质心、过零率三个可测特征；
3. 各维在整首上 z 标准化，免得量纲压住音色；
4. 相邻帧"前 2 帧均值 vs 后 2 帧均值"的欧氏距离 → 新颖度曲线，再平滑；
5. 取局部极大里超过门槛的，按强度从大到小贪心挑选，彼此至少隔 `--min-seconds`；
6. 按 `--min-confidence` 裁掉弱边界（默认 0.15；显式传 0 则不裁）。

置信度是"高出门槛几个 σ"（2σ 记满 1.0），**不是概率**：全曲只有一处突变时，其它边界
都会被压到 0.2 以下——这正好提醒"这些边界值得人工复核"。

## 分段草稿编辑器（`lib/tools/sections_editor.html`）

`auto_sections.py` 给的是草稿，以前改草稿只能对着时间戳改文本。这个单文件页面把改草稿变成播放器操作：
载入音频、拖选区间、填标签，导出的文本直接能交给 `--struct`。

```bash
start lib/tools/sections_editor.html        # Windows；其它平台直接双击或用浏览器打开
```

用法：

1. **打开音频**——载入后可播放、拖动进度（波形只是底图，解析失败也能标注）；
2. 在时间轴上**拖选一段区间**，右侧表单自动填好起止时间，再补名称、`bpm`、`key`（后两个可选）；
3. 「添加」入库；点时间轴上的段落或表格行可以修改，「并下一段」把相邻两段合成一段；
4. **打开草稿**接着改——`auto_sections.py` 的输出和 `--struct` 的输入都能读；
5. **导出草稿**得到带注释头的文本，下载或复制，交给 `lib/main.py --struct`；标签和区间已定、但 `bpm` / `key` 只写了一部分的半成品，可先交给 `auto_sections.py 歌.mp3 --draft 草稿.txt` 补齐（保留标签、区间与已有值，只补缺失字段）；
6. **上下联动**：**双击下方列表里的段落**（仅暂停时）→ 上方播放指针跳到该段开头；**点击上方时间轴任意位置**
   （仅暂停时）→ 播放指针跳到点击处（播放中两者都不移动指针）；**按住 Ctrl 点击段落**（时间轴或列表行）→
   下方列表滚动并聚焦到该段所在行，右侧编辑表单同步显示该段数据（不改变播放位置）。

| 区域 | 作用 |
| --- | --- |
| 播放条 | 播放/暂停（空格）、**当前时间可直接点击编辑**（输入 `12.5` / `0:12.5` / `1:02:03`，回车或失焦跳转，Esc 取消）/总时长、缩放按钮与视野读数、音量 |
| 工具条 | 时间网格 / 吸附网格 / 吸附段落边界 / 吸附到播放指针四个开关，以及当前网格步长 |
| 时间轴 | 滚轮缩放、Shift 平移（每格约 5% 视野）、**Alt+拖动整段**、**拖段落边缘改长度**、拖选区间（可平移/改长度）、点段落选中；暂停时单击任意位置跳转播放指针；Ctrl+点击段落定位到列表行；白色竖线是播放位置 |
| 右侧表单 | 名称 / 起点 / 终点 / bpm / key，可「取当前」播放位置、添加、更新、删除 |
| BPM 敲击分析 | 右侧面板底部：点击大按钮或按 `T` 跟着节拍敲击，实时显示 BPM；可「填入 bpm」「写入选中段」「重置」 |
| 段落表格 | 编号、名称、区间、时长、bpm、key；单段试听、并下一段；**双击段落**（暂停时）跳到该段开头，**Ctrl+点击**滚动/聚焦该行并回填表单 |
| 顶部撤销 / 重做 | `↶ 撤销` / `↷ 重做`（`Ctrl+Z` / `Ctrl+Y` 或 `Ctrl+Shift+Z`），全局记录所有段落编辑 |
| 状态栏 | 段数、覆盖时长、重叠与空隙（与 `--struct` 一样允许重叠，只提示） |

**拖放载入**：音频文件或分段草稿（`.txt`）直接拖到页面上就行——音频走「打开音频」那条路，
其它按草稿解析；拖动经过时整页会显示虚线提示。

**版面**是「左右两栏」：右栏表单通高（宽度固定），左栏上下按 3:2 分成播放器和段落列表。
左栏的上下比例是固定的——段落再多也不会压缩播放器，列表只在自身区域里滚动；整页不滚动。
在缩放状态下拖段落边界或选择区间，视野保持不动——拖动期间只冻结"鼠标到时间"的映射，
不会把你的缩放复位。窗口窄于 900px 时退化成单列（播放器 → 列表 → 表单）。

**Alt+拖动**可以整段平移（段长不变），拖动时右侧起止时间实时跟着变，松手后表格重排并保持选中。
把指针移到段落的起点/终点附近（8 像素内）光标会变成 `col-resize`，拖动即可改这一段长度（最短 0.5 秒）。

**拖选出来的区间**也可以二次编辑：拖中间是整体平移（`move` 光标），拖两端的抓手是改长度，
两种操作都走同一套吸附；点空白处取消选择，添加成段落后选择区间也会自动清空。

**时间网格**是个开关，步长随缩放自适应（全曲 31 分钟约 1 分钟一格，缩到 4 分钟变 10 秒一格，
工具条上有读数）；网格线 1.5px、白色约 16% 不透明，画在波形之上、段落半透明色块之下，开启后清晰可见。
三个吸附开关：

- **吸附网格**：**靠近**网格线（10 像素以内）才吸，两条线之间可以自由落点；只在网格打开时可用，
  关掉网格会自动取消勾选并置灰。
- **吸附段落边界**：磁吸其它段落的起点/终点（外加 0 与全曲两端），同样是 10 像素的阈值。
- **吸附到播放指针**：磁吸播放头当前位置（暂停时为指针位置，播放中为实时位置），同样是 10 像素阈值；
  与其它开关互相独立。

几个都开时取更近的那个候选；拖动整段时，在"起点/终点"里挑需要最小调整的那条去吸，
所以段长始终不变。

31 分钟的曲子整条铺开是 1 秒/像素，看不出段落结构，所以时间轴可以缩放：**滚轮**在指针处放大缩小、
**Shift+滚轮**（每格约移动视野的 5%）或 **Shift+拖拽**平移、播放条上的 **− / 视野 xx 秒 / ＋ / 复位** 做同样的事。
缩放后底部会显示自适应的时间刻度（0.5 秒到 30 分钟一档），播放时视野跟着播放头走，
点视野外的段落也会自动把视野挪过去。

**当前时间可编辑**：点播放条里的当前时间（如 `2:24.46`）会选中整段文本，输入新时间后按回车或失焦即跳转；
支持 `12.5` / `0:12.5` / `1:02:03`，超出音频时长会截到末尾；格式错误会恢复原值并在右侧提示。
播放中聚焦编辑时，实时刷新不会覆盖正在输入的内容；回车提交后继续播放；按 `Esc` 取消编辑。

**全局撤销 / 重做**：顶部「↶ 撤销」「↷ 重做」或 `Ctrl+Z` / `Ctrl+Y`（`Ctrl+Shift+Z` 也可重做），对所有段落编辑生效：
添加、编辑、删除、合并、Alt 拖动整段、拖边界改长度、写入 BPM。撤销或重做后，下方列表会滚动并聚焦到受影响的行，
右侧表单同步回填；如果撤销/重做的是**起止时间（时长边界）**的编辑（含增删、合并、拖动整段、拖边界），
播放区也会选中该段并把播放指针移到该段开头；只改名称 / bpm / key 时播放指针不动。
重新打开草稿或「新建空白草稿」会清空撤销历史；输入框内 `Ctrl+Z` 仍走浏览器自身的文本撤销。

**BPM 敲击分析**：右侧面板底部的敲击测速——跟着节拍点大按钮，或按 `T` 键连续敲 4 次以上。
工具取最近 12 次敲击、最近 8 个有效间隔；间隔限制在 0.15~3.0 秒（20~400 BPM），停顿超过 3 秒会自动重新开始。
先取间隔中位数，再用离中位 ±20% 内的间隔求平均（抗一次误敲）；显示 1 位小数和已敲次数。
「填入 bpm」把结果写进上方 bpm 输入框，「写入选中段」直接改当前选中段落的 bpm，「重置」清空。
输入框正在输入时 `T` 不会触发敲击，按住 `T` 的重复键也会被忽略。

口径与命令行一致：时间写 `分:秒.百分秒`，`bpm` 20~400，`key` 用 `C` / `Am` / `F#m` / `Bb` / `Db 大调` 这类写法。
导出文本的每一行就是 `标题=起-止[, bpm=N][, key=Gm]`，能被 `mood.sections.parse_sections` 原样读回。

草稿允许比音频长：状态栏会显示「标注超出音频 X 秒」，时间轴右侧用暗色底加虚线标出没有声音的部分，
交给 `--struct` 分析时段尾会自动截到音频末尾。**起点**本身超出音频的段落会被拒绝（那种段永远分析不到）。
段落之间允许重叠，与 `--struct` 一致，状态栏只提示。

不需要浏览器的冒烟测试（把页面里的纯逻辑取出来在 Node 里跑）：

```bash
node dev/sections_editor_smoke.js          # 116 项：时间/调性/解析/导出往返/重叠/合并/视野/吸附 + 静态检查
```

## 语料审计（`lib/tools/dev/corpus_audit.py`）

阈值不能靠拍：先有语料，再看分布。这个工具把"下载目录"和"语料 CSV"对上，逐首分析，
输出每个 stratum 的分布表，专门回答三个还没校准的数值问题：

- **能量分档**：整体与各 stratum 的能量分布、0.1 宽度直方图，0.2/0.4/0.6/0.8 是否还成立；
- **走向速率**：多少比例的歌能触发"响度持续上升"，斜率 p50/p90 在哪；
- **库模式门槛**：同 stratum 的相似度分布 vs 跨 stratum 的分布（音色、情绪两套向量各算一遍），
  以及 0.75/0.8/0.85/0.9 的命中率——`0.85` 到底切在什么位置，一眼能看出来。

```bash
python lib/tools/dev/corpus_audit.py --dir "E:\音乐下载\校准样本" \
    --out data/corpus/audit.json --mapping data/corpus/mapping.csv
```

产物三样：

| 产物 | 内容 |
| --- | --- |
| 终端表格 | 每个 stratum 的样本数、能量中位数（p10–p90）、走向触发率、质心/低频中位数 |
| `--out` JSON | 逐首测量值（含两套向量）+ 各 stratum 统计 + 整体直方图 + 同/跨 stratum 相似度分布 |
| `--mapping` CSV | 文件 → 语料 的匹配表（带匹配分），人工核对用 |

匹配规则：按"歌手 - 歌名"和"歌名 - 歌手"两种顺序做归一化模糊匹配（大小写、标点、下划线、
空格、重音、韩文/日文都归一化）；匹配不上的文件、没下载到的语料行、以及歧义匹配都会列出来，
不会静默丢样本。同一首曲子标题语言不同时，用别名表兜底：

```csv
file,stratum,query,artist,note
Theme From Schindler's List,S23_恐惧负样本,辛德勒的名单 主题曲,John Williams,下载是英文名
```

```bash
python lib/tools/dev/corpus_audit.py --dir 校准样本 --aliases data/corpus/aliases.csv
```

性能：纯 Python，约 3 秒/首（默认 60 秒窗口），300 首约 15 分钟。

加速参数：

```bash
# 4 个子进程分片；缓存按"路径 + 大小 + mtime + 窗口 + full + 版本 + worker"失效
python lib/tools/dev/corpus_audit.py --dir 校准样本 --jobs 4 \
    --cache data/corpus/.audit_cache.json --out data/corpus/audit.json
```

- `--jobs N`：`0` 自动（最多 8），`1` 串行；任务分给普通子进程 worker，结果按原顺序合并。
- `--cache PATH`：命中缓存时直接复用测量结果，文件或参数变化自动失效。
- 匹配阶段先做归一化与 token 预筛，评分矩阵只算一次，贪心匹配与歧义检查复用同一份分数。

### 网易云 ID 解析与下载（`lib/tools/dev/netease_playlist.py`）

```bash
# 给歌单补充 song_id / 网易云链接（支持缓存和断点续跑）
python lib/tools/dev/netease_playlist.py resolve data/corpus/playlist_expand.csv \
    --out data/corpus/playlist_expand_netease.csv \
    --cache data/corpus/.netease_resolve_cache.json

# 按最低可用音质外链下载（通常 128kbps MP3；VIP/版权受限曲目需 Cookie 或改用其他平台）
python lib/tools/dev/netease_playlist.py download data/corpus/playlist_expand.csv \
    --dir "D:\音乐下载\扩充样本" --delay 0.2
```

解析结果包含 `song_id`、`netease_name`、`netease_artists`、`netease_url`、`download_url`、
`status`（`ok` / `ambiguous` / `missing`）、`match`、`fee`。`ambiguous` 仍保留最佳候选 ID，
需人工复核；`missing` 在 `playlist_unresolved.csv` 中列出，可改用其他平台。
原有 `lib/tools/dev/netease.py` 仍可用于 `search` / `push` / `export` / `lists` / `doctor`。

### 开放训练集：MTG-Jamendo 标签选集（`lib/tools/dev/mtg_jamendo.py`）

按 mood/theme 标签挑选曲目，并只下载选中的公开 CC 音频。默认采用“最低配额 + 近似原池比例”的混合采样：目标总量 1500，每标签至少 20 首、最多 100 首，同一歌手最多 3 首。

```bash
# 先看选集（只下载元数据，生成 manifest）
python lib/tools/dev/mtg_jamendo.py --select-only
# 下载选集音频（默认 4 并发，输出 data/open_datasets/mtg_jamendo_audio）
python lib/tools/dev/mtg_jamendo.py --workers 4 --delay 0.5
# 严格均匀模式（每标签相同数量）作对比
python lib/tools/dev/mtg_jamendo.py --balance-mode uniform --per-tag 20 --max-per-artist 3 --select-only
# 只选指定标签 / 小规模试跑
python lib/tools/dev/mtg_jamendo.py --tags dark,energetic,calm --target-total 200 --limit 20
```

脚本会从 MTG-Jamendo 仓库拉取 `autotagging_moodtheme.tsv`、`raw.meta.tsv` 与
`audio_licenses.txt`（大文件走 CDN 回退），按目标配额选曲并限制同一歌手数量；
下载时优先只请求选中曲目的 Jamendo 公开页面，按 `og:audio` 获取最低可用音频流。

默认 target_total=1500 的当前选集为 **1500 首、709 位歌手**，59 个标签全部达标（配额 20~40 首，无缺口）。下载默认 4 线程并发（`--workers N`，`--workers 1` 为串行）；终端会逐任务刷新实时进度（百分比、下载/已存在/失败计数、已用时间、预计剩余时间、最近完成曲目），并在输出目录写入 `download.log`（`--log` 可改路径，`--log -` 关闭日志）。日志逐条记录开始参数、选曲结果、每首下载/跳过/重试/失败和最终统计；`manifest.csv` 记录曲目标签、来源 URL、许可、文件路径与失败原因，支持跳过已存在文件。

支持断点续跑：`--dir` 指定音频目录后，脚本按文件名 `[track_id].mp3` 后缀识别已下载曲目，存在且大小达到门槛即跳过；中断残留的 `.part` 文件不会被当成成品，重新运行会重新下载该曲目。`--manifest`、`--log`、`--meta-dir` 可分别指定路径。

### 修复失败曲目（`lib/tools/dev/mtg_jamendo_repair.py`）

下载完成后，对 `manifest.csv` 中 `status=failed` 的曲目按同标签未使用候选补位；被替换的失败曲目位置保留在 manifest 中，成功补位后写入新曲目。候选同样受歌手上限、许可字段和断点续跑约束。

```bash
# 先查看缺口和每个标签的可用候选数
python lib/tools/dev/mtg_jamendo_repair.py --dir "D:\训练样本\MTG训练集" --dry-run
# 下载补位曲目（失败候选会在下一轮继续换下一首）
python lib/tools/dev/mtg_jamendo_repair.py --dir "D:\训练样本\MTG训练集" --workers 4

# 多标签 manifest 补位：保持候选也有至少 2 个 mood/theme 标签
python lib/tools/dev/mtg_jamendo_repair.py \
  --dir "D:\训练样本\MTG训练集" \
  --manifest "D:\训练样本\MTG训练集\manifest_multilabel.csv" \
  --metadata full --tag-prefix "mood/theme---" --min-tags 2 \
  --workers 4 --max-per-artist 4 --max-rounds 50
```

输出目录会追加 `repair.log`。终端实时刷新修复进度：`[修复 成功数/初始缺口] 百分比 | 成功替换 | 候选失败 | 剩余缺口 | 当前轮次 | 已用 | 预计剩余 | 最近处理曲目`。若某个标签的未使用候选耗尽（例如 `holiday` 池较小），该标签会保留缺口并在结束时列出。

### 完整 autotagging 多标签选集

完整 `autotagging.tsv` 是 `raw_30s_cleantags_50artists.tsv` 的指针文件；后者 55,609 首中每行在 `TAGS` 和额外 tab 列里保存多个标签（95 genre、41 instrument、59 mood/theme，共 195 标签）。脚本已支持解析这些额外列，并可只保留带多个目标标签的曲目：

```bash
# 至少 2 个 mood/theme 标签的多标签训练池
python lib/tools/dev/mtg_jamendo.py \
  --metadata full --tag-prefix "mood/theme---" --min-tags 2 \
  --select-only --dir data/open_datasets/mtg_jamendo_multilabel_audio
```

当前生成的多标签清单：**1501 首**，59 个 mood/theme 标签全部覆盖，平均每首 **2.45** 个标签；其中 343 首与已下载的 1495 首重合。清单和统计在 `data/open_datasets/mtg_jamendo_multilabel_audio/`。正式下载到 D 盘时可指定单独的 manifest，避免覆盖原清单：

```bash
python lib/tools/dev/mtg_jamendo.py \
  --metadata full --tag-prefix "mood/theme---" --min-tags 2 \
  --dir "D:\训练样本\MTG训练集" \
  --manifest "D:\训练样本\MTG训练集\manifest_multilabel.csv" \
  --workers 4 --delay 0.5
```

### 标签系统顺序训练（`lib/tools/dev/train_labels.py`）

训练入口会先整理单标签集和多标签集的样本清单，再按歌手分组划分 train/val/test，随后一次性提取两套数据的声学特征缓存，最后按“单标签 softmax → 多标签 sigmoid”的顺序在 CPU 上训练。多标签模型会以单标签模型权重初始化，两个任务使用同一个歌手分组，避免同一歌手跨集合进入验证/测试集。

```bash
# 只生成样本清单
python lib/tools/dev/train_labels.py \
  --data-dir "D:\训练样本\MTG训练集" \
  --out data\training\label_system --prepare-only

# 正式训练（默认前 60 秒特征；加 --full 使用整首）
python lib/tools/dev/train_labels.py \
  --data-dir "D:\训练样本\MTG训练集" \
  --out data\training\label_system \
  --jobs 4 --seconds 60
```

当前样本清单：单标签 1495 首、多标签 1483 首、唯一曲目 2609 首、865 位歌手；按歌手统一划分后，59 个标签在 train/val/test 都至少出现一次。清单文件位于 `data/training/label_system/splits/`：

- `single_train.csv` / `single_val.csv` / `single_test.csv`
- `multi_train.csv` / `multi_val.csv` / `multi_test.csv`
- `artist_splits.csv`（歌手 → split 映射）

训练产物默认在 `data/training/label_system/`：

- `features_*.jsonl`：逐曲特征缓存，中断后重跑会跳过已完成曲目
- `model_single.json`：单标签模型（权重、标签、归一化参数、指标）
- `model_multi.json`：多标签模型（从单标签模型初始化，含每标签阈值）
- `metrics.json` / `training_summary.txt`：验证/测试指标汇总
- `train.log`：训练日志

### MTG 数据治理与 60 秒分布审计（`lib/tools/dev/mtg_audit.py`）

阶段 0 把单标签和多标签 manifest 合并成 2632 首主表（2609 成功、23 失败、369 首重叠），记录标签并集、单标签目标、来源清单、时长、许可、音频 MD5 重复组，并标记 `<60s` 与 `>600s` 曲目。阶段 1 对成功音频按生产默认口径取 **60 秒**特征，复用 `audit_runner` 的并行/缓存链路，输出总体能量/动态/走向/速度/质心/低频/紧张度分布、按单标签和多标签分组的统计，并与旧 313/303 首审计基线对照。该工具只报告分布偏移，不改动阈值。

```bash
python lib/tools/dev/mtg_audit.py \
  --data-dir "D:\训练样本\MTG训练集" \
  --out data\open_datasets\mtg_jamendo_audit \
  --jobs 4
```

主要产物：

- `master.csv` / `master_summary.json`：阶段 0 主表与治理统计
- `audit_60s.json`：阶段 1 总体/标签分布/旧基线对照
- `audit_60s_report.txt`：可读摘要
- `audit_60s_cache.json`：按曲目缓存，重跑跳过已完成项

### MTG 阶段 2：向量 AUC 与库模式门槛复现（`lib/tools/dev/mtg_stage2.py`）

阶段 2 只读取阶段 1 的 60 秒缓存，不重新分析音频：

```bash
python lib/tools/dev/mtg_stage2.py \
  --audit data\open_datasets\mtg_jamendo_audit \
  --out data\open_datasets\mtg_jamendo_audit
```

输出 `stage2_vectors.json` 与 `stage2_report.txt`：

- 单标签同 tag / 跨 tag 配对 AUC：音色七维、情绪二维，附每维 AUC；
- 旧 313 首语料同口径 AUC 对照；
- 音色/情绪两套向量在 0.85/0.90/0.93/0.95 门槛下的库模式质量：
  组数、最大簇占比、单曲簇占比、簇内/簇间质心相似度、分离度、标签 Jaccard 提升；
- 旧 313 首同门槛的聚类结构对照。

当前结果：MTG 音色等权 AUC 约 **0.557**（旧 313 约 0.573），情绪二维 AUC 约 **0.510**（接近随机）；
音色 0.90/0.93 的簇粒度与旧语料相近，情绪 0.93 在 MTG 上明显更粗；所有门槛下标签 Jaccard 提升都很小。
工具只报告结果，不修改默认门槛。

### MTG 阶段 3：自动分段 + `--whole` 对账容差复现（`lib/tools/dev/mtg_stage3.py`）

阶段 3 抽样 36 首（含 `<60s`、`>600s`、多标签/交叉曲和按标签分层样本），逐首运行标准自动分段草稿和 `lib/main.py --struct ... --whole`，按旧参考容差统计三轴绝对差：

- 效价 ≤ 0.30
- 唤醒 ≤ 0.18
- 能量 ≤ 0.10

```bash
python lib/tools/dev/mtg_stage3.py \
  --audit data\open_datasets\mtg_jamendo_audit \
  --out data\open_datasets\mtg_jamendo_audit
```

样本清单写入 `stage3_sample.csv`，逐曲草稿/对账结果在 `tracks/<track_id>/`，汇总写入 `stage3_results.json` 与 `stage3_report.txt`。脚本按曲目保留结果，可断点续跑；`--prepare-only` 只生成抽样清单。

### MTG 阶段 4：史诗感构念外部验证（`lib/tools/dev/mtg_stage4.py`）

阶段 4 使用分叉文档冻结的“史诗感”规则（5 项前提满足 4 项才命中，置信度上限 0.45），在整首特征上对 MTG 单标签 epic 与多标签 epic 做外部验证；不根据结果调整规则。

```bash
python lib/tools/dev/mtg_stage4.py \
  --audit data\open_datasets\mtg_jamendo_audit \
  --out data\open_datasets\mtg_jamendo_audit
```

输出 `stage4_epic.json` 与 `stage4_report.txt`，包含正/负样本命中率、响亮但不史诗负样本命中率、条件数 AUC、`recall>=0.30` 时 precision 和各前提命中次数。多标签缺失标签只作为弱负例，结论以单标签 epic 为主。当前结果未优于旧 S7 参考（单标签 epic 命中 4/29=13.8%，旧 S7 3/14=21.4%）。

### 旧语料同引擎重审（`lib/tools/dev/mtg_baseline.py`）

旧 `audit_final.json` / `audit.json` 是旧版本引擎生成的（v2.12 / v2.9）。为了和 MTG 审计做严格同口径比较，本工具用当前引擎重算旧 313 首的 60 秒与整首特征，并统计旧 artifact 与整首重审的逐曲差异：

```bash
python lib/tools/dev/mtg_baseline.py \
  --out data\open_datasets\mtg_jamendo_audit \
  --jobs 4
```

输出 `old_baseline_reaudit.json` / `old_baseline_reaudit.txt`；该步骤耗时为十几分钟量级，可手动执行。

### 3.0.0 器乐识别基础（OpenMIC-2018，阶段 0~2）

新增 `lib/instruments/features.py` 与 OpenMIC 数据工具：

```bash
# 阶段 0/1：生成 20 类稀疏标注主表与 train/val/test 分组
python lib/tools/dev/openmic_data.py \
  --openmic-dir "D:\训练样本\器乐训练集\openmic-2018" \
  --out data\open_datasets\openmic_2018

# 阶段 2：全量 10 秒窗口特征提取（可断点续跑，耗时较长，建议手动执行）
python lib/tools/dev/openmic_features.py --jobs 4
```

输出：

- `data/open_datasets/openmic_2018/openmic_manifest.csv`
- `openmic_summary.json`、`openmic_classes.json`
- `openmic_features.jsonl`（特征缓存）

标注口径：`relevance >= 0.5` 为正例；`relevance < 0.5` 为已观察负例；未出现在 aggregated-labels 中的类别是**未观察**，不能直接当负例。官方 test 作为冻结测试集；从官方 train 按 artist 抽 val，train/val 无 artist 重叠。特征为纯 Python 的 30 项基础声学量 + 12 维 chroma；20,000 段 OpenMIC 特征提取属于耗时命令，建议手动挂机执行。

### 器乐多标签模型（阶段 3）

```bash
python lib/tools/dev/train_instruments.py \
  --manifest data\open_datasets\openmic_2018\openmic_manifest.csv \
  --features data\open_datasets\openmic_2018\openmic_features.jsonl \
  --out data\open_datasets\openmic_2018
```

模型为 20 类独立 sigmoid 的小型 MLP（输入 42 维、隐藏 32、输出 20），使用 masked BCE；未观察类别不参与损失和指标。每类阈值在 val 上校准，test 冻结评估。

当前结果：

- val：micro-F1 0.7220，macro-F1 0.6979，mAP 0.6791
- test：micro-F1 **0.7004**，macro-F1 **0.6772**，mAP **0.6706**
- 强项包括 piano、guitar、violin、drums、voice；弱项包括 flute、bass、accordion、clarinet
- 输出为多个独立 POSITIVE 类别，可表达组合，但当前阈值偏 recall，组合中会包含较多低置信 FP；推理层还需要置信度/top-k/组合门槛

产物：`instrument_model.json`、`instrument_metrics.json`、`instrument_report.txt`、`instrument_training.log`。

### 器乐识别推理与报告集成（阶段 4）

新增 `lib/instruments/inference.py`，将模型接入 CLI/GUI/viewer，默认关闭，显式 `--instruments` 才执行：

```bash
python lib/main.py 歌.mp3 --instruments --json
python lib/main.py 歌.mp3 --instruments --instrument-window-details --json
```

- 10 秒滑窗（默认 hop 5 秒），整曲按 mean/max 聚合；
- 每类概率与阈值结合，输出最多 top-k 个器乐组合（默认 5）；
- 默认组合最低平均置信度 0.5，偏保守；可用 `--instrument-min-confidence` 调整；
- 默认窗口支持率门槛 0.5；达不到门槛的类别进入 `uncertain`，不进入 `instruments`；可用 `--instrument-min-window-support` 调整；
- 结果带 `status`：`ok` / `uncertain` / `no_strong_match` / `filtered`；
- 输出 `instruments` 字段，带模型来源、窗口数、每类 mean/max 概率、窗口支持率；
- 文本和 Markdown 报告显示“器乐识别”行，viewer 增加对应块；
- GUI 单曲页和流水线分析页增加器乐识别复选框（默认关闭）；
- 没有 `--instruments` 时，报告 JSON/文本与旧行为保持一致。

段落级输出：

- `--struct --instruments` 时，顶层仍保留全曲 `instruments`，同时每个段落写入
  `analysis[i].report.instruments` 与 `finalReport.sections[i].instruments`；
- 每个段落按自身 `segment_start`/`segment_end` 做滑窗推理，结果带 `range`；
- 普通 `--segments` 报告的每个 segment 也会附带 `instruments`；
- 段落共享同一份解码音频，避免每段重复读取整首文件。

器乐黑白名单：

```bash
python lib/main.py 歌.mp3 --instruments --instrument-blacklist voice --json
python lib/main.py 歌.mp3 --instruments --instrument-whitelist piano,violin
python lib/main.py 歌.mp3 --instruments --instrument-policy instrument_policy.json
```

策略顺序为：模型概率与阈值 → 白名单 → 黑名单 → 窗口支持率 → top-k。黑名单优先；名单在 top-k 之前生效；被过滤且原本达标的预测保留在 `suppressed` 中（含 `reason`），不做静默丢弃。策略文件格式：

```json
{"whitelist": ["piano", "violin"], "blacklist": ["voice"]}
```

CLI 非空名单会覆盖策略文件中的同类名单；未知乐器名直接报错。默认名单为空，保持现有输出行为；全曲与段落使用同一策略。GUI 中的白/黑名单输入框为可编辑下拉框：可从 20 类乐器中选择并追加到逗号分隔名单，也可直接手动输入。

### 外部评估目标类子集清单（3.5.2）

本地没有 FSD50K / Slakh2100 数据，且当前环境无法访问 Zenodo/HuggingFace。先使用集合生成器，等用户手动下载 metadata 后生成待下载样本清单（不自动下载音频）：

```bash
python lib/tools/dev/instrument_external_subset.py \
  --fsd-eval-csv FSD50K.ground_truth/eval.csv \
  --fsd-metadata-csv FSD50K.metadata/clips_info_eval.csv \
  --slakh-metadata-dir slakh2100/test \
  --out-dir data\open_datasets\instrument_external \
  --fsd-max-total 1500 --fsd-max-per-class 100 --slakh-max-tracks 40
```

默认只保留最多 **1,500 个 FSD50K clips** 和 **40 首 Slakh 曲目**，按目标类轮转抽样，避免全量下载；可用参数调整上限。Slakh 默认只取 **mix + MIDI + metadata**，不下载 stems；只有显式加 `--slakh-include-stems` 才下载分轨，体积会显著增大。粗略下载体积估算（实际可能低于上限，取决于 metadata 中可用目标样本数）：

- FSD50K：0.86 MB/clip × 1,500 ≈ **1.29 GB**；若用 2,000 clips ≈ **1.72 GB**；
- Slakh：仅 mix+MIDI 约 15 MB/曲目 × 40 ≈ **0.59 GB**（实际区间约 0.4–0.8GB）；
- 默认 FSD50K 1,500 + Slakh 40 合计约 **1.9 GB**（按 Slakh 0.6GB 估算）；
- 若包含全部 stems，Slakh 约 50 MB/曲目，40 首 ≈2.0GB，需单独核算；
- 若必须严格 ≤2GB：可用 `--slakh-max-tracks 30`，预计合计约 1.6–1.7GB；
- 本地执行下载时建议预留 3–4GB 临时空间。

输出：

- `fsd50k_target_manifest.csv`
- `slakh_target_manifest.csv`（包含 `download_scope`、`midi_expected_dir`、`stems_expected_dir` 等）
- `target_subset_summary.json`（包含 `available_target_samples`、选中数量和 `estimated_download_gb`）

目标类别定义见 `data/open_datasets/instrument_external/target_classes.json`：当前 20 类 + 扩展候选（`harp`、`viola`、`doublebass`、`oboe`、`horn`、`harmonica`、`pipeorgan`、`bongo` 等）。脚本会把标签归一为 canonical class，并区分 `benchmark_classes` 与 `expansion_classes`；音频本体需要用户按清单手动下载。

目标清单生成后，使用外部下载器按“单文件 Range 分块多线程、文件之间顺序执行”下载；每个文件显示百分比、字节数和速度，支持分块断点续传。下载器现在按任务逐个探测和下载，不会先扫描全部 577 个文件再启动；探测优先使用短超时 GET Range 0-0，避免 HEAD 被防火墙拦截导致“无进度”。FSD50K 以下命令使用已验证可访问的 `https://aifasthub.com/`（`hf-mirror.com` 可作为备用）：

```powershell
# 1. FSD50K labels（metadata 很小，本地手动准备）
curl.exe -L "https://aifasthub.com/datasets/Fhrozen/FSD50k/resolve/main/labels/eval.csv" `
  -o data\open_datasets\instrument_external\fsd50k_eval.csv

python lib\tools\dev\instrument_external_subset.py `
  --fsd-eval-csv data\open_datasets\instrument_external\fsd50k_eval.csv `
  --out-dir data\open_datasets\instrument_external `
  --fsd-max-total 1500 --slakh-metadata-dir "路径\slakh2100\test"

# 2. 下载 FSD50K 选中 clips
python lib\tools\dev\instrument_external_download.py `
  --manifest data\open_datasets\instrument_external\fsd50k_target_manifest.csv `
  --url-template "https://aifasthub.com/datasets/Fhrozen/FSD50k/resolve/main/clips/eval/{item_id}.wav" `
  --out-dir D:\训练样本\乐器外部\fsd50k `
  --threads 4 --chunk-size 1048576 --file-workers 4
```

已验证：`aifasthub.com` 上 `clips/eval/37199.wav` 直链可下载（529,278 字节，WAV 44.1kHz/16-bit/单声道）；项目下载器通过 Range 分块和进度显示完成该文件下载。`10000.wav` 并非 eval clip，因此返回 404 属于正常现象。

### GitHub Actions 下载 FSD50K 目标子集

本地 aifasthub 速度慢时，可使用 `.github/workflows/instrument-fsd50k-download.yml` 在 GitHub Actions runner 上从 HuggingFace 官方源下载并打包：

```text
Actions → Download FSD50K target subset → Run workflow
```

可调输入：

- `fsd_max_total`（默认 1500）
- `threads`（默认 8）
- `url_template`（默认 `https://huggingface.co/datasets/Fhrozen/FSD50k/resolve/main/clips/eval/{item_id}.wav`）
- `retention_days`（默认 7）

完成后下载 artifact `fsd50k-selected-clips`，其中包含：

```text
fsd50k_selected_clips.tar.gz
fsd50k_target_manifest.csv
target_subset_summary.json
```

artifact 到期会被 GitHub 自动清理，避免长期占用存储。当前本地项目没有 `.git`，需要你先把工作流文件提交到 GitHub 仓库后手动触发。

### GitHub Actions 下载 FSD50K dev 校准子集

为避免直接使用 benchmark v1 调阈值，新增独立校准集工作流：

```text
.github/workflows/instrument-fsd50k-dev-calibration.yml
Actions → Download FSD50K dev calibration subset → Run workflow
```

默认参数：

- `fsd_max_total`：300
- `fsd_max_per_class`：30
- `threads`：8
- `url_template`：`https://huggingface.co/datasets/Fhrozen/FSD50k/resolve/main/clips/dev/{item_id}.wav`
- `retention_days`：7

artifact `fsd50k-dev-calibration` 包含 dev 目标子集 tar、manifest、summary；只用于独立校准/验证，不与 benchmark v1 调参混用。

### GitHub Actions 下载 Slakh2100 test 子集

`.github/workflows/instrument-slakh-download.yml` 提供同样的手动工作流，只下载 `mix.flac + all_src.mid`，不下载 stems：

```text
Actions → Download Slakh2100 test subset → Run workflow
```

输入：

- `max_tracks`（默认 40；设为 0 下载全部 test tracks）
- `track_ids`（可选，逗号分隔的 `TrackXXXXX`；填写后覆盖 max_tracks）
- `threads`（默认 8）
- `host`（默认 `https://huggingface.co`，可改为 `https://aifasthub.com`）
- `retention_days`（默认 7）

完成后下载 artifact `slakh2100-selected-mix-midi`，包含：

```text
slakh_selected_mix_midi.tar.gz
slakh_download_tasks.csv
```

注意：Slakh 的 MIDI 文件在 HF 镜像里使用 `all_src.mid`，不是多个分轨 `midi/Sxx.mid`；解压后路径为 `test/TrackXXXXX/mix.flac` 与 `test/TrackXXXXX/midi/all_src.mid`。

Slakh2100 默认清单的 `audio_expected_path` 是 `test/<track>/mix.flac`。HF 镜像 `DreamyWanderer/Slakh2100-FLAC-Redux-Reduced` 的实测目录形如 `data/test/TrackXXXXX/mix.flac`，因此模板可用：

```powershell
python lib\tools\dev\instrument_external_download.py `
  --manifest data\open_datasets\instrument_external\slakh_target_manifest.csv `
  --url-template "https://hf-mirror.com/datasets/DreamyWanderer/Slakh2100-FLAC-Redux-Reduced/resolve/main/data/{audio_expected_path}" `
  --out-dir D:\训练样本\乐器外部\slakh2100 `
  --threads 4 --chunk-size 1048576 --file-workers 4
```

MIDI 文件在 HF 的 Slakh 镜像中可能命名为 `all_src.mid`，路径与官方 `midi/` 目录不一定相同；请先确认所用镜像的文件树，再用带 `url`、`path` 列的 tasks CSV 下载。下载策略：

- 服务器支持 Range：**文件之间顺序下载**，单文件内部用 `--threads` 分块多线程；
- 服务器不支持 Range：自动回退为**多文件多线程**，并发文件数由 `--file-workers` 控制（默认 4），每个文件内部单线程流式下载并显示进度；
- 断点续传：Range 模式保留 `.parts` 分块文件，重跑时跳过已完成分块。

### 器乐稳健性审计（3.5.2）

```bash
python lib/tools/dev/instrument_robustness.py \
  --manifest data\open_datasets\openmic_2018\openmic_manifest.csv \
  --features data\open_datasets\openmic_2018\openmic_features.jsonl \
  --model data\open_datasets\openmic_2018\instrument_model.json \
  --out data\open_datasets\openmic_2018

python lib/tools/dev/instrument_descriptor_seeds.py --seeds 42,43,44

python lib/tools/dev/instrument_external_audit.py --limit 120 --seconds 60
```

输出文件：

- `instrument_robustness.json` / `.txt`：校准、温度缩放、拒识/覆盖率、单次描述轴实验；
- `instrument_descriptor_seeds.json` / `.txt`：多随机种子描述轴对比；
- `instrument_external_audit.json` / `.txt`：MTG 弱标签外部域诊断与长音频窗口一致性。

#### 1. 校准与拒识（OpenMIC 测试集）

- 当前模型 test ECE 0.0766 / Brier 0.1835，平均置信度 0.5059 vs 观测准确率 0.4293；
- 温度缩放 T=1.20 后 test ECE 0.0740 / Brier 0.1820，改善有限；
- 置信度门槛 0.9 时覆盖率 65.66%，test micro-F1 从 0.7004 提升到 0.7196；
- 单纯靠置信度拒识只能以明显覆盖率损失换取有限收益。

#### 2. 多随机种子描述轴实验

追加 6 条 `mood.descriptors` 音色轴，三种随机种子（42/43/44）的结果：

| 指标 | 基线均值±标准差 | +描述轴均值±标准差 | 差值 |
| --- | ---: | ---: | ---: |
| val micro-F1 | 0.7205±0.0022 | 0.7242±0.0029 | +0.0038 |
| val macro-F1 | 0.6964±0.0021 | 0.7011±0.0023 | +0.0046 |
| val mAP | 0.6841±0.0054 | 0.6882±0.0018 | +0.0041 |
| test micro-F1 | 0.7029±0.0030 | 0.7010±0.0031 | **-0.0020** |
| test macro-F1 | 0.6800±0.0036 | 0.6782±0.0026 | **-0.0018** |
| test mAP | 0.6717±0.0039 | 0.6721±0.0043 | +0.0005 |

- 单次实验（seed=42）的 test 增益不能复现；
- 验证集有小幅正增益，但测试集没有稳定收益，**不升级生产模型**；
- 描述轴目前不构成可靠的鲁棒性提升，只保留为后续实验候选。

#### 3. 外部域与长音频一致性（MTG 弱标签）

本地 MTG 音频中 1,325 首有可映射的 instrument 标签，随机抽取 120 首、每首分析前 60 秒：

- 弱标签微 F1 **0.3587**，正例召回 0.6178，弱精确率 0.2527；
- 平均每首预测 4.58 个器乐，外部域误报偏多；
- 弱标签是上传者标签，不是人工 mask；这只能作为域外诊断，不能当作正式 benchmark；
- FSD50K / Slakh 当前未本地下载，因此本轮没有执行它们的正式外部域测试；
- 长音频整曲输出与窗口级并集：Jaccard 0.5218，整曲类别全部出现在某个窗口，但仅约 52% 的窗口级类别进入整曲 mean 聚合结果；
- 说明窗口级结果有较多间歇性/不稳定命中，默认 mean 聚合会过滤掉这些命中，但目前缺少“窗口支持率门槛”的稳定化策略。

#### 4. 窗口支持率门槛的初步效果

新增 `min_window_support=0.5` 后，用同一批 120 首 MTG 弱标签音频复跑：

| 指标 | 门槛前 | 门槛后 |
| --- | ---: | ---: |
| 弱 micro-F1 | 0.3587 | 0.3525 |
| 弱精确率 | 0.2527 | 0.2495 |
| 正例召回 | 0.6178 | 0.6000 |
| 平均预测类别数 | 4.58 | 4.51 |
| 整曲/窗口 Jaccard | 0.5218 | 0.5138 |

默认 0.5 门槛只筛掉少量预测，**没有实质改善外部域误报**；说明当前外部误报多数不是单个窗口孤立命中，而是跨窗口稳定出现，单靠窗口支持率不足以保证鲁棒性。需要进一步做：

- 更高的窗口支持率门槛或支持率校准实验；
- 概率校准/拒识策略；
- 正式外部域 benchmark（FSD50K / Slakh 目标类子集）；
- 在新类别/新数据扩展前设置外部域准入门槛。

#### 5. 置信度与窗口支持率多档位扫描（3.5.2）

```bash
python lib/tools/dev/instrument_gating_sweep.py --limit 120 --seconds 60
```

输出 `instrument_gating_sweep.json` / `.txt`，并在 `instrument_gating_cache.jsonl` 缓存窗口概率。

OpenMIC test 的 `min_confidence` 扫描：

| min_confidence | micro-F1 | precision | recall | macro-F1 |
| ---: | ---: | ---: | ---: | ---: |
| 0.3 | 0.7012 | 0.5986 | 0.8461 | 0.6783 |
| 0.4 | **0.7034** | 0.6104 | 0.8298 | **0.6800** |
| 0.5 | 0.6984 | 0.6422 | 0.7653 | 0.6711 |
| 0.6 | 0.6749 | 0.6813 | 0.6686 | 0.6379 |
| 0.7 | 0.6187 | 0.7509 | 0.5260 | 0.5575 |
| 0.8 | 0.5082 | 0.8280 | 0.3666 | 0.4097 |

MTG 弱标签（120 首、60 秒）：

- 固定 `min_confidence=0.5` 时，`min_window_support` 从 0.3 提高到 0.9，弱 micro-F1 约 0.359→0.366，但平均预测类别数 4.58→3.17；
- 固定 `min_window_support=0.5` 时，`min_confidence` 从 0.5 提高到 0.8，弱 micro-F1 0.353→0.402，但平均预测类别数 4.51→1.73，OpenMIC test micro-F1 降到 0.508；
- 单靠全局置信度和支持率门槛无法同时保住 OpenMIC 精度和外部域精度，阈值调高只是换取覆盖/召回；
- 当前不修改默认 `min_confidence=0.5`、`min_window_support=0.5`；这些参数保留为显式控制项，后续需要正式外部域 benchmark 再做校准。

### 特征层 v2 实验（3.5.2）

新增实验特征模块：

- `lib/instruments/features_v2.py`：`instrument-features-v2`，54 维；
  - 保留原 v1 42 维；
  - 新增 12 维高采样率（约 11 kHz）频谱特征：
    - 250–1000 / 1000–2500 / 2500–4000 / 4000–Nyquist 频段能量；
    - 高频段质心、85/95% 滚降；
    - 高频谱平坦度、谱峰能量占比、过零率、谱通量、高频能量占比。

小样本验证：

```text
12 条 OpenMIC 样本，单进程约 9 秒，0 错误
```

全量 20,000 条提取耗时较长（单进程约 4 小时，多进程可缩短），按约定由你手动执行：

```powershell
python lib\tools\dev\openmic_features_v2.py --jobs 4 --out data\open_datasets\openmic_2018
```

生成：

```text
data/open_datasets/openmic_2018/openmic_features_v2.jsonl
```

提取完成后可训练 v2 候选模型：

```powershell
python lib\tools\dev\train_instruments.py `
  --feature-set v2 `
  --features data\open_datasets\openmic_2018\openmic_features_v2.jsonl `
  --out data\open_datasets\openmic_2018\experiments\v2_model
```

当前 `features_v2` 仍是实验特征，不接入生产推理；只有 v2 候选在 OpenMIC val/test + FSD dev 上验证通过后才会进入默认模型。

v2 训练验收结果（2026-12-23）：

| 模型 | OpenMIC val micro-F1 | val mAP | test micro-F1 | test mAP | FSD dev F1 | dev precision | dev recall | dev mAP |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| v1 基线 | 0.7220 | 0.6791 | 0.7004 | 0.6706 | 0.2896 | 0.1860 | 0.6536 | 0.3151 |
| v2（54 维） | 0.7135 | 0.6676 | 0.7011 | 0.6616 | 0.2809 | 0.1814 | 0.6214 | 0.3009 |

v2 仅在 test micro-F1 上基本持平（+0.0007），OpenMIC val、mAP 和 FSD dev 均退化；因此不替换生产模型，benchmark v1 未用于本轮选择。该结果满足“当前全流程验证后误差仍大”的条件，可启动“器乐新思路”独立分叉实验。

### 训练策略候选实验（3.5.2）

`train_instruments.py` 新增：

- `--input-noise`：训练时对标准化特征加入高斯噪声；
- `--pos-weight-power`：对正样本权重做幂调节（1.0=原行为，0.5=降低正样本偏置）。

实验脚本：

```bash
python lib/tools/dev/instrument_training_experiments.py \
  --out data\open_datasets\openmic_2018\experiments
```

结果（OpenMIC val/test + FSD dev；benchmark v1 未参与本轮调参）：

| 配置 | test micro-F1 | test mAP | dev F1 | dev precision | dev recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| baseline | 0.7004 | 0.6706 | 0.2896 | 0.1860 | 0.6536 |
| noise_power | 0.7076 | 0.6703 | 0.2937 | 0.2098 | 0.4893 |
| wide_noise_power | 0.7029 | 0.6734 | 0.2777 | 0.1902 | 0.5143 |
| noise_only | 0.7005 | 0.6719 | 0.2810 | 0.1803 | 0.6357 |
| strong_noise | 0.7060 | 0.6721 | 0.2588 | 0.1688 | 0.5536 |

概率集成（baseline + noise_power + wide_noise_power）在 OpenMIC test 可达 micro-F1 0.7113、mAP 0.6721，但 dev F1 仅 0.2946、recall 0.5571；没有稳定改善外部域。

结论：

- `noise_power` 在 OpenMIC 上略有提升，但外部 dev recall 明显下降，不以 F1 换 recall 的方式升级默认模型；
- 其余配置及集成未通过外部 dev 验收；
- 生产模型和默认训练参数保持不变；
- 下一阶段应转向**特征提取/域适应**，而不是继续只调正则化和正样本权重。

### FSD50K / Slakh2100 外部 benchmark（3.5.2）

外部样本到位后可运行：

```bash
python lib/tools/dev/instrument_external_benchmark.py \
  --fsd-dir data\open_datasets\instrument_external\fsd50k \
  --fsd-labels data\open_datasets\instrument_external\fsd50k_eval.csv \
  --slakh-dir data\open_datasets\instrument_external\slakh2100 \
  --out data\open_datasets\instrument_external
```

输出 `instrument_external_benchmark.json` / `.txt`，包含每类 support、precision、recall、F1。

当前结果（外部 benchmark v1）：

| 数据集 | 样本 | micro-F1 | precision | recall | mean_predicted | 说明 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| FSD50K | 683 clips | 0.3172 | 0.2110 | 0.6388 | 3.34 | 当前模型可评估 10 类；FSD 标签为 smeared 标签 |
| Slakh2100 | 40 tracks，前 60 秒 | 0.3822 | 0.3680 | 0.3976 | 6.73 | 标签由 all_src.mid MIDI program 推导（已用 mido 校验 40/40 一致）；仅 5 类 support≥20 |

FSD50K 上模型 recall 尚可但 precision 明显偏低，外部域误报较多；Slakh 中 piano/guitar/synthesizer 等较强，但 Slakh 每类样本量不足，只有 bass、drums、guitar、piano、synthesizer 达到 support≥20，其他类别不能据此作正式结论。

结论：外部 benchmark v1 已可复现，但模型仍未达到可宣布稳健性达标的程度；暂不扩展训练类别/数据，继续做校准、拒识和高质量外部验证。

### 外部错误分析（3.5.2）

```bash
python lib/tools/dev/instrument_external_error_analysis.py \
  --input data\open_datasets\instrument_external\instrument_external_benchmark.json \
  --out data\open_datasets\instrument_external
```

输出 `instrument_external_error_analysis.json` / `.txt`。

主要发现：

- FSD50K 高置信误报：`piano` 428、`mallet_percussion` 369、`accordion` 169、`guitar` 149；FP 平均置信度 0.787，TP 平均置信度 0.817，置信度几乎无法区分；
- FSD50K 漏检：`guitar` 58、`voice` 47、`trumpet` 34、`bass` 32；
- Slakh 误报：`mallet_percussion` 26、`cello` 23、`clarinet` 17、`violin` 17、`flute` 16；漏检：`drums` 35、`bass` 31、`voice` 19、`guitar` 15；
- Slakh TP 平均置信度 0.7611，FP 平均 0.6217，置信度有一定区分力，但高置信误报仍存在；
- FSD50K 高置信误报的原始标签常是 `Harp`、`Harmonica`、`Mallet_percussion` 等未被当前 20 类模型完整覆盖的声源；
- FSD50K 的 10 个当前模型类别未被其类表覆盖：`banjo`、`cello`、`clarinet`、`flute`、`mandolin`、`saxophone`、`synthesizer`、`trombone`、`ukulele`、`violin`；
- 因此 FSD50K benchmark 只能验证 10 个当前类别，其余类别需依赖 Slakh 或其他外部数据。

下一步应基于这些错误做标签/特征/模型定位，并建立与 benchmark 独立的校准集，不要用 benchmark 直接调阈值。

### FSD50K dev 外部校准（3.5.2）

在 dev 校准集（300 clips）上运行校准：

```bash
python lib/tools/dev/instrument_external_calibration.py \
  --manifest data\open_datasets\instrument_external\calibration\fsd50k_target_manifest.csv \
  --audio-root data\open_datasets\instrument_external\calibration \
  --out data\open_datasets\instrument_external\calibration
```

得到：

- 温度：`T=3.90`
- 10 个 FSD 可映射类别的每类阈值
- dev 结果：baseline micro-F1 0.2896 → calibrated 0.3333，precision 0.1860 → 0.2318，recall 0.6536 → 0.5929

但用冻结 benchmark v1 验收时：

| 数据集 | baseline micro-F1 | calibrated micro-F1 | delta |
| --- | ---: | ---: | ---: |
| FSD50K | 0.3172 | 0.3100 | -0.0072 |
| Slakh2100 | 0.3822 | 0.3182 | -0.0640 |

结论：dev 校准出现明显过拟合/域偏移，**不写入生产模型**；保留 `calibration_v1.json` 作为失败基线。后续应先尝试 dev 内交叉验证和阈值收缩，或直接转向更稳健的特征/训练方法。

校准验收代码：

```bash
python lib/tools/dev/instrument_external_calibration_eval.py \
  --calibration data\open_datasets\instrument_external\calibration\calibration_v1.json \
  --out data\open_datasets\instrument_external
```

## JSON 提纯与压缩（`lib/tools/compact_json.py`）

大音频的 `--struct` / `--json` 产物会到 MB 级（一份 88 段的 `result3.json` 是 1030 KB）。
这个工具按档位裁剪或压缩它：

```bash
python lib/tools/compact_json.py 报告.json                          # 默认 lean，写 报告.compact.json
python lib/tools/compact_json.py 报告.json --profile mini --out 小.json
python lib/tools/compact_json.py 报告.json --gzip                   # 写 报告.compact.json.gz
python lib/tools/compact_json.py 报告.json --profile full --pretty  # 字段不动，只保留缩进
python lib/tools/compact_json.py - --profile mini --out 小.json         # 从标准输入读（管道 / GUI 内存报告）
python lib/tools/compact_json.py - --profile lean --out -               # 写到标准输出、不写文件
```

输入路径写 `-` 表示从标准输入读纯文本 JSON（`.json.gz` 仍需给文件路径）；`--out -` 把提纯后的 JSON
写到标准输出、不写文件（不能与 `--gzip` 同用；摘要走 stderr）。

| 档位 | 做什么 | `result3.json`（88 段，1030 KB） |
| --- | --- | --- |
| `full` | 字段一个不动，只去掉缩进空白（默认输出紧凑单行） | 567 KB（-45%） |
| `lean`（默认） | 去掉明细：每个报告的 `descriptors` / `segments`，`audio` 里的 `cues` / `chroma` | 249 KB（-76%） |
| `mini` | 只要结论：报告只留核心字段，文档级去掉 `wholeReport` / `reconcile` | 134 KB（-87%） |

再叠 `--gzip`：`full` 54.7 KB（-95%）、`lean` 29.5 KB（-97%）、`mini` 16.6 KB（-98%）。

- 支持三种输入形态：**单曲报告、报告数组、`--struct` 分段文档**；输入本身是 `.json.gz` 也能直接读。
- **`lean` / `mini` 的产物仍能拖进 `lib/tools/viewer.html`**（已用 viewer 冒烟验证：`tr=89 seg=88 svg=2`）；
  `lean` 只是详情里的「音频特征 / 描述特征 / 等分窗口」少了几块。
- `mini` 保留的**报告**字段：`title/valence/arousal/energy/intensity/confidence/dominant/description/
  summary/tags/mixture/texture/fingerprint/tied/label_state/label_margin/label_confidence/
  dominant_source/labels/tag_scope`；`finalReport` 另保留 `sections/coverage/total_duration/contrast/
  highlights/label_distribution/tag_weights/tag_groups/polarities/dimension_confidence`。
- 输出是确定性的（gzip 用 `mtime=0`，同输入同字节）；默认输出 `<原名>.compact.json`（`--gzip` 则 `.json.gz`）。
- 终端会打印「档位 / 形态 / 原始 KB → 输出 KB（压缩百分比）/ 已写入」。

## 目录结构

```
music-mood-analysis/
├── gui.py                     # 桌面 GUI（PyQt5，可选）：把 main.py 与全部工具收进一个窗口
├── lib/                       # 核心代码（纯标准库，可单独拷走复用）
│   ├── main.py                    # 运行入口（把 lib/ 加进 sys.path 再交给 mood.cli）
│   ├── mood/
│   │   ├── __init__.py            # 对外 API
│   │   ├── __main__.py            # python -m mood（需 lib 在 sys.path）
│   │   ├── model.py               # MoodReport 数据模型
│   │   ├── emotion.py             # 效价-唤醒度平面 → 情绪 / 并列 / 标签
│   │   ├── pcm.py                 # PCM 解码（含 µ-law / A-law 查表）
│   │   ├── wavfile.py             # WAV 解析（手写 RIFF）
│   │   ├── audiofile.py           # 容器分派：WAV / AIFF / AU / 裸 PCM + 转码入口
│   │   ├── transcode.py           # 可选的外部解码器桥（ffmpeg）
│   │   ├── audio_errors.py        # 音频异常
│   │   ├── dsp.py                 # FFT、窗函数、频谱统计、chroma、节拍自相关
│   │   ├── audio_features.py      # 音频特征提取（降采样 + 稀疏频谱窗）
│   │   ├── audio_mood.py          # 音频特征 → 情绪坐标 + 分段情绪
│   │   ├── descriptors.py         # 描述层：音色/节奏/和声/动态/质感 + 细分标签
│   │   ├── fingerprint.py         # 音色指纹（七维向量）与相似度 / 排序
│   │   ├── emotion_vector.py      # 情绪向量（V/A 两维）与相似度 / 排序
│   │   ├── vectors.py             # 相似度度量的唯一口径（mood.vectors）
│   │   ├── sections.py            # 结构化分段：解析、逐段分析、跨段汇总
│   │   ├── media.py               # 音频输入分派
│   │   ├── report.py              # 终端 / Markdown / JSON 渲染
│   │   ├── help.py                # 集中帮助主题
│   │   ├── version.py             # 版本号（唯一来源）
│   │   └── cli.py                 # 命令行
│   └── tools/
│       ├── sections_gen.py        # 按乐段生成结构化分段文本
│       ├── auto_sections.py       # 自动分段草稿（标准版）：猜边界，输出 --struct 兼容文本（独立工具）
│       ├── auto_sections_high_precision.py  # 自动分段草稿（高精度版）：边界精修 / 重复一致性 / 稳定元数据
│       ├── library.py             # 库模式：批量扫描 + 音色指纹聚类 + 索引/CSV/M3U
│       ├── compact_json.py        # JSON 提纯 / 压缩（档位 full / lean / mini，可选 gzip）
│       ├── viewer.html            # 报告查看器
│       ├── player.html            # 跟播播放器：音频 + 分段 JSON，播放时同步显示当前段分析
│       ├── sections_editor.html   # 分段草稿编辑器（播放器式标注，导出 --struct 文本）
│       └── dev/                   # 开发/审计类工具（不是日常外围工具）
│           ├── synth.py           # 测试/示例用的标准库音频合成
│           ├── corpus_audit.py    # 语料审计：匹配下载目录与语料 CSV，输出校准分布表（--jobs / --cache）
│           ├── audit_runner.py    # 审计执行器：子进程分片 + 缓存
│           ├── audit_worker.py    # 审计分片 worker
│           ├── netease.py         # 网易云搜索 / 歌单搬运
│           ├── netease_playlist.py # 批量解析 song_id / 外链下载
│           ├── mtg_jamendo.py     # MTG-Jamendo 标签均衡选集 + 公开音频下载
│           ├── mtg_jamendo_repair.py # 下载失败曲目的同标签补位
│           ├── train_labels.py    # 标签系统样本整理、特征缓存与顺序训练
│           ├── mtg_audit.py       # MTG 主表治理 + 60 秒分布审计
│           ├── mtg_stage2.py      # MTG 向量 AUC 与库模式门槛复现
│           ├── mtg_stage3.py      # MTG 小样本自动分段与 --whole 对账
│           ├── mtg_stage4.py      # MTG 史诗感构念外部验证
│           ├── mtg_baseline.py    # 旧 313/303 语料同引擎重审
│           ├── openmic_data.py    # OpenMIC 清单、稀疏标注与分组切分
│           ├── openmic_features.py # OpenMIC 10 秒窗口特征缓存
│           ├── instrument_robustness.py # 器乐校准/拒识/描述轴审计
│           ├── instrument_descriptor_seeds.py # 描述轴多随机种子验证
│           ├── instrument_external_audit.py # 外部域与长音频一致性
│           ├── instrument_gating_sweep.py # 置信度/窗口支持率扫描
│           ├── instrument_external_subset.py # FSD50K/Slakh 目标类清单生成
│           ├── instrument_external_benchmark.py # FSD50K/Slakh 外部 benchmark
│           ├── instrument_external_error_analysis.py # 外部 FP/FN 与标签分析
│           ├── instrument_external_download.py # 单文件分块多线程/无 Range 多文件回退
│           ├── tag_audit.py       # 场景标签触发率 / 覆盖率审计
│           └── make_demo_audio.py # 生成 data/ 下的示例 WAV
├── dev/                       # 开发与测试基础设施（不进主链路，见 dev/README.md）
│   ├── run_checks.py          # 一条命令跑完所有测试（单元 → 示例 → 三个浏览器冒烟 + GUI 冒烟）
│   ├── viewer_smoke.js        # lib/tools/viewer.html 的 Node 冒烟
│   ├── sections_editor_smoke.js # 分段编辑器的 Node 冒烟（116 项）
│   ├── player_smoke.js        # lib/tools/player.html 的 Node 冒烟（78 项）
│   └── gui_smoke.py           # gui.py 的无显示器 Qt 冒烟（144 项）
├── API.md                     # Python API 参考（导入方式、函数签名、返回结构、工具函数）
├── ROADMAP.md                 # 开放接口 / 自定义规则的路线评估（2.22.0 基线）
├── CHANGELOG.md               # 更新日志（版本号从 1.0.0 开始）
├── archive/lyrics/            # 已归档的歌词 / 融合路径（2.0.0 起不参与构建）
├── data/
│   ├── sample_audio/          # 2 个纯音乐示例
│   ├── sample_sections/       # 1 组音频 + 结构化分段文本
│   └── corpus/                # 校准语料表 + 审计产物（校准依据）
├── examples/                  # 37 个示例 + 一键运行器（见 examples/README.md）
│   ├── make_assets.py         # 现场合成示例素材（确定性）
│   ├── run_examples.py        # 跑全部示例并断言（同时是冒烟测试）
│   ├── drafts/                # 结构化分段草稿：基本 / bpm+key / 重叠空隙 / 半成品元数据
│   ├── corpus/                # 自带小语料（语料审计示例）
│   ├── py/                    # 作为库调用的例子
│   └── output/                # 运行产物（每次重建）
├── _trash/                    # 2026-12-13 清理移出的临时代码/产物，不参与构建（见其中 README）
├── backups/                   # 各版本代码快照（v1.1.0 起备份目录带版本号）
└── tests/                     # 562 项单元测试（标准库 unittest）
```

## 分析原理

### 1. 统一坐标：效价 / 唤醒度

| 维度 | 含义 | 范围 |
| --- | --- | --- |
| 效价 valence | 负面 ↔ 正面 | -1 ~ 1 |
| 唤醒度 arousal | 平静 ↔ 激昂 | 0 ~ 1 |

能量 `energy` 是并行的第三条读数（0~1），但**不属于情绪坐标**：它由响度、起音密度与低频
占比合成，只用于描述层（见「3. 描述层」）。

坐标映射到 7 个音频原型（喜悦 / 激昂 / 温柔 / 平静 / 伤感 / 愤怒 / 紧张）上，
用二维高斯核算出"情绪构成"，再给出"主导情绪 + 混入情绪"。

恐惧 / 孤独 / 怀旧 已移出原型表：它们属于**构念层**（需要社交状态 / 时间指向 / 威胁情境等情境证据），
见 `待办事项/标签三层化（物理-感受-构念）.md`。标签之外还有两层分辨率：

- **并列**：两个候选占比差 < 0.06 时，`dominant` 写成"喜悦 / 激昂"，`tied` 列出全部并列者；
- **细分标签**：从描述层挑 3 个最能区分的取值，拼成"偏暗 · 颗粒明显 · 快"；
- **音色速写**：同一份测量压成一句人话（最多 3 个分句），配六条音色坐标（含能量）。

**标签名必须是声学能证成的。** "恐惧"需要威胁情境，音频只给"紧张"；"孤独""怀旧"同理——
它们不再作为原型参与计算，只在构念层由多条低级证据组合，且不改变主导情绪。

### 2. 音频路径

#### ① 解码层

```
文件 → detect() 看魔数 → WAV / AIFF / AU / 裸 PCM → 原生解析
                         → 其他（MP3/FLAC/M4A/OGG…）→ ffmpeg 转成 WAV → 原生解析
```

原生解码都返回同一种结构：每声道一份整数样本 + `scale/offset`；浮点换算推迟到降采样之后。

#### ② 降采样与特征

按块求和做一次粗略低通，把 44.1 kHz 立体声降到约 5.5 kHz 单声道（样本量降到 1/16）；
所有后续计算都在这 1/16 的数据上做。

| 特征 | 怎么算 | 情绪含义 |
| --- | --- | --- |
| BPM / 节拍稳定度 | 能量包络的起音序列做归一化自相关，取峰值 | 速度决定唤醒度 |
| 起音密度 | 平滑包络的局部极大值 / 秒（带 0.2 s 不应期） | 打击感越密越激昂 |
| 响度 RMS / 动态 | 帧均方 → dBFS；整曲动态 = 1 秒 RMS 的 95%−10%，段内跨度 = 帧能量的 95%−10%（均忽略 < -60 dB 的静音帧） | 响度与起伏影响唤醒 |
| 频谱质心 / 高低频占比 | 加 Hann 窗 FFT 后按幅度加权 | 明亮偏正向，暗淡偏负向 |
| 过零率 | 相邻样本符号变化 → 折算成"次/秒" | 粗糙度 / 刺耳感偏负向 |
| 频谱通量 | 相邻帧的正向幅度差 / 总幅度 | 音色变化量 |
| 谱平坦度 | 几何均值 / 算术均值（20~2000 Hz） | 物理描述：频谱集中 / 较集中 / 偏平 / 平坦 / 很平（不再反推谐波性） |
| 谱峰功率占比（谐波性） | 每帧「高于该帧中位幅度 3 倍的局部极大」谱峰功率 / 20~2000 Hz 总功率，再按帧平均 | 谐波性坐标：越高能量越集中在谐波峰上 |
| 谱峰数 | 20~2000 Hz 里高于帧峰值 3% 的局部极大值个数 / 帧 | 物理描述：谱峰稀疏 / 中等 / 较密 / 密集 |
| 安静帧平坦度 | 最安静 20% 帧的谱平坦度 | 物理描述：安静处干净 / 偏平 / 平坦 |
| 音级分散度 | 归一化 chroma 的熵 / log(12) | 物理描述：0 = 单一音级，1 = 十二音级均匀 |
| 削波比例 | 达到满幅（±99.9%）的样本占比；峰值 dBFS | 物理描述：无削波 / 轻微削波 / 明显削波；余量 / 接近满幅 / 贴顶 |
| 直流偏移 | 样本均值（[-1,1] 尺度） | 物理描述：正常 / 有偏移 / 偏移明显 |
| 静音比例 | 低于 -60 dBFS 的包络帧占比 | 物理描述：几乎无静音 / 有静音段 / 静音段较多 |
| 起音 / 衰减 | 64 fps 包络的上升时间与回落时间 | 硬起 vs 持续音 |
| chroma + 调式 | 频谱按音高类累加，与 Krumhansl 大调/小调轮廓做相关 | 大调偏正向，小调偏负向 |
| 动态走向 | 平滑分贝包络上滑窗拟合斜率，合并持续上升的窗口（8 秒窗 / 2 秒步进 / ≥6 dB） | 响度持续上升 / 持续下降 / 平稳，不参与 V/A |
| 能量 | 响度 0.40 + 起音密度 0.30 + 低频占比 0.30（各自按锚点归一） | "多响多密多重"，只进描述层 |

FFT 是自己写的基 2 Cooley-Tukey；频谱全曲稀疏取 4~16 个分析窗、每窗 3 帧——统计量，稀疏采样不影响结论。

#### ③ 映射

```
唤醒度 = 0.34·速度 + 0.24·起音密度 + 0.22·响度 + 0.12·音色明亮 + 0.08·音色变化
效价   = 0.62·调式(大调+1/小调-1) + 0.16·音色明亮 − 0.10·粗糙度（过零率） + 0.10·速度
能量   = 0.40·响度 + 0.30·起音密度 + 0.30·低频占比      （描述层，不进 V/A）
```

特征先按固定锚点（BPM 55~165、质心 250~2000 Hz、响度 -32~-8 dBFS、过零 150~1500 次/秒、
起音 0.3~6 次/秒、低频占比 0~50%）压到 `[0,1]`，再线性加权；权重写在 `audio_mood.py`
与 `descriptors.py` 顶部。

### 3. 描述层：为什么它不单独参与情绪计算

参考实现 `mood_analyzer_1.1` 把乐器、流派、人声这些标签直接写进效价/唤醒度坐标表再求平均，
结果是每首歌都被拉向标签表的质心。所以本项目把两层彻底分开：

| 层 | 输入 | 输出 | 是否影响 V/A |
| --- | --- | --- | --- |
| 情感层 | 音频的调式与节奏、频谱统计 | 效价 / 唤醒度 / 情绪原型构成、并列判定 | 是 |
| 描述层 | 已算好的音色、节奏、和声、动态 | 亮度、颗粒、低频、律动、速度档、调性、紧张度、谐波性、起音、能量，以及频谱 / 信号两组物理描述（频谱平坦度、谱峰密度、音级分散、安静帧平坦度、削波、峰值、直流偏移、静音比例、声道） | **否** |

音色描述分三层呈现，默认只给最上面一层：

1. **音色速写**：`音色偏暗，音高清晰，低频厚重。`——模板生成，最多 3 个分句，不出现数值与乐器名；
2. **质地标签**：`谐波丰富 · 动态窄 · 极慢`，配 viewer 里的六条小条形图；
3. **完整结构**：所有维度与原始数值，留在 JSON 的 `descriptors` / `texture` 里。

**亮度分档临时校准（2.54.0）**：按 313 首语料频谱质心的 p5 / p25 / p75 / p95 重标为
`暗淡 <475 Hz · 偏暗 <565 Hz · 均衡 <705 Hz · 偏亮 <785 Hz · 明亮 ≥785 Hz`。
`音色偏暗` 的触发范围随之从原来的约 72.5% 降到约 25%（均衡约 50%）。
本次只调整描述层亮度轴与标签；`valence` / `arousal` 仍使用旧的 `CENTROID_RANGE`（250~2000 Hz），
留到深化训练时与情绪权重一起校准。

**「噪声」标签已退役（2.34.0），改由一组物理描述接手**：原先一个平坦度档位（「噪声性为主」）
把几种不同的来源混成一个词；现在只报可测的事。**2.41.0 起「谐波性」不再由谱平坦度反推**（见下），
改为**谱峰功率占比**；谱平坦度移到 `频谱` 组叫 `频谱平坦度`；另有 `信号` 组（削波、峰值、直流偏移、静音比例、声道）：

| 物理描述 | 档位（阈值） |
| --- | --- |
| 音色 · 谐波性（谱峰功率占比，2.41.0 语料校准） | 谐波稀疏 <0.34 · 谐波偏少 <0.40 · 谐波适中 <0.45 · 谐波清晰 <0.50 · 谐波丰富 ≥0.50 |
| 频谱 · 频谱平坦度（谱平坦度，阈值保持 2.35.0） | 频谱集中 <0.08 · 频谱较集中 <0.20 · 频谱偏平 <0.35 · 频谱平坦 <0.50 · 频谱很平 ≥0.50 |
| 谱峰密度（每帧谱峰数） | 谱峰稀疏 <30 · 谱峰中等 <60 · 谱峰较密 <120 · 谱峰密集 ≥120 |
| 音级分散度（chroma 熵） | 音级集中 <0.92 · 音级较集中 <0.97 · 音级较分散 <0.99 · 音级分散 ≥0.99 |
| 安静帧平坦度 | 安静处干净 <0.30 · 安静处偏平 <0.50 · 安静处平坦 ≥0.50 |
| 削波 / 峰值 | 无削波 <0.005% · 轻微削波 <0.05% · 明显削波 ≥0.05%（满幅样本占比）；余量充足 <−6 dBFS · 接近满幅 <−0.5 dBFS · 贴顶 ≥−0.5 dBFS |
| 直流偏移 / 静音比例 / 声道 | 正常 <0.5% · 有偏移 <2% · 偏移明显 ≥2%（均值占满幅）；几乎无静音 <5% · 有静音段 <30% · 静音段较多 ≥30%（包络帧占比）；单声道 · 立体声 |

`频谱` / `信号` 两组只进报告与 viewer 详情，不抢「质地标签」的 3 个名额；音色速写/质地标签里的
`谐波性` 读作「谐波结构」——低值写「谐波结构弱」，高值写「音高清晰」。**这些都是测量值的分档，
不推断成因**（例如安静帧平坦度在整段都很满的曲子里不具「底噪」含义）；情绪公式一个数都没动
（效价里的 `−0.10` 项仍按过零率算，只是叫「粗糙度」）；指纹七维里只有「谐波性」在 2.41.0 换了测量方式。

**物理层语料校准（2.35.0）**：在 293 首真实曲目（每首前 60 秒，`data/corpus/audit_physical.json`；
`python lib/tools/dev/corpus_audit.py --dir "E:\音乐下载\校准样本"` 可重跑）上看分布。
`corpus_audit.py` 现在会打印「物理描述分布」和测量分位；原先按合成素材定的档位偏斜，按分位调整了四张表：

| 描述 | 语料分位（p10/p50/p90） | 原档位占比 | 校准后档位占比（新阈值） |
| --- | --- | --- | --- |
| 谱峰密度 | 31 / 63 / 122 | 稀疏 0% · 中等 2% · 较密 43% · 密集 54% | 稀疏 9% · 中等 38% · 较密 42% · 密集 12%（30 / 60 / 120） |
| 音级分散度 | 0.924 / 0.973 / 0.992 | 集中 0% · 较集中 0% · 较分散 1% · 分散 99% | 集中 9% · 较集中 36% · 较分散 41% · 分散 15%（0.92 / 0.97 / 0.99） |
| 安静帧平坦度 | 0.239 / 0.401 / 0.597 | 干净 1% · 偏平 10% · 平坦 89% | 干净 24% · 偏平 49% · 平坦 28%（0.30 / 0.50） |
| 削波比例 | p95 0.0054%，非零 13.6% | 无削波 99% · 轻微 1% · 明显 0% | 无削波 94% · 轻微 6% · 明显 1%（0.005% / 0.05%） |
| 频谱平坦度（原谐波性，2.41.0 改名） | 0.237 / 0.391 / 0.557 | 清晰 0% · 为主 5% · 偏平 34% · 平坦 39% · 很平 21% | **保持**：平坦度档位仍保留，2.41.0 起归入「频谱」组并改名为频谱平坦度（阈值 0.08/0.20/0.35/0.50） |
| 峰值 / 直流偏移 / 静音比例 | −8.2/−1.1/0 dBFS；0.00003/0.0010/0.0026；0/0.5%/2.8% | 余量 18% · 接近 45% · 贴顶 37%；正常 98% · 偏移 1% · 明显 0%；几乎无静音 95% · 有 4% · 较多 0% | **保持**（分布已合理；削波、直流、静音本身是稀疏事件，不为好看硬切分位） |

分 stratum 的中位数也对得上：`S4_极慢静`、`S13_器乐独奏` 的平坦度最低（0.20 / 0.27），
`S1_高能快`、`S2_明亮喜悦`、`S10_压缩响亮` 最高（0.54 / 0.53 / 0.52）——平坦度现在读作
“混音有多满、多平”，不再被说成“噪声”。

**谐波性重做与校准（2.41.0）**：旧「谐波性」= 1 − 平坦度，把密集混音误判为低谐波性（`test.mp3` 旧值 0.27，
频谱图却满是谐波线）。改为每帧统计**谱峰功率占比**（高于中位幅度 3 倍的局部极大功率 / 20~2000 Hz 总功率），
再对帧平均；在 293 首语料（`data/corpus/audit_harmonicity.json`）上分布 p1/p25/p50/p75/p95 =
0.310 / 0.398 / 0.446 / 0.484 / 0.557，据此定档位（<0.34 / <0.40 / <0.45 / <0.50 / ≥0.50，占比 4 / 22 / 26 / 30 / 17%）
和坐标锚点 `AXIS_POINTS["谐波性"] = (0.31, 0.40, 0.445, 0.485, 0.54)`。效果：`test.mp3` 片段 0.49~0.52 → 坐标
0.79~0.89（不再是 0.27）；白噪声 0.06 → 0；`noise.wav` 的描述从「频谱很平」变为「谐波稀疏」+ 频谱组的「频谱很平」。
指纹七维里只有谐波性这一维变了：293 首上 0.89 切成约 32 簇、最大 36（0.88 → 22 簇/36，0.90 → 38 簇/25），
库模式音色默认门槛因此 0.90 → **0.89**（情绪 0.93 不变）；同/跨 stratum 音色相似度 p50 0.827 / p90 0.893、
≥0.90 命中 16.2% / 8.1%。

**能量与唤醒度的分工**（2.2.0）：

| | 问的是什么 | 输入 | 表现 |
| --- | --- | --- | --- |
| 唤醒度 `arousal` | 情绪有多激活 | 速度、起音密度、响度、明亮度、音色变化 | 进 V/A 平面，决定落在哪个情绪原型 |
| 能量 `energy` | 这一段有多响、多密、多重 | 响度 0.40 + 起音密度 0.30 + 低频占比 0.30 | 只进描述层（`energy` / 描述项 / 六条坐标之一） |

两者可以背离：安静的慢板抒情歌唤醒度不高，但如果低频厚、录音饱满，能量可以到中段；
一首快而单薄的曲子则可能反过来。**能量不参与效价/唤醒度计算**，
`tests/test_descriptors.py` 里断言了算能量前后 `scores(features)` 完全一致。

细分标签只从描述层已有取值里挑，不引入新语义；`tests/test_descriptors.py` 与
`tests/test_granular.py` 里断言了"中间档不产生限定语"和"算完描述前后情绪得分不变"。

我们不说"钢琴 / 女声 / 合成器"：那是需要训练模型的语义分类，纯算法只能证成"多亮、多噪、多硬、多厚"。

### 4. 标签体系

歌单标签不是"再猜一遍情绪"，而是从已经算出来的东西里派生可筛选项。三层来源：

| 层 | 来源 | 权重 / 名额 |
| --- | --- | --- |
| 情绪标签 | 10 个原型各带 3 个词 | 主导情绪 1.0，占 3 个名额 |
| 场景标签 | 效价/唤醒/强度的**连续隶属度**（派对、健身、通勤、散步、专注、助眠），仅整曲给 | ≤ 0.55，占 2 个名额 |
| 语种标签 | 不再提供；整曲 `tag_groups` 含 `emotion` / `scene`，段落只含 `emotion` | — |

标签按作用域分层（`tag_scope`）：

| 作用域 | 出处 | 内容 | 证据范围 |
| --- | --- | --- | --- |
| `section`（局部） | 分段报告 | 情绪等"这一段听起来怎样" | 段内就能证成 |
| `track`（全局） | 单曲报告、`finalReport` | 情绪汇总 + 场景 | 需要跨段证据 |

"通勤""健身"是对**一次聆听行为**的断言，所以段落报告只给局部标签；整曲场景要求
"**≥40% 时长**呈现该场景特征"才给（`SCENE_TRACK_SHARE`），而不是平均坐标沾一点边。
整曲情绪标签按各段标签的**时长加权**汇总。

想知道某个场景表在素材上是否真的工作：

```bash
python lib/tools/dev/tag_audit.py result3.json
# 场景隶属度（最高/均值/达标段/段落标签）、段落标签覆盖、整曲标签、标签频次与常见组合
```

### 5. 置信度

音频：`0.22 + 0.32×调式明确度 + 0.18×节拍稳定度 + 0.22×时长因子`（上限 0.82）。

报告里还有两层更细的把握：

- **标签把握**：`(第一情绪占比 − 第二情绪占比) / 0.40`。占比差 < 0.06 时 `dominant` 写成
  `伤感 / 孤独`、`tied` 列出并列者、`description` 标注"（难以区分）"；分段汇总时这套判断
  作用在 `label_distribution`（各段标签的时长占比）上。
- **维度把握**：效价靠调式明确度、唤醒度靠节拍稳定度，分开给。

### 6. 性能

| 素材 | 大小 | 耗时 |
| --- | --- | --- |
| 10 秒 / 8 kHz WAV | 156 KB | 0.2 s |
| 10 秒 MP3（含 ffmpeg 转码） | 10 KB | 0.7 s |
| 60 秒 / 44.1 kHz 立体声 WAV | 10 MB | 1.9 s |

默认分析前 60 秒（`--seconds N` 改窗口，`--full` 分析整首）——这是默认值不是上限。
`--segments N` 每段多约 0.1 秒；`--start/--end` 与整首开销差不多（先解码后裁剪）。

### `--segments` 与 `--struct` 的同一套语义

2.1.0 起两者共用 `lib/mood/aggregate.py`：每段都出完整报告，整曲结论都由"各段标签的时长占比"
决定（坐标取加权平均、场景要求 ≥40% 时长、质地按时间加权）。

- `--struct`：段落由你给的文件定义，输出分段文档；
- `--segments N`：段落由等分定义，输出仍是**单曲报告**，但报告里带
  `label_distribution` / `tag_scope` / `dominant_source="sections"`，`segments` 数组
  与分段文档的 `sections` 字段同构（`share`、`weight_seconds`、`label_state`、
  `energy`、`features` 等）。
- 同一个音频用等分段落跑 `--segments`，和用相同区间写 `--struct`，会得到相同的主导情绪与标签。

## 作为库使用

> 完整 API 参考（参数语义、返回结构、tools 函数、错误类型）见 [API.md](API.md)。

核心包在 **`lib/mood/`**。跑下面的例子前，先把 `lib` 放进 `sys.path`（或设 `PYTHONPATH=lib`）：

```python
import sys
sys.path.insert(0, "<项目根>/lib")   # 这一行也可以换成 PYTHONPATH=lib

from mood import analyze_audio, analyze_sections, parse_sections

report = analyze_audio("track.mp3", max_seconds=30)
print(report.dominant)        # 伤感
print(report.audio["tempo_bpm"], report.audio["key"], report.audio["container"])

report = analyze_audio("track.mp3", bpm=68)      # 手动指定 BPM
print(report.audio["tempo_source"], report.audio["tempo_detected"])

report = analyze_audio("track.mp3", key="Gm")    # 手动指定调性
print(report.audio["key_source"], report.audio["key_detected"])

document = analyze_sections("track.wav", parse_sections("主歌=0:00-0:30"))
print(document["finalReport"]["dominant"], document["section_count"])
```

音色指纹与相似度（不依赖命令行）：

```python
from mood import analyze_audio
from mood import fingerprint as fp

mine = analyze_audio("mine.mp3")
pool = [(path, analyze_audio(path)) for path in other_paths]

print(mine.fingerprint)                       # {'明亮度': 0.4, …, '走向': 0.14}
ranked = fp.rank(mine.fingerprint, [(p, r.fingerprint) for p, r in pool])
print(ranked[:5])                             # [(路径, 相似度), …]
print(fp.similarity(mine.fingerprint, pool[0][1].fingerprint))   # 0~1
print(fp.differences(mine.fingerprint, pool[0][1].fingerprint, limit=2))  # 差在哪两维
```

`fp.of(...)` 也接受报告字典（`json.load` 出来的那份），没有 `fingerprint` 字段的旧报告
会自动退回 `texture.axes`。

只想要解码或只想要特征：

```python
from mood import read_audio
from mood.audio_features import extract

src = read_audio("track.aiff")          # 纯 Python 解析
print(src.container, src.codec, src.rate, len(src.channels))

features = extract("track.wav", max_seconds=20)
print(features.tempo_bpm, features.key_label, features.centroid_hz)
```

`MoodReport` 字段：`valence`、`arousal`、`energy`、`intensity`、`confidence`、`dominant`、
`description`、`mixture`、`tags`、`tag_weights`、`tag_groups`、`tag_scope`、`polarities`、
`summary`、`source_kind`、`audio`、`descriptors`、
`label_state` / `label_margin` / `label_confidence`、`dimension_confidence`、`segments`、
`tied`、`texture`、`label_distribution`、`dominant_source`、`fingerprint`。

## 版本与更新日志

当前版本 **3.5.2**，唯一来源是 `lib/mood/version.py`：`python lib/main.py --version` 会打印它，
单曲报告与分段文档的 JSON 顶层都带 `version` 字段。变更明细见 [CHANGELOG.md](CHANGELOG.md)。

2.0.0 是破坏性版本：歌词与融合路径已移除并归档到 `archive/lyrics/`，
需要歌词能力请使用 `backups/mood-snapshot-v1.1.0-20261211-2018/`（完整可运行的 1.1.0）。

## 测试

一条命令跑完六层（单元测试 → 37 条功能示例 → viewer 冒烟 → 编辑器冒烟 → 播放器冒烟 → GUI 冒烟）：

```bash
python dev/run_checks.py                  # 逐层打印结果与耗时，失败即以退出码 1 结束
python dev/run_checks.py --jobs 4         # unittest/examples 模块级并行（默认最多 4）
python dev/run_checks.py --jobs 1         # 串行回退
python dev/run_checks.py --only viewer,editor,player,gui
node dev/player_smoke.js result3.json     # 单独跑播放器冒烟（78 项）
python dev/gui_smoke.py                   # 单独跑 GUI 冒烟（144 项，offscreen；无 PyQt5 自动跳过）
```

当前 4 核机器完整六层回归实测约 **238 秒**（旧串行约 569 秒）：unittest 并行后约 130s，examples 并行后约 84s。并行不减少测试数量，仍覆盖全部 562 项单元测试与 37 条示例。

只跑单元测试：

```bash
python -m unittest discover -s tests -t . -v   # 串行
python dev/run_unittest_parallel.py --jobs 4   # 模块级并行
```

562 项：

- **音频**：各种位深/声道/编码的解析（PCM、float、µ-law、A-law、AIFF/AIFC、AU、裸 PCM）、
  FFT 与朴素 DFT 对照、音高类与调式判定、节拍检测（含半速修正）、响度/亮度排序、静音与过短片段
- **描述层**：亮/暗分档、速度档、调性与特征一致、手动 BPM 标注、手动调性标注、静音时不给出调性结论；
  **算完描述前后情绪得分必须完全一致**
- **手动覆盖**：`--key` 的十种写法与非法输入、手动调性覆盖自动判定并改变效价、
  明确度抬到 0.75 的下限（检测值另存）、报告与线索行标注"手动指定"
- **能量**：响/密/重的曲子能量更高、三路权重与分档边界、能量是第六条坐标、
  中间档不产生限定语、速写能说"能量高/能量低"、**算能量前后情绪得分完全一致**
- **音色描述**：纯音与白噪声的谐波性顺序、打击音有起音而长音没有、六条坐标在 0~1、
  速写 ≤3 个分句且不出现乐器名
- **动态走向**：长段响度上升被识别、淡出判为"响度持续下降"、稳态判为平稳；趋势字段（`trend_slope` /
  `rise_*`）进入序列化；**报告文本与 JSON 键名都不出现"渐强 / build"这类会被读成段落角色的词**
- **分段语义统一**：`--segments` 与相同区间的 `--struct` 得到相同主导情绪/标签/分布；
  等分报告带 `dominant_source="sections"`
- **分段多维数据**：段条目带 `energy` 与 `features`（明亮度/颗粒/起音/低频/走向），
  整曲能量是各段按时长加权、落在段值之间
- **音色指纹与相似度**：七维固定顺序且都在 0~1、静音没有指纹、自己跟自己 = 1.0、
  缺维度的旧报告只比较公共维度、排序稳定、分段汇总的整曲指纹落在各段之间、
  `--similar` 的文本表与 JSON 文档、**算指纹前后情绪得分完全一致**
- **情绪向量**：效价重标到 0~1、只有两维、自己跟自己 = 1.0、对称且有界、
  与音色空间互相独立（同一对文件两边的相似度不同）、`--by mood` 的文本与 JSON 文档
- **库模式**：批量扫描、响/轻两拨素材被分到不同簇、阈值控制粗细、索引逐字节可复现、
  CSV 列与行数、M3U 每个簇一个、坏文件被跳过、重复路径去重、空目录报错、
  `--by mood` 换成情绪空间后索引/CSV/摘要都跟着变
- **全曲参照与对账**：`--whole` 加上 `wholeReport` 与 `reconcile`、`finalReport` 一个字段都不变、
  差值就是两侧相减、标签各自保留且多出来的单列、`--whole` 不能脱离 `--struct`
- **语料审计**：两种行序的匹配、别名表命中、未匹配/缺失/歧义都列出、直方图与配对统计、
  非法参数报错
- **自动分段草稿**：安静→响亮→安静的三段素材上边界落在 10s / 20s（±2s）、
  输出能被 `parse_sections` 读回并直接跑通 `--struct`、`--min-seconds` 能粗化、
  静音给一整段并提示、过短/目录/非法参数报错、两次运行逐字节一致
- **加工半成品草稿**：标签 / 区间原文 / 已有 `bpm` / `key` 原样保留、只补缺失字段、
  默认写回草稿、`--draft -` 经 stdin、静音 / 超出时长的段保持未补全并在 `skipped` 交代、
  非法草稿与不存在的草稿文件退出码 2、补全后的文本能直接喂 `--struct`
- **高精度版 auto_sections**：边界精修 / 重复一致性 / 稳定元数据三项默认开启且可用 `--no-*` 关闭、
  输出仍能被 `--struct` 读回、`--draft` 补全结果与标准版一致（只换输出头与 JSON 的 `tool`）
- **分段置信门槛**：0 门槛不动、弱左界并左 / 弱右界并右、全砍并一段、合并后仍连续、
  `kept` 标记回写、合并后的草稿照样能喂 `--struct`、非法门槛退出码 2
- **并列与细分标签**：两强并列写成"A / B"、`tied` 列出全部并列者、三强并列；
  中间档不产生限定语、极端值拼成 signature；分段汇总的 `label_distribution` 由各段时长决定
- **场景与作用域**：场景表 6 个、独立名额、阈值边界、分段报告无场景标签、
  整曲场景 ≥40% 时长、整曲情绪标签按时长加权、`tag_groups` 分层、审计工具
- **结构化分段**：时间戳三种写法、区间分隔符、BOM、行号报错、段起点越界、段尾裁剪、
  重叠/空隙/乱序的检测与加权、`--strict-sections`、跨段对比与 highlights、
  段内 `bpm=` / `key=` 的解析与优先级（含省略逗号、带空格的取值）
- **分段生成器**：拍号/小节解析（含 `8x2`）、每小节秒数、`--uniform` 铺满、补尾声/并段/截断、
  重名编号、生成文本能被 `parse_sections` 往返读回、`--embed-key` 把 `key=Gm` 写进每行
- **格式兼容**：魔数识别、未知容器报错、裸 PCM 缺参数提示、`--no-transcode`、
  用桩解码器验证转码桥的参数传递与临时文件清理
- **输出与版本**：三种输出格式、`viewer.html` 自包含、JSON 顶层 `version`、CLI `--version`

音频测试的字面量都用 `lib/tools/dev/synth.py` 现场合成，不依赖任何外部素材，断言稳定可复现。

查看器与跟播播放器的冒烟测试（需要 Node.js，仅开发时用）：

```bash
node dev/viewer_smoke.js                      # 内置的三种输入样例
node dev/viewer_smoke.js result3.json         # 拿真实产物验证
```

分段草稿编辑器也有冒烟测试，不需要浏览器（把页面的纯逻辑取出来在 Node 里跑）：

```bash
node dev/sections_editor_smoke.js             # 116 项：解析 / 导出往返 / 重叠 / 合并 / 视野 / 吸附 + 静态检查
node dev/player_smoke.js result3.json         # 78 项：跟播播放器的区间解析 / 文档解析 / 当前段 / 空隙 + 静态检查
python dev/gui_smoke.py                       # 144 项：拼命令行参数 / 流水线 5 步 + 工具箱 6 页 / 端到端分段·单曲·提纯·草稿补全 / 预览服务
python examples/run_examples.py                 # 37 个功能示例（一体化冒烟，约 40 秒）
```

## 已知局限

**音频**
- **压缩格式依赖 ffmpeg**：没有 ffmpeg 时只能读 WAV/AIFF/AU/裸 PCM
- **只看前 60 秒**：默认不分析整首，情绪起伏大的歌可能被开头带偏
- **速度检测会翻倍/减半**：切分音、慢速抒情、自由节奏是自相关的常见失败场景，请用 `--bpm` 指定
- **调式是概率性的**：无调性、多调性、打击乐为主的曲子，调式明确度会很低；已知调性时用 `--key`（或在分段文本里写 `key=Gm`）指定
- **纯音频给不出"恐惧/孤独/怀旧"**：这些需要文本证据；音频只能证成"紧张"
- **和弦/配器理解有限**：只知道"大调小调、快慢、明暗、响轻"
- **物理描述不推断成因**：`频谱平坦 / 谱峰密集 / 削波 / 直流偏移` 等只是测量值的分档，
  只能说明可观测的信号特征；不再用「噪声」把不同来源混成一个标签
- **转码有损**：mp3 的低通与量化会略微改变高频占比（效价波动约 0.02）

**描述层**
- **只到声学属性，不到语义**：能说"暗淡 / 律动稳定 / A 小调 / 动态宽"，说不出"钢琴 / 女声 / 民谣"
- **走向只描述响度包络**：说"响度持续上升 12 秒 / +8 dB"，不说"这是 build-up 或副歌"；
  段落角色需要和声、配器与段落边界，纯音频证不成
- **动态有两套刻度，别混用**：整曲「动态窄/中等/宽」用 1 秒 RMS 的 95−10（跨段电平差），
  段落「段内窄/中等/宽」用帧级 95−10（段内电平跨度）。同一首歌整曲可能「动态中等」，
  但某一段仍是「段内窄」——这是尺度不同，不是矛盾。静音/淡入淡出帧（< -60 dBFS）不参与分位。
- **慢速爬升会被判成"起伏"**：滑窗要凑够 8 秒 / 6 dB（约 0.75 dB/s），更平缓的爬升不触发
  "响度持续上升"；这个门槛是按 303 首校准语料定的（旧 3 dB/4 秒会命中 78%~91% 的歌，等于没说）
- **分档是离散的**：亮度只有 5 档、速度档只有 7 档、能量只有 5 档，跨档会跳变
- **能量被母带压缩拉向中段**：同一张专辑里响度差被抹平后，能量也难分开；
  0.2/0.4/0.6/0.8 的阈值是在少量素材上校准的，换素材可能需要重调
- **速写和质地标签都是"拣出来的"**：平淡段落可能只有一句、甚至"音色没有突出特征"
- **分辨率边界**：频谱每 4 秒取一个分析窗、固定 20~2000 Hz、单声道，
  追不了滤波器扫频的轨迹，"空气感"与立体声宽度测不到

**标签层**
- **词表 36 个**：情绪 30 + 场景 6。场景标签是启发式，只收可测的功能场景
- **场景只出现在整曲**（`tag_scope="track"`），且要求 ≥40% 时长；时段/天气/节日需要外部元数据
- **没有流派/器乐/人声标签**：这些是语义标签，需要识别模型

**指纹与相似度**
- **比的是音色，不是情绪**：七维全是描述层量，相似度高不等于主导情绪相同；
  要"情绪相近"请用 `--similar --by mood`（另一套两维向量）
- **七维等权是拍出来的**：`走向` 的方差明显比六条坐标大（平铺歌约 0~0.15，爬升歌可以接近 1），
  等权会让"一首爬升、一首平"的歌显得更不像；权重需要语料才能定
- **情绪向量的两维等权同样是拍出来的**：效价与唤醒在听感上并不等价，等权只是默认值
- **指纹跟着分析窗口走**：默认只看前 60 秒，同一首歌 `--full` 与默认窗口的指纹可能不同
- **没有去人声、没有响度归一化**：母带响度、混音风格会直接进"能量"和"低频"两维
- **只有排序，没有阈值**："多像才算像"由使用方决定；这里不给绝对判定

**库模式**
- **并簇门槛 0.89/0.93 是这一批语料的结果**：293 首上音色 0.89 切成约 32 簇、最大 36；情绪 0.93 沿用 2.10 校准（约 23 簇、最大 36）；换曲库规模、风格分布或音色向量定义就要重定，别当普适常量
- **聚类对顺序敏感**：LEADER 算法按路径顺序处理，换文件名前缀可能改变分组；
  需要固定顺序时先按自己的规则重命名
- **簇数不拟合**：给什么阈值就切几刀，不做轮廓系数一类的质量评估
- **扫描很慢**：纯 Python，耗时 ≈ 单曲 × 曲目数；没有增量索引，改一个字也要整库重扫
- **M3U 用绝对路径**：移动音频文件后歌单会失效；这是为了避免"相对路径跟播放器解释不一致"

**自动分段草稿**
- **只找"变化点"**：它不知道副歌、桥段、drop，只知道响度/音色/过零在哪儿跳；
  渐变的转场会被漏掉，密集重复的段落会被多切
- **段数对参数敏感**：`--min-seconds` 与 `--threshold` 一改，段数能差一倍；
  31 分钟的 test.mp3 在默认参数下切成 76 段（人工标注是 88 段），置信度中位数约 0.2
- **置信度不是概率**：它只是"高出门槛几个 σ"，全曲只有一个突变时其余都会很低
- **整首分析，没有窗口参数**：一首 31 分钟的曲子约 50 秒（纯 Python，逐帧 FFT）；
  `--hop` 调小会更慢
- **短曲无意义**：默认最短段 8 秒、帧长 1.5 秒，短于约 6 秒的素材直接拒绝

**两者共同**
- **置信度是启发式**：分数只用于横向比较，不是概率
- **"两强并列"的阈值是拍出来的**（占比差 < 0.06）
- **没有个体差异建模**：这里给的是"普遍倾向"

这些局限正是纯规则实现的取舍：用可解释性和零依赖，换掉模型的上限。

# 开放接口与自定义规则 · 路线评估

> 基线：**2.22.0**（411 项单元测试 / 28 条示例 / 两份 JS 冒烟）
> 结论时间：2026-12-13。本文只做评估与路线，不含实现。

## 0. 一句话结论

**数学侧已经接近就绪，缺的是「规则的数据模型 + 注入点 + 回归/校准流水线」，不是算法。**
按项目现在的节奏，最小闭环 3–4 个工作日，完整工具链再 1.5–2 周。

| 档位 | 内容 | 估算 |
| --- | --- | --- |
| A. 最小闭环 | 规则文件 + 贯穿注入 + `--rules` / `--dump-rules` + 默认规则输出逐字节不变 | **3–4 个工作日** |
| B. 可用工具链 | 再加 `rules init / validate / diff`、规则级诊断（`--explain`）、每规则一份 golden + 校准报告 | **再 1.5–2 周** |
| C. 自定义原型与词表 | 允许定义新原型、标签词表、场景表（依赖"标签三层化"先落地） | **再 1 周 + 一次产品决策** |

架构完成度大约 **60–70%**：剩下的不是重写，是"把常量搬进数据 + 建一条回归流水线"。

## 1. 目标与边界

"开放接口"分三层，建议只开放前两层：

| 层 | 内容 | 是否开放 | 理由 |
| --- | --- | --- | --- |
| **参数级** | 阈值、权重、分档边界、名额、吸附区间 | ✅ 开放 | 纯数据，改完结果可复现、可对比 |
| **结构级** | 原型表（名字/坐标）、标签词表、场景表 | ⚠️ 有条件开放 | 会改动 `dominant`、`tags` 等下游契约，需要契约版本与证据链 |
| **算法级** | 相似度公式、聚合语义、高斯核、FFT 特征 | ❌ 不开放 | 一开放就无法保证"同输入同输出"，也没法做回归 |

判断标准只有一条：**开放之后，同一份音频 + 同一份规则，必须永远得到同一份输出。**
所以规则是**数据**（JSON），不是可执行的钩子。

## 2. 现状盘点

### 2.1 规则散落在哪

`lib/mood/` 里共 **110 个模块级常量**，其中约 **55 个**属于"规则"（其余是格式/表驱动常量，如 `PCM`、`ULAW_TABLE`、`RAW_FORMATS`）：

| 文件 | 常量数 | 属于规则的部分 |
| --- | --- | --- |
| `emotion.py` | 16 | `PROTOTYPES`(7 个原型)、`AROUSAL_WEIGHT`(0.85)、`SIGMA`(0.30)、`HINT_BOOST`(1.5)、`MIXED_MARGIN`(0.06)、`EMOTION_TAGS`、`SCENE_TAGS`(6)、`SCENE_WEIGHT`(0.55)、`SCENE_TAG_SLOTS`(2)、`SCENE_FLOOR`(0.30) |
| `audio_mood.py` | 16 | 7 组归一化区间（速度/起音/响度/质心/过零/通量/低频）、唤醒权重 5 条、效价权重 4 条、`CONFIDENCE_CAP`、`MANUAL_*_STRENGTH`、`AUDIO_SIGMA`(0.22) |
| `descriptors.py` | 22 | 12 组分档表（亮度/颗粒/低频/律动/速度/调性/动态×2/响度/紧张度/谐波/起音/能量）、`ENERGY_WEIGHTS`、`TIMBRE_AXES`(6)、`SECTION_FEATURE_AXES`(4)、`TEXTURE_EXCLUDE` |
| `aggregate.py` | 1 | `SCENE_TRACK_SHARE`(0.40) |
| `sections.py` | 3 | `MIN_SECTION_SECONDS`(0.5)、`OVERLAP_EPSILON`、`RECONCILE_TOLERANCE`(0.15) |
| `audio_features.py` | 24 | 分析窗口与走向阈值（`TREND_*`、`RISE_*`）、`SILENCE_DB`、`MANUAL_KEY_STRENGTH` |

引用密度：多数常量在 2–7 处被引用，`DIMENSIONS` 47 处（多为局部变量与工具）。要贯穿的调用点大约 **8 个模块、40 处**。

### 2.2 已经就绪的部分（距离不远的依据）

- 核心是**纯函数 + 两个 dataclass**（`AudioFeatures`、`MoodReport`），没有全局可变状态；
- 关键入口**已经是"参数可传"的形状**：
  - `emotion.compose(..., sigma=None, top=4, floor=0.03, exclude=())` —— sigma 已经能从外面传（`audio_mood` 就传了 `AUDIO_SIGMA`）；
  - `aggregate.summarize(entries, weights)` —— 权重是参数；
  - `vectors.similarity(dimensions, a, b)` —— 维度是参数，`fingerprint.DIMENSIONS` / `emotion_vector.DIMENSIONS` 只是默认值；
  - `library.py` / `corpus_audit.py` 已经在传 `--by` 这类"选空间"的参数。
- **现成的安全网**：411 项单元测试、28 条 examples（含一条预期失败）、两份 JS 冒烟（93 项）——改造时每一处都能立刻验。

### 2.3 卡点

- 默认值读模块全局：`descriptors._pick(value, BRIGHTNESS_BANDS)`、`aggregate` 里直接引用 `SCENE_TRACK_SHARE`、`scene_scores` 直接用 `SCENE_FLOOR`；
- 工具层直接 `from mood.descriptors import ...` 然后自己拼规则，`--rules` 要能一路传到工具；
- 没有"规则来源"的概念：报告里没有 `ruleset` 字段，**同一份 JSON 无法自证是哪套规则跑出来的**；
- 分档是"元组表 + `_pick`"，原型是"类实例表"，权重是"浮点"，三种形态要统一成一种可序列化的描述；
- 契约没有版本：`dominant`/`tags`/`fingerprint` 一旦随规则变化，下游（viewer、编辑器、examples 断言）需要知道"这是哪一版口径"。

## 3. 工作项（按依赖顺序）

| # | 工作项 | 主要改动 | 验收 | 风险 |
| --- | --- | --- | --- | --- |
| A | **规则数据模型** | 新增 `lib/mood/ruleset.py`：`Ruleset` dataclass + JSON 读写 + 默认值来自现有常量 | 默认 ruleset 与现有常量逐字段相等 | 结构选错会返工；先按附录 B 的草案起步 |
| B | **注入贯穿** | `compose / scores / audio_descriptors / aggregate / tag_summary / scene_scores / fingerprint / emotion_vector` 全部接受 `rules` | 默认规则下所有输出与 2.22.0 **逐字节一致**（`result3.json` + examples 产物当 golden） | 漏一处就"看起来生效、实际没生效"，要逐函数清点 |
| C | **CLI 与工具** | `--rules PATH`、`--dump-rules`、`--explain`；`library.py` / `corpus_audit.py` / `tag_audit.py` 同步 | 换规则后 `--explain` 能指出"哪条原型/权重/分档产生了这个标签" | 命令行参数膨胀；建议统一放进"规则"一节而不是散落 |
| D | **回归与校准** | 每份 ruleset 生成 golden（报告 + 分段文档）；`corpus_audit` 接受 ruleset，输出"某规则在 313 首上的分布" | 换规则 → 差异只出现在预期字段；审计能报"这条阈值把 X% 判成 Y" | 没有语料的自定义阈值仍是拍数字，工具必须把这句话说出来 |
| E | **工具链** | `mood rules init`（脚手架）、`rules validate`（错误带字段路径）、`rules diff a b` | `diff` 只列变化的规则与受影响的输出字段 | 别做成通用配置框架，够用即可 |
| F | **自定义原型 / 词表** | 原型表与 `EMOTION_TAGS` / `SCENE_TAGS` 进 ruleset；新增原型要带"声学可证成"的约束 | 加一个原型后，报告与 viewer 都能正确显示；证据链指向它 | **必须先做三层化（tier + 证据链）**，否则自定义原型会直接污染 V/A |
| G | **权重定制** | 唤醒 5 条、效价 4 条、能量 3 条、指纹七维权重 / 相似度维度子集 | 权重和必须归一或有显式校验 | 见 §5 的校准证据：调权≠提准，定位是"领域定制" |
| H | **provenance** | JSON 顶层 `ruleset: {id, version, hash}`；viewer 显示；分段文档同样带 | 报告能自证规则；两份不同规则的报告可直接 diff | 老产物没有该字段，要允许缺失 |

## 4. 分期建议

### 第一期（3–4 天，最小闭环）

1. `lib/mood/ruleset.py`：只覆盖 **原型表 + 5 组权重 + 12 组分档 + 3 个聚合阈值**（先不做词表/场景表）；
2. 用 `rules` 参数贯穿 `emotion` 与 `audio_mood` 与 `descriptors` 三个文件；
3. CLI 加 `--rules` / `--dump-rules`，`--rules` 缺省时用内置默认；
4. 建 golden：用 `examples/run_examples.py` 的全部产物 + `result3.json` 做基线，要求**零差异**；
5. 写一份"自定义规则"的最小示例（只改 `MIXED_MARGIN` 与亮暗分档），验证差异可解释。

### 第二期（1.5–2 周，工具链）

`rules init / validate / diff`、`--explain`、`corpus_audit --rules`、规则版本的 golden 目录、
报告里的 `ruleset` 块与 viewer 展示。

### 第三期（1 周 + 决策，结构级开放）

三层化的 tier/证据链 → 原型表与词表进 ruleset → 允许新增原型。
**这一步之前不建议开放"自定义原型"**：原型是 V/A 的计算入口，改动它会连带 `dominant`、
场景、标签分布、指纹，需要合同级的版本管理。

## 5. 三个必须先说清的风险

1. **契约漂移。** `dominant`、`tags`、`fingerprint`、`label_distribution` 都是下游依赖的契约。
   规则可换意味着"同音频不同输出"，必须用 `ruleset.hash` 钉死"同规则同输出"，否则结论不可复现。
2. **别把规则做成代码。** 允许用户塞 Python 钩子会立刻丢掉确定性、可审计、可比较三条。
   规则是数据；最多保留受控的"分档表达式"，且必须能被静态校验。
3. **权重定制 ≠ 提高准确率。** `HANDOFF.md` §5.6 已用 1866 个同 stratum 对 + 5510 个跨 stratum 对做过 AUC：
   等权 0.571，随机搜最优约 0.62，且会把明亮度/低频/走向压到接近 0。**开放权重的定位应是
   领域定制（"我只要律动相似"），不是调准。** 这一句要写进规则文档，免得后来人反复调参。

## 6. 验收标准（第一期）

- 默认规则：`result3.json`、examples 全部产物与 2.22.0 **逐字节一致**；
- 换规则：差异只出现在该规则影响的字段，且 `--explain` 能解释；
- 非法规则：`--rules bad.json` 报字段路径与期望类型，退出码 2；
- 回归：411 项单元测试、28 条 examples、两份 JS 冒烟全过；
- 文档：`--dump-rules` 的输出可以直接当"规则说明书"读。

## 7. 明确不做

- 不做**插件式评价函数**（Python 钩子 / 表达式求值）；
- 不做**自定义特征提取**（FFT、包络、chroma 属算法层）；
- 不做**在线规则市场/分发**（先把本地文件做稳）；
- 不做**每首歌一套规则**（规则是口径，不是标注；逐曲差异靠 `--key`/`--bpm`/分段文本表达）。

## 附录 A · 常量分类（草稿，待确认）

| 类别 | 例子 | 是否进规则 |
| --- | --- | --- |
| 坐标/原型 | `PROTOTYPES`、`AROUSAL_WEIGHT`、`SIGMA` | ✅ |
| 归一化区间 | `TEMPO_RANGE`、`LOUD_RANGE`、`CENTROID_RANGE` | ✅ |
| 权重 | `AROUSAL_WEIGHTS`、`VALENCE_*_WEIGHT`、`ENERGY_WEIGHTS` | ✅ |
| 分档 | `BRIGHTNESS_BANDS` … `ENERGY_BANDS`（12 组） | ✅ |
| 聚合/名额 | `MIXED_MARGIN`、`SCENE_FLOOR`、`SCENE_TRACK_SHARE`、`SCENE_TAG_SLOTS` | ✅ |
| 词表 | `EMOTION_TAGS`、`SCENE_TAGS` | 第二期（结构级） |
| 分析窗口 | `TARGET_RATE`、`FRAME_SIZE`、`WINDOW_SPACING`、`DEFAULT_SECONDS` | ❌（算法层） |
| 走向阈值 | `TREND_*`、`RISE_*` | ⚠️ 建议放规则（已按语料校准，属于可调口径） |
| 格式常量 | `PCM`、`ULAW_TABLE`、`RAW_FORMATS`、`NOTE_NAMES` | ❌ |

## 附录 B · ruleset JSON 草案（默认值即当前常量）

```json
{
  "kind": "mood-ruleset",
  "id": "default",
  "version": "1",
  "extends": null,
  "prototypes": [
    {"name": "喜悦", "valence": 0.85, "arousal": 0.62, "aliases": ["快乐", "欢愉"]},
    {"name": "激昂", "valence": 0.55, "arousal": 0.92, "aliases": ["兴奋", "热血"]},
    {"name": "温柔", "valence": 0.68, "arousal": 0.22, "aliases": ["甜蜜", "暧昧"]},
    {"name": "平静", "valence": 0.22, "arousal": 0.10, "aliases": ["安宁", "舒缓"]},
    {"name": "伤感", "valence": -0.72, "arousal": 0.32, "aliases": ["悲伤", "苦情"]},
    {"name": "愤怒", "valence": -0.70, "arousal": 0.88, "aliases": ["怒火", "宣泄"]},
    {"name": "紧张", "valence": -0.55, "arousal": 0.62, "aliases": ["紧绷", "压迫", "不安"]}
  ],
  "emotion": {"arousal_weight": 0.85, "sigma": 0.30, "hint_boost": 1.5,
              "mixed_margin": 0.06, "mixture_top": 4, "mixture_floor": 0.03},
  "audio": {"sigma": 0.22, "confidence_cap": 0.82,
            "manual_tempo_strength": 0.75, "manual_key_strength": 0.75},
  "ranges": {
    "tempo": [55.0, 165.0], "onset": [0.3, 6.0], "loud": [-32.0, -8.0],
    "centroid": [250.0, 2000.0], "zcr": [150.0, 1500.0],
    "flux": [0.05, 0.45], "low": [0.0, 0.5]
  },
  "weights": {
    "arousal": {"tempo": 0.34, "onset": 0.24, "loud": 0.22, "bright": 0.12, "flux": 0.08},
    "valence": {"mode": 0.62, "bright": 0.16, "noise": 0.10, "tempo": 0.10},
    "energy": {"loud": 0.40, "onset": 0.30, "low": 0.30}
  },
  "bands": {
    "brightness": [[400.0, "暗淡"], [700.0, "偏暗"], [1100.0, "均衡"], [1600.0, "偏亮"], [null, "明亮"]],
    "texture": [[600.0, "干净"], [1100.0, "略有颗粒"], [null, "颗粒明显"]],
    "low": [[0.15, "偏薄"], [0.35, "均衡"], [null, "厚重"]],
    "groove": [[0.15, "自由节奏"], [0.45, "律动较弱"], [null, "律动稳定"]],
    "tempo": [[60.0, "极慢"], [80.0, "慢"], [100.0, "中慢"], [120.0, "中速"], [140.0, "快"], [170.0, "很快"], [null, "极快"]],
    "tonal": [[0.15, "调性模糊"], [0.40, "调性中等"], [null, "调性明确"]],
    "track_dynamic": [[8.0, "动态窄"], [14.0, "动态中等"], [null, "动态宽"]],
    "section_dynamic": [[8.0, "段内窄"], [14.0, "段内中等"], [null, "段内宽"]],
    "loudness": [[-30.0, "很轻"], [-20.0, "偏轻"], [-12.0, "适中"], [null, "偏响"]],
    "tension": [[0.30, "松弛"], [0.55, "平稳"], [0.78, "紧绷"], [null, "急促"]],
    "harmonic": [[0.08, "谐波清晰"], [0.20, "略显噪声"], [0.35, "噪声明显"], [null, "噪声性为主"]],
    "attack": [[25.0, "硬起音"], [80.0, "中性起音"], [150.0, "软起音"], [null, "无明显起音"]],
    "energy": [[0.2, "很低"], [0.4, "偏低"], [0.6, "中等"], [0.8, "偏高"], [null, "很高"]]
  },
  "aggregation": {"scene_track_share": 0.40, "scene_floor": 0.30, "scene_weight": 0.55,
                  "scene_slots": 2, "emotion_slots": 3, "min_section_seconds": 0.5,
                  "overlap_epsilon": 0.01, "reconcile_tolerance": 0.15}
}
```

> 说明：`bands` 里 `null` 表示"上界无限"；`weights` 建议校验为 **≤ 1 且显式声明是否需要归一**
> ——现状里 `valence` 组合计是 **0.98**（不是 1），这是历史值，不要为了"凑 1"去改默认行为；
> `extends` 预留"在默认规则上打补丁"的用法，第一期可以不实现。

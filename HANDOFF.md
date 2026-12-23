# 交接文档（HANDOFF）

> 用途：给新对话/新协作者接手后续工作。当前版本 **3.5.2**，562 项测试。
> 读完这一份即可继续干活；细节以代码、`README.md`、`CHANGELOG.md` 为准。
> 最近一次快照：`backups/mood-snapshot-v2.13.1-20261213-1030/`（2.13.1 完成态）。
> 说明：2.6.0 没有单独快照，它的基线是 `backups/mood-snapshot-v2.5.0-20261212-1925/`。
> 更早的回归基线：`backups/mood-snapshot-v2.3.0-20261212-0010/`（2.4.0 开工前）。

## 1. 项目是什么

纯 Python 标准库实现的**音频**情绪/音色分析：输入音频，输出效价、唤醒度、能量、主导情绪、
并列判定、细分标签、场景标签、逐段分析、动态走向、音色描述与音色指纹（相似度检索）。
默认情绪分析无机器学习、无第三方依赖（只有可选的 `gui.py` 需要 PyQt5）、不联网、结果确定；3.0.0 起另有默认关闭的纯 Python OpenMIC 器乐多标签模型。

- 版本：`lib/mood/version.py` 是唯一来源，当前 `3.5.2`；`python lib/main.py --version`。
- 2.0.0 起**只做音频**；歌词与融合路径归档在 `archive/lyrics/`，可运行的 1.1.0 快照在
  `backups/mood-snapshot-v1.1.0-20261211-2018/`。不要重新引入歌词路径。
- 测试：562 项，`python -m unittest discover -s tests -t .`
- 手动覆盖：速度用 `--bpm`、调性用 `--key`；`--struct` 文本里还能逐段写 `bpm=` / `key=`，
  优先级都是 **段内 > 命令行 > 自动**。
- 采集侧（网易云歌单搬运 `tools/netease.py`）已恢复为 `lib/tools/dev/netease.py`，并新增
  `netease_playlist.py`（2.52.0）；历史导入清单仍留在 _trash（原退役记录）：
  `_trash/`（2026-12-13 清理）；语料种子表仍在 `data/corpus/`，审计不受影响。

## 2. 目录与关键文件

```
gui.py                  # 桌面 GUI（PyQt5，可选）：main.py + 全部工具的窗口化入口
lib/
  main.py               # 运行入口（把 lib/ 加进 sys.path）→ mood.cli
  mood/                 # 核心代码：分析库（可单独拷走复用）
    model.py              # MoodReport（含 energy；无 lines/evidence/components）
    emotion.py            # 效价-唤醒度 → 情绪原型 / 并列 / 标签 / 场景
    audio_features.py     # 速度、响度、频谱、chroma、起音、趋势（rise_*）…
    audio_mood.py         # 特征 → 坐标 + 分段报告（--segments）
    descriptors.py        # 描述层：亮度/颗粒/低频/律动/速度/调性/紧张度/谐波性/起音/能量/走向
                          #   + texture（六条坐标）+ section_features()
    fingerprint.py        # 音色指纹（七维向量）与相似度 / 差异 / 排序
    emotion_vector.py     # 情绪向量（V/A 两维）与相似度 / 差异 / 排序
    vectors.py            # 相似度度量的唯一口径（两套向量共用）
    aggregate.py          # 分段汇总（--segments 与 --struct 共用）
    sections.py           # --struct：解析、逐段分析、汇总、coverage/contrast/highlights
    report.py             # 终端 / Markdown / JSON 渲染
    media.py              # 音频输入分派
    cli.py                # 命令行
    help.py               # 集中帮助主题（topics/get/text/render）
    version.py            # 版本号
  tools/
    sections_gen.py       # 按乐段生成结构化分段文本（含 --uniform / --embed-bpm / --embed-key）
    library.py            # 库模式：批量扫描 + 音色指纹聚类 + 索引/CSV/M3U
    compact_json.py       # JSON 提纯 / 压缩（档位 full / lean / mini，可选 gzip）
    auto_sections.py      # 自动分段草稿（标准版）：猜边界，输出 --struct 兼容文本（独立工具）
    auto_sections_high_precision.py  # 自动分段草稿（高精度版）：边界精修 / 重复一致性 / 稳定元数据
    sections_editor.html  # 分段草稿编辑器：播放器式拖选标注 → 导出 --struct 文本（单文件）
    viewer.html           # 单文件查看器（六条音色轴、能量 KPI、分段表）
    player.html           # 跟播播放器：音频 + 分段 JSON → 播放时下方同步当前段分析（单文件）
    dev/                  # 开发/审计类工具（不是日常外围工具）
      synth.py            # 测试/示例用的标准库音频合成（562 项测试 / examples / make_demo_audio 共用）
      corpus_audit.py     # 语料审计：匹配下载目录与语料 CSV，输出校准分布表（--jobs / --cache）
      audit_runner.py     # 审计执行器：子进程分片 + 缓存
      audit_worker.py     # 审计分片 worker
      netease.py          # 网易云搜索/歌单搬运
      netease_playlist.py # 批量解析 song_id / 外链下载
      mtg_jamendo.py      # MTG-Jamendo 标签均衡选集 + 公开音频下载
mtg_jamendo_repair.py # 下载失败曲目的同标签补位
train_labels.py     # 标签系统样本整理、特征缓存与顺序训练
mtg_audit.py        # MTG 主表治理 + 60 秒分布审计
mtg_stage2.py       # MTG 向量 AUC 与库模式门槛复现
mtg_stage3.py       # MTG 小样本自动分段与 --whole 对账
mtg_stage4.py       # MTG 史诗感构念外部验证
mtg_baseline.py     # 旧 313/303 语料同引擎重审
openmic_data.py     # OpenMIC 清单/稀疏标注/分组切分
openmic_features.py # OpenMIC 10 秒窗口特征缓存
train_instruments.py # OpenMIC 器乐多标签训练
instruments/features.py # 器乐特征与滑窗
instruments/model.py # 器乐模型前向/组合解码
instruments/inference.py # 器乐滑窗推理与整曲聚合
instruments/policy.py # 器乐黑白名单策略
      tag_audit.py        # 场景隶属度/覆盖率审计
      make_demo_audio.py  # 生成示例 WAV
dev/                    # 开发与测试基础设施（不 import mood，不进主链路，见 dev/README.md）
  run_checks.py         # 一条命令跑完所有测试：单元 → 示例 → viewer 冒烟 → 编辑器冒烟 → 播放器冒烟 → GUI 冒烟
  viewer_smoke.js       # lib/tools/viewer.html 的 Node 冒烟
  sections_editor_smoke.js # 分段编辑器的 Node 冒烟（116 项）
  player_smoke.js       # lib/tools/player.html 的 Node 冒烟（78 项）
  gui_smoke.py          # gui.py 的 Qt offscreen 冒烟（144 项；没有 PyQt5 时跳过）
tests/                  # 562 项 unittest
archive/lyrics/         # 已归档的歌词/融合代码 + 恢复说明
_trash/                 # 2026-12-13 清理移出的临时代码/产物（netease、调试图、中间审计），
                        #   清单与恢复命令见 _trash/README.md；不参与构建和测试
CHANGELOG.md            # 版本日志（1.0.0 起）
API.md                  # Python API 参考（lib/mood 公开面 + tools 函数式入口）
HANDOFF.md              # 本文件
```

## 3. 已定下的核心契约（不要随意改）

- **坐标**：valence ∈ [-1,1]，arousal ∈ [0,1]；**7 个音频原型**（喜悦/激昂/温柔/平静/伤感/愤怒/紧张）。
  恐惧/孤独/怀旧已移出 `PROTOTYPES`（2.13.1），归入构念层，见 `待办事项/标签三层化（物理-感受-构念）.md`；
  不要把它们重新加回原型表，也不要用音频硬判。
- **能量 `energy`（0~1）**：`0.40·响度 + 0.30·起音密度 + 0.30·低频占比`；
  锚点与 `audio_mood` 共用（响度 -32~-8 dBFS、起音 0.3~6 次/秒、低频 0~50%）。
  - 描述层独立成组「能量 · 能量」，分档 很低/偏低/中等/偏高/很高（0.2/0.4/0.6/0.8）；
  - `TIMBRE_AXES` 六条：明亮度 / 谐波性 / 颗粒 / 起音 / 低频 / **能量**；
  - `MoodReport.energy`：终端主表、Markdown、JSON、viewer KPI 都有；分段汇总按覆盖时长加权；
  - 与 arousal 的区别：arousal 是情绪激活度（含速度、明亮度、音色变化），energy 是物理/感知强度
    （响度 + 密度 + 低频重量）。两者相关但不是同义词。
- **并列**：占比差 < `MIXED_MARGIN`(0.06) 时 `dominant` 写成 `"A / B"`，`tied` 列出全部；
  `description` 写"（难以区分）"。
- **标签作用域**：分段报告 `tag_scope="section"`，**不出现场景**；单曲报告与 `finalReport`
  是 `"track"`。场景：派对/健身/通勤/散步/专注/助眠；聚会已并入派对、日光已移除、运动改健身；
  整曲场景要求 **≥40% 时长**（`SCENE_TRACK_SHARE`），段落隶属度阈值 `SCENE_FLOOR`(0.30)。
- **标签名额**：情绪 3 + 场景 2；选取规则是"主导+混入各取一个主标签，再按得分补齐"。
- **分段汇总**：`label_distribution` 决定主导情绪（不是平均坐标）；并列段按构成比例分配；
  坐标/强度/能量按覆盖时长加权。`--segments` 与 `--struct` 共用 `aggregate.py`。
- **描述层只读**：任何描述/质地/能量计算不得改变 V/A（有测试盯着）。
- **动态走向**：字段是 `trend_slope`、`rise_seconds`、`rise_gain_db`、`rise_start`、`rise_strength`
  （2.3.0 把 `build_*` 改名为 `rise_*`，破坏性变更，旧产物没有 `rise_*` 键）。
  阈值：8 秒窗、2 秒步进、**窗口 ≥6 dB**、≥0.4 dB/s、单调比例 0.55；
  判"响度持续上升"还要求跨度 ≥8 秒且增益 ≥6 dB（2.11.0 按语料校准，旧 3 dB/4 秒命中 78%~91%）。
  描述取值只说响度包络：**响度持续上升 / 响度持续下降 / 平稳 / 起伏**，
  **不要**改回"渐强 / build / drop / riser"——那会被下游读成段落角色。
- **音色速写**：最多 3 个分句，不出现数值与乐器名。
- **音色指纹**：七维固定顺序 `DIMENSIONS = (明亮度, 谐波性, 颗粒, 起音, 低频, 能量, 走向)`，
  全部 0~1；**不含 V/A**。相似度 = `1 − 七维平均绝对差`（归一化曼哈顿，不用余弦——
  全正向量在余弦下挤在 0.9 以上）；只比较两边都有的维度，没有公共维度返回 `None`。
  报告里的 `fingerprint` 是契约字段；分段时按覆盖时长加权。
  加维度属于 breaking（旧产物的指纹会缺维，但相似度会跳过缺失维，不会崩）。
- **手动覆盖（`--bpm` / `--key`）**：段内值（`bpm=` / `key=`）> 命令行 > 自动。
  手动时 `tempo_source` / `key_source` 记 `"manual"`，自动值另存 `tempo_detected` /
  `key_detected`；`mode_strength` 是**生效值**（手动时抬到 `MANUAL_KEY_STRENGTH`(0.75) 的下限），
  自动检测的调性明确度另存 `mode_strength_detected`。调式是效价的主线索（权重 0.62），
  所以改 `--key` 会实打实改效价——这是有意的，别"顺手"把它挡掉。
- **版本纪律**：SemVer；每次改动前备份到 `backups/mood-snapshot-v<当前版本>-<时间>/`；
  改动写入 `CHANGELOG.md`；删/改契约按 breaking 处理。

## 4. 分段相关（当前实现）

- `--struct`：逐段完整报告 + `finalReport` 汇总（标签分布、场景、质地、能量加权）；
  每段可写 `bpm=` / `key=`（逗号可省略：`bpm=125 key=G`），`--whole` 时若段内有手动值，
  `reconcile.notes` 会提示"全曲参照与分段线索可能对不上"；
- `--segments N`：等分段落，走同一套 `aggregate.py`；输出仍是单曲报告，
  但带 `label_distribution` / `tag_scope` / `dominant_source="sections"`；
  `segments` 与 `--struct` 的 `sections` 同构（含 `energy` 与 `features`）；
- 段条目的 `features` 小字典：`明亮度 / 颗粒 / 起音 / 低频 / 走向`（`走向` 只给强度，
  方向看该段描述层的「动态 · 走向」）；
- `auto_sections.py --draft PATH`（2.47.0）：加工半成品草稿——标题、时间区间原文与已有 `bpm` / `key`
  原样保留，只补缺失字段（默认写回草稿本身；`-` 读标准输入；`--json` 标记 `mode="refine"`）。
- `auto_sections_high_precision.py`（2.48.0）：高精度版分段草稿——默认开启边界时间精修、重复段落一致性、
  按旧式粗分段区域继承稳定 bpm/key（`--no-boundary-refine` / `--no-repeat-consistency` /
  `--no-key-consistency` 关闭）；`--draft` 补全草稿复用 `auto_sections.run_draft_mode`，输出头与
  `--json` 的 `tool` 标明高精度版。GUI 工具箱 auto_sections 页与流水线第 2 步都可选版本。

## 5. 下一步与未决事项

- **已完成（2.4.0）**：音色指纹 + 相似度（原候选 1）。`lib/mood/fingerprint.py` 提供
  `fingerprint()` / `of()` / `similarity()` / `differences()` / `rank()`，
  CLI 用 `--similar`（配 `--json` 出相似度文档）。
- **已完成（2.5.0）**：库模式（`lib/tools/library.py`）。批量扫描 → LEADER 聚类 → 索引 JSON /
  CSV / 每簇一个 M3U；并簇门槛在 2.10.0 按语料重定为 0.90（音色）/0.93（情绪）。
- **已完成（2.6.0）**：自动分段草稿（`lib/tools/auto_sections.py`）。独立工具、不进主链路、
  只找"变化点"不判段落角色；输出 `--struct` 兼容文本，`--json` 带置信度与未采用的备选边界。
- **已完成（2.7.0）**：情绪向量（`lib/mood/emotion_vector.py`，两维：效价重标 + 唤醒），
  CLI 用 `--similar --by mood`；与音色指纹共用 `lib/mood/vectors.py` 的度量口径。
  **注意**：相似度文档的逐文件键已从 `fingerprint` 改名为 `vector`（breaking），并新增 `by`。
- **已完成（2.8.0）**：`--whole` 全曲参照 + 对账（`wholeReport` + `reconcile`，
  `finalReport` 不动、标签不合并）；库模式 `--by mood`（索引键统一为 `vector`，新增 `by`，breaking）。
- **已完成（2.9.0）**：语料审计（`tools/corpus_audit.py`）。匹配下载目录与语料 CSV，
  输出能量直方图、走向触发率、同/跨 stratum 相似度分布（两套向量），产物 `data/corpus/audit.json`。
- **已完成（2.10.0）**：库模式门槛按语料校准（音色 0.90 / 情绪 0.93）。
  能量分档维持 0.2/0.4/0.6/0.8（真实语料 7/21/46/25/0.3%，可用；"很高"稀有是能量公式上限所致）。
- **已完成（2.11.0）**：走向阈值按语料校准：窗口 ≥6 dB，描述层要求 ≥8 秒且 ≥6 dB。
  触发率从 78%（60 秒）/91%（整首）降到 32% / 41%。校准依据：`audit.json` / `audit_full.json`。
  **注意**：S7「爬升史诗」并未比其他 stratum 更容易触发，说明这个指标只能描述"响度在爬"，
  不能识别段落角色——与既有口径一致，别拿它当 build 检测器。
- **已完成（2.12.0）**：动态范围分档按语料校准为 **10 / 20 dB**（旧 6/12 把 84% 的歌判成
  "动态宽"）。依据：压缩流行中位 13.4 dB、真管弦中位 25.1 dB；段级动态天然更小，
  档位词改为可测的"动态窄 / 中等起伏 / 动态宽"。
  最终全库审计（`data/corpus/audit_final.json`，313 首，v2 + supplement + fix 三份语料）：
  能量分档 3% / 16% / 51% / 30% / 0%（0.2/0.4/0.6/0.8 可用，"很高"稀少是公式上限）；
  动态分档 8% / 64% / 28%；走向触发率 **34.5%**；S11 真管弦动态中位 25.1 dB、
  S10 压缩流行 13.3 dB——三处分档/门槛都已与语料对齐。
- **已完成（2.13.0）**：动态拆成两套刻度：整曲「动态窄/中等/宽」用 1 秒 RMS 的 95−10
  （`dynamic_db`），段落「段内窄/中等/宽」用帧级 95−10（新增 `frame_dynamic_db`）；
  计算分位忽略 < -60 dBFS 的静音帧。两套 8/14 dB 分档分别按 313 首整曲、1484 个 10 秒段校准。
  报告里整曲写「整曲动态」，分段写「段内电平跨度」；段内动态不进整曲纹理签名。
  新增 4 项回归测试：安静前奏+高能主体不被整曲判窄、两种切分长度标签一致、静音不抬跨度。
- **已完成（2.13.1）**：清掉原型表死条目——恐惧/孤独/怀旧移出 `PROTOTYPES`，
  原型表只留 7 个声学可证成的；`SEMANTIC_ONLY` 置空、`EMOTION_TAGS` 对应三条删除。
  三者作为构念层例子留在三层化文档里，不参与 dominant / V/A。
- **已完成（2.14.0）**：手动调性。`--key`（单曲、`--struct`、`--segments`、库模式都能用），
  `--struct` 文本里每段可写 `key=Gm`（逗号可省略：`bpm=125 key=G`）；
  优先级 **段内 key > --key > 自动判定**。写法是"根音 + 可选的大/小调后缀"，
  `C` / `Am` / `F#m` / `Bb` / `Db 大调` / `C#min` 都认，升降号按用户写的保留（`Bb` 不改写成 `A#`）。
  数值口径见 §3「手动覆盖」；`viewer.html` 本来就在读 `key_source` / `key_detected` /
  `mode_strength_detected`，这次是把字段补齐。
- **已完成（2.15.0）**：自动分段草稿支持置信门槛 `--min-confidence`——低于门槛的边界不导出，
  两侧的段合并。**合并方向由边界决定、不由段决定**：一段两侧的边界里保留更可靠的那个结构关节，
  这段的时长就并给保留侧（`0.07` 的起界被砍 → 段 1+段 2 合并；反过来若终界更弱 → 并入下一段）。
  终端逐条打印 `合并 X（置信 a < 门槛）→ 段 i + 段 i+1`，JSON 的 `merged` 留档、`boundaries[].kept` 标保留，
  不静默丢。默认 0 = 全量导出（边界与分段与旧版一致，只在摘要和 JSON 里多出门槛/保留标记）。实测 76 段的 test.mp3：门槛 0.15 → 55 段、0.25 → 46 段。
- **已完成（2.16.0）**：分段草稿编辑器 `lib/tools/sections_editor.html`（单文件、无依赖）。
  播放器式时间轴：拖选区间打标签（名称 / bpm / key / 起止），点段落可改、可并与下一段；
  能打开 `auto_sections.py` 的草稿续编、新建空白草稿、导出 `--struct` 兼容文本（下载或复制）。
  口径与 Python 侧一致（`分:秒.百分秒`、调性写法、bpm 20~400），导出文本已用 `lib/main.py --struct`
  端到端核对。冒烟 `node dev/sections_editor_smoke.js`：93 项，含导出往返与"UI 引用的 id 都在"。
  已用 `browser-use` 插件（子代理会话）做过真实浏览器验收：加载、回填、并段、新增、导出、
  音频加载、拖选、截图，零 console 报错；修掉的问题记在 `CHANGELOG.md` 的 2.16.0 里。
- **已完成（2.17.0）**：编辑器时间轴可缩放——滚轮在指针处缩放、Shift+滚轮 / Shift+拖拽平移、
  「− / 视野 xx 秒 / ＋ / 复位」按钮、自适应时间刻度（0.5 秒~30 分钟一档）、播放时视野跟随、
  选中视野外的段落自动挪过去。波形改存**每桶 min/max**（每秒 24 桶、上限 4 万），放大后仍有细节。
  视野数学放在 `#core`（`clampWindow` / `zoomWindow` / `panWindow`），最小视野 0.5 秒。
  实测 31 分钟 `test.mp3`：全曲 → 237 秒视野约 1.8 秒内完成，刻度随之从 5 分钟级切到 30/10 秒级。
- **已完成（2.18.0）**：编辑器加了三样——**Alt+左键拖动整段**（段长不变、表单实时跟随、拖出边界会夹住）、
  **时间网格开关**（步长随缩放自适应，读数「网格 60 秒 / 10 秒」）、**两种吸附开关**：
  「吸附网格」是量化、只在网格打开时可用（关网格会自动取消并置灰）；「吸附段落边界」磁吸其它段的
  起止 + 0 + 全曲，阈值 10 像素。两个都开时取更近的候选；整段拖动时在两端里挑需要最小调整的那条，
  所以**段长不变**（代价是两端不会同时落在网格上，这是几何必然，不是 bug）。
  吸附数学（`niceStep` / `snapTime` / `snapMove`）在 `#core` 里，冒烟 92 项。
- **已完成（2.19.0）**：两修三增。修：① 吸附网格从"量化"改成**磁吸**（只有落在 10 像素阈值内才吸，
  格间可自由落点；`snapTime` / `snapMove` 的网格分支都加了阈值）；② 添加段落后同时清空
  选择区间、表单与拖拽状态，蓝色框不再残留。增：① **拖放载入**（音频 / `.txt` 草稿，整页虚线提示）；
  ② **段落边界可拖动改长度**（8 像素内命中、最短 0.5 秒、受吸附影响，拖动期间冻结视野、
  拖长后松手自动重新适配时间轴）；③ **选择区间可平移、可拖两端改长度**（`move` / `col-resize` 光标，
  点空白取消选择）。冒烟 93 项。浏览器验收见 `CHANGELOG.md` 与 `_agent-browser/shots/fix-*.png`。
- **已完成（2.20.0）**：修「缩放时拖长度会把视野复位」——根因是拖动开始时把 `state.view` 设成当时窗口、
  松手又按"全曲 > 可视窗口末端"判断并置空；现在拖动期间只用独立的 `dragView` 冻结映射，
  **不碰 `state.view`**，松手也不复位，拖动范围限制在开始时的可视窗口内。
  版面改成「100vh 三段式」：播放器撑满、时间轴弹性高度（`ResizeObserver` 同步画布）……
  列表在剩余空间内部滚动，长表单自己滚。冒烟仍 93 项（布局属 DOM 行为，靠浏览器验收）。
- **已完成（2.21.0）**：版面改「左右两栏」——右栏表单通高 330px；左栏上下 **3:2** 分播放器 / 段落列表，
  比例固定，**加段落不压缩播放器**，列表只在自身区域滚动；≤900px 退化成单列并恢复整页滚动。
  冒烟仍 93 项（纯布局）。
- **已完成（2.22.0）**：`examples/` 功能巡览——28 个可执行示例覆盖命令行、结构化分段、相似度、
  库模式、自动分段（含置信门槛）、生成器、语料审计、标签审计、裸 PCM、Python API。
  `examples/make_assets.py` 用 `lib/tools/dev/synth.py` + 定长 LCG 噪声造素材（72s 亮 / 24s 暗 /
  16s 噪声 / 48s 结构 / 6s 裸 PCM / 3 首 12s 语料，全部确定性）；`examples/run_examples.py`
  逐条执行并断言退出码与产物，产物进 `examples/output/`（每次重建），**28/28 通过、约 30 秒**，
  其中 `13-struct-strict` 是预期失败用例。人读版目录在 `examples/README.md`。
- **已完成（2.24.0）**：测试集中管理 + viewer 冒烟转绿。
  `dev/run_checks.py` 一条命令跑四层（unittest 411 → examples 28 → viewer 冒烟 → 编辑器冒烟 93），
  逐层打印、失败退出码 1、`--only` 可单独复跑、无 Node 时 SKIP。
  viewer 侧修了两处口径漂移：面板改回文档里的名字（**歌曲地图** / **覆盖口径**），
  覆盖口径面板不再在"无重叠无空隙"时被隐藏（README 承诺严格分区要显示覆盖率 100%），
  并补上 `out_of_order` 提示；单曲报告的 `details > 5` 断言改为 `>= 2`（当前是一整块面板 + 原始 JSON）。
- **已完成（2.25.0）**：目录结构改为 `音乐情绪分析/lib/mood/`（核心库在 `lib`，其余工具/测试/示例/
  素材/文档留在项目根）。`main.py` 留在根做入口（把 `lib` 加进 `sys.path` 再调 `mood.cli`），
  `tools/*` 与 `examples/py/library_usage.py` 改为插入 `<项目根>/lib`，`tests/__init__.py` 负责
  把 `lib` 放进 `sys.path`（所以 `python -m unittest discover -s tests -t .` 照旧可跑）；
  `lib/mood/cli.py` 的 `_sample_dirs` 上溯三级找 `<项目根>/data`。
- **已完成（2.26.0）**：再收一层——`main.py` → `lib/main.py`、`tools/` → `lib/tools/`、
  `viewer.html` → `lib/tools/viewer.html`（入口命令变为 `python lib/main.py ...`）。
  `lib/tools/*.py` 的引导改为 `LIB=上两级 / ROOT=再上一级`，`examples/run_examples.py` 的 28 条命令
  与两个冒烟脚本的 HTML 路径同步；`lib/` 现在可整体拷走（entry + mood + tools）。
- **已完成（2.27.0）**：`synth.py` 从 `dev/` 移到 **`lib/tools/dev/synth.py`**——它是测试与示例
  共用的工具，跟着 `lib` 走，但单独收在 `tools/dev/` 下、不混进外围工具链。
  15 个测试与 `examples/make_assets.py` 改 `from tools.dev.synth import ...`，
  `lib/tools/make_demo_audio.py` 的引导改为插入 `lib`；根 `dev/` 只剩 `run_checks.py` + 两个冒烟
  （`dev/__init__.py` 随之删除）。`lib` 现在代码层面完全自洽，无反向依赖。
- **已完成（2.28.0）**：项目目录从 `音乐情绪分析` 改名为 **`music-mood-analysis`**
  （kebab-case、小写 ASCII）；内部结构与代码路径不变，README 目录树与相关文档同步。
- **已完成（2.29.0）**：新增 **`API.md`**（Python API 参考）：导入方式、`mood.__all__` 签名与参数语义、
  `MoodReport`/`AudioFeatures`/`WavSource`/分段文档的结构、子模块与异常、`lib/tools/` 的函数式入口、
  典型流程与限制。README / examples/README / HANDOFF 加了指针。
- **已完成（2.30.0）**：`examples/py/` 新增三个 Python API 示例并进冒烟：
  `api_core.py`（`mood.__all__` 13 个名字 + `descriptors` + `report.to_dict/render_*` + `strict`/`whole`）、
  `api_similarity.py`（`fingerprint`/`emotion_vector`/`vectors` 的 `of/similarity/differences/rank`）、
  `api_tools.py`（`lib/tools` 的函数式入口 + `synth`）；`run_examples.py` 28 → **31** 条并各带断言。
- **已完成（2.31.0）**：`auto_sections.py` 的 `--min-confidence` 默认值改为 **0.15**（默认不再全量导出，
  弱边界并掉；显式 `0` 才全量）；`corpus_audit.py` / `tag_audit.py` / `make_demo_audio.py` 移到
  `lib/tools/dev/`（与 `synth.py` 同组），引导多上溯一级、测试与示例路径同步。
- **已完成（2.32.0）**：新增 **`lib/tools/compact_json.py`**（JSON 提纯 / 压缩，档位
  `full` / `lean` / `mini`，可选 `--gzip`、可读 `.json.gz`、支持单曲/数组/分段文档；`result3.json`
  818 KB → lean 235 KB / mini 134 KB / mini+gzip 16.6 KB，三档产物都能被 viewer 渲染）；
  `tests/test_compact_json.py` 13 项（总数 411 → 424）；examples 32/33 两条（总数 31 → 33）。
- **已完成（2.33.0）**：「噪声」按声学形态细分——`descriptors.noise_form(features)` 用
  `key_corr / peak_count / chroma_entropy / floor_flatness / frame_dynamic_db` 把平坦度 ≥ 0.20 的
  噪声感分成 `宽带噪声 / 底噪型 / 多声源叠加 / 谐波复杂`，写进 `谐波性` 取值（如
  `噪声性为主（多声源叠加）`）与 `timbre_summary`。`AudioFeatures` 新增 `peak_count` /
  `floor_flatness` / `chroma_entropy`（`corpus_audit.measure()` 同步输出）；测试 +13 → 438；
  examples 34（`noise.wav` → `宽带噪声`）。**阈值是启发式的，待重跑语料审计后校准**。
- **已完成（2.34.0）**：「噪声」标签整体退役（`noise_form` 删除）——`谐波性` 取值改成
  谐波清晰/谐波为主/频谱偏平/频谱平坦/频谱很平；新增 `频谱` 组（谱峰密度 / 音级分散 / 安静帧平坦度）
  与 `信号` 组（削波 / 峰值 / 直流偏移 / 静音比例 / 声道）；`AudioFeatures` 新增 `clipping_ratio` /
  `peak_dbfs` / `dc_offset` / `silence_ratio`；速写「噪声感明显」→「频谱平坦」；
  测试 440（删 test_noise_form 13 项、加 test_physical 15 项）；`频谱` / `信号` 不进质地标签。
- **已完成（2.35.0）**：物理层语料校准——`corpus_audit.py` 增加 `overall.physical` 与逐首
  `clipping_ratio` / `peak_dbfs` / `dc_offset` / `silence_ratio`；293 首真实曲目
  （`data/corpus/audit_physical.json`）上校准四张档位表：谱峰密度 30/60/120、音级分散
  0.92/0.97/0.99、安静帧平坦度 0.30/0.50、削波 0.005%/0.05%；`谐波性` 档位与峰值 / 直流 / 静音
  保持（与坐标锚点绑定或分布已合理）；测试 441。
- **已完成（2.36.0）**：新增 **跟播播放器** `lib/tools/player.html`（单文件、零依赖）——载入音频 +
  分段 JSON 后自绘播放器，播放/拖动进度时下方「当前段落」自动切换（KPI、音色、标签、
  描述特征、音频特征、原始 JSON），点段落地图色块跳转；支持分段文档 / 单曲报告 / compact 的
  lean·mini 档；空格与末段之外给出提示。纯逻辑在 `#core`（`PlayerCore`）；
  新增 `dev/player_smoke.js`（78 项）并接入 `run_checks.py`（第四层 → 第五层，`--only` 支持 player）；
  examples/README 第 8 节、README「跟播播放器：player.html」、dev/README、HANDOFF 同步。
- **已完成（2.37.0）**：新增根目录 **桌面 GUI `gui.py`**（PyQt5，可选；核心仍纯标准库）。六个标签页覆盖
  `main.py` 全部参数、`--struct` 草稿与 `--whole`/`--strict-sections`、`--similar`、`library.py`、
  `sections_gen.py`、`auto_sections.py`、`compact_json.py`、`tag_audit.py`、`corpus_audit.py`、
  `make_demo_audio.py`，并用本地临时 HTTP 服务从 GUI 直接打开 viewer / player（带当前报告/音频）/ editor。
  后台线程跑子进程、输出实时上图（不用 QProcess：本机环境里 QProcess 拿不到子进程输出）。
  `player.html` 增加 URL 参数（`?audio=&report=`）。新增 `dev/gui_smoke.py`（66 项，offscreen）并接入
  `run_checks.py` 第六层 `gui`（缺少 PyQt5 记 SKIP）；README / dev/README / API.md 基线同步；
  测试数不变（441），版本 2.37.0。
- **已完成（2.38.0）**：GUI 改为**流水线主入口**——默认「流水线」标签页按 5 步前进
  （1 选音频 → 2 分段草稿[自动分段 / 按乐段生成 / 手写 / 整首不分段] → 3 分析[--struct 或单曲 --json] →
  4 查看结果[查看器 / 播放器 / 编辑器 / 输出文件夹] → 5 提纯导出[compact_json]），前一步结果自动带入下一步；
  原来的六个功能页整体收进顶层第二标签页「工具箱（全部命令）」。`dev/gui_smoke.py` 扩到 105 项
  （流水线端到端：分段分析→自动进入查看→提纯、单曲 stdout JSON 落盘、sections_gen 草稿回填）；
  README「桌面 GUI」小节按流水线重写；版本 2.38.0；测试数 441 不变。
- **已完成（2.39.0）**：GUI 流水线的**中间产物不落盘**——草稿（auto_sections / sections_gen 的输出、
  给 --struct 的草稿）与未指定输出路径时的报告 JSON 全程留在内存；报告在内存时查看器 / 播放器经预览服务
  直接读内存字节；第 5 步才主动导出 / 提纯。为此给 CLI 补了管道模式：`main.py --struct -`（stdin 读草稿）
  与 `--out -`（JSON→stdout，摘要走 stderr）、`auto_sections --out -`、`compact_json - --out …`；
  `ProcessRunner` 改为 stdout / stderr 分开读取（回调拿到干净的 stdout）。`dev/gui_smoke.py` 扩到 122 项
  （内存 JSON 无文件、内存预览路由、直接从内存提纯不先导出、导出、两类草稿 stdout 回填不留文件）；
  unittest 441 → 446（CLI stdin/stdout 2、auto_sections `--out -` 1、compact_json stdin/stdout 2）；
  版本 2.39.0。
- **已完成（2.39.1）**：修流水线在**内存报告**下点「下一步：提纯 / 导出」被误判「还没有结果」的 bug
  （`_pipe_next` 的步骤 4 判断从只看 `pipe_result` 改为 `pipe_result or pipe_report_text`）；
  `dev/gui_smoke.py` 加 1 项回归（内存结果从步骤 4 进入步骤 5）→ 123 项；版本 2.39.1。
- **已完成（2.40.0）**：流水线步骤 4「查看结果」的文本框改为**直接显示整份报告 JSON**（此前只有
  「报告已生成并保存在内存中…」一句话，旁边「保存输出…」存下来也只有这句话）；保存按钮改名「保存 JSON…」、
  默认文件名 `报告.json`；报告来自文件时也把文件内容读进文本框，单曲模式同样展示 JSON。
  `dev/gui_smoke.py` 加 3 项断言（文本框可解析完整 JSON、与内存报告一致、单曲模式同为 JSON）→ 123 → 126 项；
  版本 2.40.0。
- **已完成（2.41.0）**：重做「谐波性」——不再由谱平坦度反推，改为每帧「谱峰功率占比」
  （`audio_features._peak_power_share`：高于帧中位幅度 3 倍的局部极大功率 / 20~2000 Hz 总功率，帧平均）。
  新 `AudioFeatures.harmonicity` / `audio["harmonicity"]`（audio 49 键）；`音色·谐波性` 档位
  0.34/0.40/0.45/0.50（谐波稀疏/偏少/适中/清晰/丰富），坐标锚点 `AXIS_POINTS["谐波性"] =
  (0.31, 0.40, 0.445, 0.485, 0.54)`（293 首语料 `data/corpus/audit_harmonicity.json` 的 p1/p25/p50/p75/p95）；
  `test.mp3` 片段 0.49~0.52 → 坐标 0.79~0.89（旧 0.27 是平坦度反推造成的误读）。谱平坦度移入
  `频谱·频谱平坦度`（`FLATNESS_BANDS` 旧阈值 0.08/0.20/0.35/0.50，取值改为 频谱集中/较集中/偏平/平坦/很平）；
  音色速写低谐波性写「谐波结构弱」。指纹仅「谐波性」维度换算法：293 首上同/跨 stratum 音色相似度
  p50 0.827 / p90 0.893、≥0.90 命中 16.2% / 8.1%；库模式音色默认阈值 **0.90 → 0.89**
  （0.89 约 32 簇、最大 36；0.90 约 38 簇、最大 25），情绪阈值 0.93 不变。
  unittest 446 → 448（谐波性档位与特征测试）；GUI 冒烟 126 项不变；版本 2.41.0。
- **已完成（2.41.1）**：`viewer.html` 歌曲地图时间标尺修正——原来 `.ticks` 用五等分 grid + 文本左对齐，
  7:37 / 15:14 / 22:51 实际落在 20% / 40% / 60% 处，与地图按时间比例的色块对不上；改为绝对定位在
  0 / 25% / 50% / 75% / 100%（中间居中、首尾贴边），`dev/viewer_smoke.js` 增加一条静态断言；
  版本 2.41.1，unittest 448 / GUI 126 不变。
- **已完成（2.42.0）**：`auto_sections.py` 草稿每段自动附 `bpm` / `key` 元数据——边界定稿后逐段用
  `features_from_source(src, start=…, end=…, full=True)` 取自动 BPM 与调性
  （与 `--struct` 省略元数据时同源），写入草稿行尾 `, bpm=…, key=…` 与 `--json` 的 `sections[]`
  （`attach_metadata`）；静音段不写。`--struct` 解析后按段内手动覆盖生效
  （`tempo_source/key_source=manual`）。改边界后需重跑或同步改元数据。
  `test_auto_sections` 23 → 24（草稿元数据断言 + round-trip manual 断言 + 静音不写元数据）；
  unittest 448 → 449；examples 19 检查带上 `bpm=`/`key=`；版本 2.42.0。
- **已完成（2.43.0）**：`sections_editor.html` 右侧面板底部加入 **BPM 敲击分析**：点击大按钮或按 `T`
  跟着节拍敲击；最近 12 次敲击 / 最近 8 个有效间隔（0.15~3.0s = 20~400 BPM），中位数后取 ±20% 间隔均值，
  停顿 >3s 自动重开；显示 BPM（1 位小数）与已敲次数；「填入 bpm」写上方输入框、「写入选中段」改当前选中段、
  「重置」清空。`SectionsCore.tapBpm(times)` 纯函数，UI 忽略按住重复与 <0.15s 误触；`Space` 仍是播放/暂停。
  `dev/sections_editor_smoke.js` 93 → 104（静态 id 3 + tapBpm 8）；unittest 449 / examples 34 / GUI 126 不变；
  版本 2.43.0。
- **已完成（2.44.0）**：`sections_editor.html` 上下联动——① 下方列表双击段落：暂停时播放指针跳到段首
  （播放中无效）；② 上方时间轴/播放区单击：暂停时播放指针跳到点击处（播放中不跳转；仍可选中段落/拖选/拖边界）；
  ③ **Ctrl+点击**段落（时间轴或列表行）：选中并滚动/聚焦下方列表对应行（`tr` 增加 `tabindex="-1"` 与
  `:focus` 描边），右侧表单同步回填，不改变播放位置。新增 `seekIfPaused` / `locateSectionInList`；
  `dev/sections_editor_smoke.js` 104 → 107（3 条静态断言：列表双击、Ctrl 定位、仅暂停可跳转）；
  unittest 449 / examples 34 / GUI 126 不变；版本 2.44.0。
- **已完成（2.45.0）**：`sections_editor.html` 三项增强——① 工具条新增「吸附到播放指针」复选框：
  `snapContext` 在勾选且已载入音频时把播放头 `audio.currentTime` 加入磁吸 edges（同 10px 阈值，与网格/段落边界取最近）；
  ② 全局撤销/重做：顶部「↶ 撤销」「↷ 重做」+ `Ctrl+Z` / `Ctrl+Y` / `Ctrl+Shift+Z`；快照式历史覆盖添加/编辑/删除/合并/
  Alt 拖动整段/拖边界/写入 BPM；撤销重做后列表滚动并聚焦受影响行、右侧表单回填；若为时长边界编辑，播放区选中该段
  且播放指针移到段首（仅改名称/bpm/key 时播放指针不动）；换草稿/新建清空历史；输入框内 Ctrl+Z 仍为文本撤销。
  ③ `Shift+滚轮` 平移单步由视野的 50% 调小到 5%。`dev/sections_editor_smoke.js` 107 → 113（新增 3 个静态 id 与
  3 条静态断言）；浏览器实测：吸附播放指针 25.10→25.00、编辑段 2 尾部 36→30 后撤销恢复 36/焦点行 1/指针 12.50、
  重做回 30、仅改 BPM 撤销指针不变、删除段 3 撤销恢复行/指针 36.00。版本 2.45.0；unittest 449 / examples 34 / GUI 126 不变。
- **已完成（2.46.0）**：`sections_editor.html` 播放条当前时间改为可编辑输入框（`#time-current.time-input`）——
  点击聚焦自动全选，输入 `12.5` / `0:12.5` / `1:02:03` 后回车或失焦跳转（截到 0~时长）；格式错误恢复原值并提示
  （`form-error`）；`Esc` 取消编辑；播放中聚焦时 `timeupdate` 不覆盖正在输入的内容，回车提交后继续播放；
  `timeupdate` / `movePlayhead` 改走 `setTimeDisplay`（非聚焦时才刷新显示）。
  `dev/sections_editor_smoke.js` 113 → 114（1 条静态断言）；浏览器实测：回车 `0:20.00`→20 秒、失焦 `30`→30 秒、
  非法值恢复原值并提示、播放中聚焦输入 `0:05.00` 不被刷新覆盖且回车跳到 5 秒继续播放。版本 2.46.0；
  unittest 449 / examples 34 / GUI 126 不变。
- **已完成（2.46.1）**：`sections_editor.html` 时间网格线视觉微调——线宽 1 → 1.5px、白色 .07 → .16 不透明，
  并把绘制顺序从波形之前挪到波形之后、段落半透明色块与标签之前，避免被波形/色块盖住；
  `dev/sections_editor_smoke.js` 114 → 115（1 条静态断言）；浏览器截图确认网格清晰可见。
  版本 2.46.1；unittest 449 / examples 34 / GUI 126 不变。
- **已完成（2.47.0）**：`auto_sections.py` 支持**加工半成品草稿**——新增 `--draft PATH`（`-` 读标准输入）：
  保留原有标题、时间区间原文与已写的 `bpm` / `key`，只对缺失字段按该段音频补自动检测值；
  默认输出写回草稿本身，`--out -` 可接 stdout；`--json` 在 `mode="refine"` 下给 `sections[].added` /
  `skipped`。新 API：`load_draft` / `parse_draft` / `fill_draft_metadata` / `render_refined_text` /
  `build_refined_document`。GUI：工具箱 auto_sections 页加「已有草稿」；流水线第 2 步加「补全已有草稿」
  （`--draft -` 经 stdin、结果从 stdout 回填草稿框，不落盘）；`build_auto_sections_args` 加 `draft`。
  测试：`test_auto_sections` +9 → unittest 458；examples +1（35-auto-refine）→ 35；GUI 冒烟 126 → 131；
  版本 2.47.0。
- **已完成（2.48.0）**：高精度版自动分段 `lib/tools/auto_sections_high_precision.py` 入库（原项目根目录的
  精细加强版）——边界时间精修 / 重复段落一致性 / 稳定 bpm·key 继承三项默认开启并各有 `--no-*` 关闭开关，
  输出头与 JSON 标明高精度版；`--draft` 补全草稿与标准版共用 `auto_sections.run_draft_mode`
  （保留标签、区间原文与已有元数据，只补缺失字段；`--draft` 模式下 JSON `tool="auto_sections_high_precision"`）。
  GUI：`build_auto_sections_args` 加 `high_precision` 与三个 `no_*` 参数；工具箱 auto_sections 页加「工具版本」
  与三个关闭开关；流水线第 2 步自动分段 / 补全已有草稿共用版本下拉。
  测试：`test_auto_sections` +4 → unittest 462；examples +2（36-auto-hp / 37-auto-hp-refine）→ 37；
  GUI 冒烟 131 → 140；版本 2.48.0。
- **已完成（2.48.1）**：修复 `sections_editor.html` 列表双击不跳播放指针——普通单击走
  `selectIndex(index, true)`，新增 `markSelectedRow()` 原地切换行的 `.sel` 状态，不再重建
  `rowsBody.innerHTML`（原来第一击就替换 `<tr>`，浏览器不会在同一行触发 `dblclick`）；
  Ctrl+点击仍走定位并聚焦；`dev/sections_editor_smoke.js` 115 → 116（1 条静态回归断言），
  浏览器实测双击第 2 / 3 段播放指针跳到 0:12 / 0:32；版本 2.48.1。
- **已完成（2.49.0）**：代码注释与界面标签清理 + 集中帮助接口 `lib/mood/help.py`：
  - 全部 Python 源文件的模块/函数 docstring 与内联注释改为短技术说明，移除叙述、对话与重复强调；
  - GUI 输入框占位、复选框、分组标题缩短为核心名词/参数名；帮助按钮可浏览 help 主题，主要分组带 tooltip；
  - HTML 工具提示文案精简；
  - CLI 新增 `--list-help-topics` / `--help-topic TOPIC`；新 API：`help.topics/get/text/render/render_topics`；
  - 测试：`test_cli` +3 → unittest 465；GUI 冒烟 +2 → 142；版本 2.49.0。
- **已完成（2.49.1）**：GUI 帮助窗口改为左右布局（左主题目录 `QListWidget` + 右正文
  `QPlainTextEdit`，`QSplitter` 分隔）；测试数不变；版本 2.49.1。
- **已完成（2.50.0）**：报告结构清理——移除 `MoodReport.stats`（歌词时代字段），
  移除语种标签（`LANGUAGE_WEIGHT` / `language` 参数 / `tag_groups.language`）；
  `report.py`、`compact_json.py`、`viewer.html`、`dev/viewer_smoke.js` 与测试同步；版本 2.50.0。
- **已完成（2.50.1）**：段落报告的 `tag_groups` 不再输出空 `scene` 键（`emotion.tag_groups(tags, scope=...)`），
  整曲 / `finalReport` / `wholeReport` 仍含 `emotion` + `scene`；版本 2.50.1。
- **已完成（2.50.2）**：GUI 去除全部“不落盘”文案，复选框补充命令行参数中文说明；版本 2.50.2。
- **已完成（2.51.0）**：从分叉版还原语料审计性能优化——新增 `audit_runner.py` / `audit_worker.py`，
  `corpus_audit.py` 支持 `--jobs` / `--cache`，匹配评分矩阵复用 + token 预筛；测试 +2 → 468；
  版本 2.51.0。
- **已完成（2.52.0）**：恢复 `netease.py` 并新增 `netease_playlist.py`（批量 song_id 解析 +
  外链下载）；扩充歌单增加网易云 ID 列；测试 468 → 497；版本 2.52.0。
- **已完成（2.53.0）**：两个 `auto_sections` 脚本增加 `--no-bpm` / `--no-key` 元数据开关；
  GUI 流水线第 2 步与工具箱 auto_sections 页新增「补充 BPM」「算法补充 key」复选框（默认勾选）；
  `--draft` 模式遵守开关并保留已有字段；测试 497 → 503，GUI 142 → 144；版本 2.53.0。
- **已完成（2.54.0）**：用 313 首语料频谱质心 p5/p25/p75/p95 临时校准描述层亮度：
  `BRIGHTNESS_BANDS` 改为 475/565/705/785 Hz，`AXIS_POINTS["明亮度"]` 改为
  250/475/565/705/785/950 Hz；`音色偏暗` 触发比例 72.5% → 24.9%，均衡约 50%。
  本次不改 `CENTROID_RANGE`（valence/arousal 留待深化训练）；测试 503 → 505；版本 2.54.0。
- **已完成（2.55.0）**：新增 `lib/tools/dev/mtg_jamendo.py`（MTG-Jamendo 标签均衡选集 + 公开 Jamendo
  CC 音频下载）：自动拉取 mood/theme 元数据与大文件 CDN 回退、`--per-tag` 轮转均衡、`--max-per-artist`
  限制、`--select-only` 预览、`--limit` 试跑、manifest 记录许可/来源/状态；测试 505 → 511；版本 2.55.0。
- **已完成（2.56.0）**：`mtg_jamendo.py` 增加实时进度条（每首刷新百分比、计数、已用/剩余时间、当前曲目）
  与 `download.log` 日志（`--log` 可改路径，`--log -` 关闭；记录选择、下载/跳过/重试/失败及中断）；
  断点续跑按 `[track_id].mp3` 后缀识别已存在文件，残留 `.part` 会重新下载；`--dir` 指定音频目录；
  测试 511 → 514；版本 2.56.0。
- **已完成（2.57.0）**：`mtg_jamendo.py` 增加 `--balance-mode proportional|uniform`：
  默认 proportional（目标 1500、每标签最低 20、最高 100、歌手≤3），当前选集 1500 首 / 59 标签全部达标
  （配额 20~40、709 位歌手）；保留 uniform 等量模式；新增 `build_tag_quotas` 与测试，unittest 514 → 515；版本 2.57.0。
- **已完成（2.57.1）**：核对更新后的 MTG-Jamendo 元数据（18,486 首 / 59 标签 / raw.meta 56,552 行），
  修正 `audio_licenses.txt` 中 `Available under License Art Libre` 的解析；重新生成 1500 首 manifest
  （59 标签配额 20~40 全部达标，6 首缺失许可已补齐）；测试 515 → 516；版本 2.57.1。
- **已完成（2.58.0）**：`mtg_jamendo.py` 支持 `--workers N` 多线程下载（默认 4）：
  有界提交（最多 workers×2 个待办任务）、主线程统一更新 manifest/进度/日志、线程安全日志写入；
  每任务保留重试、跳过已存在文件与断点续跑；测试新增下载任务重试/失败 2 项，unittest 516 → 518；版本 2.58.0。
- **已完成（2.59.0）**：新增 `mtg_jamendo_repair.py`，按同标签未使用候选替换 `manifest.csv` 中失败曲目：
  保留成功曲目，`--dry-run` 报告缺口/候选数，多轮下载失败候选会继续换下一首，更新 manifest 并写 `repair.log`；
  测试新增修复计划/候选筛选 2 项，unittest 518 → 520；版本 2.59.0。
- **已完成（2.59.1）**：`mtg_jamendo_repair.py` 增加实时修复进度（成功/初始缺口、候选失败、剩余缺口、
  当前轮次、已用/预计剩余、最近处理曲目）；候选失败时终端提示；测试 +1 → 521；版本 2.59.1。
- **已完成（2.60.0）**：`mtg_jamendo.py` 支持完整 `raw_30s_cleantags_50artists.tsv` 多标签元数据
  （修正每行额外 tab 标签列解析，`--metadata full`、`--tag-prefix`、`--min-tags`）；
  生成多标签 mood/theme 选集 1501 首、59 标签覆盖、平均 2.45 标签/首，343 首与已下载 1495 首重合；
  测试 +1 → 522；版本 2.60.0。
- **已完成（2.61.0）**：`mtg_jamendo_repair.py` 支持完整多标签 manifest 补位（`--metadata full`、
  `--tag-prefix`、`--min-tags`），候选仍要求至少 2 个 mood/theme 标签；多标签下载结果
  1501 首中 1232 成功（62 下载 + 1170 已存在）、269 失败且全为 404；版本 2.61.0。
- **已完成（2.62.0）**：新增 `train_labels.py`：
  - 按歌手分组划分 train/val/test，同一歌手只进入一个 split；生成单标签/多标签分类清单与 `artist_splits.csv`；
  - 当前清单：单标签 1495、多标签 1483、唯一曲目 2609、865 位歌手；59 标签在 train/val/test 全部覆盖；
  - 特征提取带 JSONL 断点缓存和多进程（受限环境自动回退串行），默认前 60 秒特征，支持 `--full`；
  - 顺序训练：单标签 softmax → 多标签 sigmoid（单标签权重初始化），纯 Python CPU，保存模型/阈值/指标；
  - 测试新增 `tests/test_train_labels.py` 3 项，unittest 522 → 525；版本 2.62.0。
- **已完成（2.63.0）**：新增 `mtg_audit.py`：
  - 阶段 0 生成 `master.csv`（2632 选中 / 2609 成功 / 23 失败 / 369 重叠）与 MD5 重复、时长、许可统计；
  - 阶段 1 对 2609 首做 60 秒分布审计，输出 `audit_60s.json`、`audit_60s_report.txt`，按单标签/多标签分组并对照旧 313/303 首审计基线；
  - 测试新增 `tests/test_mtg_audit.py` 2 项，unittest 525 → 527；版本 2.63.0。
- **已完成（2.64.0）**：新增 `mtg_stage2.py`：
  - 同 tag/跨 tag 配对 AUC：MTG 音色等权 0.5373（旧 313 为 0.5734）、情绪二维 0.5101（旧 0.5107）；
  - 库模式 0.85/0.90/0.93/0.95 门槛复现：音色 0.90/0.93 的簇粒度与旧语料接近，情绪 0.93 在 MTG 上明显更粗；
  - 各门槛的标签 Jaccard 提升均很小（音色最大约 0.013，情绪约 0.003）；
  - 测试新增 `tests/test_mtg_stage2.py` 3 项，unittest 527 → 530；版本 2.64.0。
- **已完成（2.65.0）**：新增 `mtg_stage3.py`：
  - 抽样 36 首（短曲/长曲/多标签交叉/标签分层），逐首运行自动分段 + `--whole`；
  - 按效价 0.30、唤醒 0.18、能量 0.10 统计三轴通过率，对照旧 14/20；
  - 实测 36 首完成、通过 23/36（63.9%）；唤醒 36/36、能量 36/36，失败全部在效价；
    长曲 >600s 仅 2/6；逐曲结果可断点续跑；测试新增 `tests/test_mtg_stage3.py` 2 项，unittest 530 → 532；版本 2.65.0。
- **已完成（2.66.0）**：新增 `mtg_stage4.py`：
  - 冻结 5 项前提（4/5 命中）的史诗感规则，在整首特征上做外部验证；
  - 单标签 epic 4/29（13.8%）、非 epic 15.0%、响亮非史诗 18.1%、AUC 0.5406；旧 S7 参考 3/14（21.4%）；
  - 多标签 epic 23/120（19.2%）、非 epic 15.9%、AUC 0.5115；规则没有显示有效区分力；
  - 测试新增 `tests/test_mtg_stage4.py` 2 项，unittest 532 → 534；版本 2.66.0。
- **已完成（2.67.0）**：新增 `mtg_baseline.py`：用当前引擎重审旧 313/303 首（60 秒与整首），输出旧基线、同引擎重构基线与逐曲差值；测试新增 `tests/test_mtg_baseline.py` 1 项，unittest 534 → 535；版本 2.67.0。
  - 同引擎重审发现：旧 artifact 与当前整首重审的能量/走向逐曲平均绝对差为 0，但动态范围平均差 6.23 dB（旧动态定义/版本差异）；同引擎旧 313 60 秒动态窄/中/宽为 38.98%/37.06%/23.96%，MTG 60 秒为 49.6%/31.5%/18.9%，漂移远小于阶段 1 对照旧 artifact 时的表观差异。
- **进行中（2.68.0，3.0.0 器乐识别阶段 0~2）**：新增 `lib/instruments/features.py`、`openmic_data.py`、`openmic_features.py`：
  - OpenMIC 主表 20,000 段；官方 train/test 14915/5085，按 artist 抽 val 2242，train/val 无 artist 重叠（官方 test 与 train 有 1 位 artist 重叠，已记录）；
  - 稀疏标注口径：relevance>=0.5 正例、<0.5 已观察负例、未出现=未观察；
  - 10 秒窗口特征：30 项基础声学量 + 12 维 chroma；2 段冒烟成功；全量 20k 提取需手动执行；
  - 测试新增 2 项，unittest 535 → 537；版本 2.68.0；3.0.0 正式发布仍待模型/推理入口集成。
- **已完成（2.69.0，器乐识别阶段 3）**：新增 `lib/instruments/model.py`、`lib/tools/dev/train_instruments.py`：
  - OpenMIC 特征缓存确认 20000/20000 成功、42 维、每段 1 个 10 秒窗口；
  - 20 类 masked BCE 多标签 MLP（隐藏 32），每类独立 sigmoid，按 val 校准阈值，test 冻结；
  - val micro-F1 0.7220 / macro-F1 0.6979 / mAP 0.6791；test micro-F1 0.7004 / macro-F1 0.6772 / mAP 0.6706；
  - 模型可输出多器乐组合，但低阈值类别存在较多组合误报，阶段 4 需做置信度/top-k/组合门槛与报告集成；
  - 测试新增 3 项，unittest 537 → 540；版本 2.69.0；3.0.0 仍未正式发布。
- **已完成（2.70.0，器乐识别阶段 4）**：新增 `lib/instruments/inference.py`，接入 CLI/GUI/viewer：
  - `--instruments` 默认关闭；10 秒滑窗，mean/max 聚合，min-confidence 0.5、top-k 5 默认保守组合；
  - 报告 JSON 新增可选 `instruments` 字段；文本/Markdown/viewer 显示器乐行；
  - GUI 单曲页和流水线分析页增加器乐识别复选框；
  - 测试新增 1 项，unittest 540 → 541；版本 2.70.0。
- **已完成（2.71.0）**：器乐识别结果改为段落级：
  - `--struct --instruments` 时顶层保留全局 `instruments`，同时在 `analysis[i].report.instruments`
    和 `finalReport.sections[i].instruments` 写入逐段器乐结果；
  - 普通 `--segments` 的每个 segment 也附带 `instruments`；
  - 特征层支持 `start/end` 区间窗口，并复用一次解码的 `source`；
  - 测试新增 1 项，unittest 541 → 542；版本 2.71.0。
- **已完成（2.72.0）**：器乐黑白名单：
  - 新增 `lib/instruments/policy.py`；策略顺序：阈值 → 白名单 → 黑名单 → top-k；黑名单优先；
  - CLI 新增 `--instrument-whitelist`、`--instrument-blacklist`、`--instrument-policy`；GUI 单曲/流水线页加入白/黑名单输入；
  - 被过滤的达标预测保留在 `suppressed`（含 reason），全曲与段落统一生效；
  - 测试新增 `tests/test_instruments_policy.py` 2 项，unittest 542 → 544；版本 2.72.0。
- **已完成（2.73.0）**：GUI 器乐黑白名单输入改为可编辑下拉框（`_InstrumentListCombo`）：
  - 下拉列出 OpenMIC 20 类，选择后追加到逗号分隔名单，重复选择不重复添加；
  - 仍可手动输入逗号分隔名单，带清空按钮和占位提示；
  - 单曲页和流水线分析页同步；GUI 冒烟 144 项通过。
- **已完成（3.0.0 阶段 5：验收与发布）**：
  - 器乐识别全链路验收：OpenMIC 数据治理、42 维特征、20 类 masked BCE 模型、整曲/段落推理、黑白名单、GUI 下拉框；
  - test micro-F1 0.7004 / macro-F1 0.6772 / mAP 0.6706；
  - 版本升至 3.0.0；unittest 544、examples 37、viewer/editor 116/player 78/GUI 144 全量通过；
  - JSON schema 重构和更多器乐数据集扩展按计划留到后续版本；默认情绪分析行为不变。
- **已完成（3.0.1）**：器乐识别界面与命名调整：
  - GUI 黑白名单下拉项显示中文对照（如“钢琴（piano）”），选择后仍写入英文类别名；
  - 报告、viewer、GUI、CLI 帮助和 JSON 输出移除“实验性/experimental”标记；
  - 测试新增 `test_instrument_chinese_labels_complete`，unittest 544 → 545；版本 3.0.1。
- **已完成（3.0.2）**：器乐稳健性审计与描述轴实验：
  - 新增 `lib/tools/dev/instrument_robustness.py`，输出 ECE/Brier、温度缩放、置信度覆盖/拒识曲线；
  - 当前 test ECE 0.0766 / Brier 0.1835，T=1.20 后 ECE 0.0740 / Brier 0.1820；
  - 追加 6 条 `mood.descriptors` 音色轴后 test micro-F1 0.7036 / macro-F1 0.6804 / mAP 0.6781（基线 0.7004 / 0.6772 / 0.6706）；
  - 描述轴仍未替换生产模型；需多随机种子与外部域验证；OpenMIC 10 秒片段无法评估窗口/段落一致性；
  - 测试新增 `test_descriptor_axes_from_vector`，unittest 545 → 546；版本 3.0.2。
- **已完成（3.0.3）**：器乐三项稳健性验证：
  - 多随机种子（42/43/44）描述轴实验：val micro-F1 +0.0038，但 test micro-F1 -0.0020、macro-F1 -0.0018、mAP +0.0005；单次 test 增益不可复现，不升级生产模型；
  - MTG 弱标签外部诊断（120 首、前 60 秒）：弱 micro-F1 0.3587，正例召回 0.6178，弱精确率 0.2527，平均每首预测 4.58 类；FSD50K/Slakh 未本地下载，未执行正式外部 benchmark；
  - 长音频一致性：整曲 vs 窗口级并集 Jaccard 0.5218，窗口级 52.18% 类别未进入整曲 mean 聚合，说明间歇性命中较多；
  - 测试新增 `tests/test_instruments_external.py` 2 项，unittest 546 → 547；版本 3.0.3。
- **已完成（3.1.0）**：器乐窗口支持率与证据不足状态：
  - `analyze_audio` 新增 `min_window_support=0.5`；策略顺序为阈值→白名单/黑名单→窗口支持率→top-k；
  - 超过概率阈值但窗口支持率不足的类别进入 `uncertain`，结果增加 `status`（ok/uncertain/no_strong_match/filtered）；
  - CLI 新增 `--instrument-min-window-support`；GUI 单曲/流水线新增支持率控件；报告/viewer 显示候选与状态；
  - MTG 同一批 120 首：支持率门槛使弱 micro-F1 0.3587→0.3525、平均预测 4.58→4.51，改善很小，说明外部误报多为跨窗口稳定出现；
  - 新增 `tests/test_instruments_stability.py` 2 项，unittest 547 → 549；版本 3.1.0。
- **已完成（3.1.1）**：置信度/窗口支持率多档位扫描：
  - 新增 `instrument_gating_sweep.py` 与窗口概率缓存；
  - OpenMIC test：`min_confidence=0.4` 时 micro-F1 0.7034（0.5 时为 0.6984）；
  - MTG 弱标签：固定 `min_confidence=0.5` 时支持率 0.3→0.9，弱 F1 0.359→0.366、平均预测 4.58→3.17；`min_confidence` 0.5→0.8 时弱 F1 0.353→0.402，但 OpenMIC micro-F1 降至 0.508；
  - 无单一门槛同时保住域内与外部指标，默认保持 0.5/0.5；需要正式外部 benchmark 后校准；
  - 测试新增 `_predictions` 1 项，unittest 549 → 550；版本 3.1.1。
- **已完成（3.1.2）**：FSD50K / Slakh2100 目标类外部评估清单生成器：
  - 新增 `lib/tools/dev/instrument_external_subset.py`；支持 FSD50K eval.csv 与 Slakh metadata.yaml 目录；
  - canonical 目标类别清单见 `data/open_datasets/instrument_external/target_classes.json`：当前 20 类 + 扩展候选；
  - 只生成 manifest，不自动下载音频；当前环境无法访问 Zenodo/HuggingFace，metadata 需用户手动下载后运行；
  - 测试新增 `tests/test_instruments_external_subset.py` 2 项，unittest 550 → 552；版本 3.1.2。
- **已完成（3.1.3）**：外部评估选集增加上限，避免全量下载：
  - FSD50K 默认最多 1000 clips、每类 100；Slakh 默认最多 20 首；
  - 按目标类轮转抽样，manifest 输出选中样本；summary 给出 available 与 estimated_download_gb；
  - 估算：FSD50K 1000 clips ≈0.84GB；Slakh 20 tracks ≈1.0GB；合计约 1.8GB，控制在 2GB 内；
  - 测试新增 `select_balanced` 1 项，unittest 552 → 553；版本 3.1.3。
- **已完成（3.1.4）**：外部样本量按质量优先调整：
  - FSD50K 默认上限 1000 → **1500 clips**，每类 100；Slakh 默认保持 20 tracks；
  - 估算：FSD1500 ≈1.29GB，Slakh20 ≈1.0GB，合计 ≈2.3GB；严格≤2GB 时 FSD1500+Slakh10~15 约 1.8–2.0GB；本地预留 3–4GB 临时空间；
  - 无新增测试，unittest 553；版本 3.1.4。
- **已完成（3.1.5）**：Slakh 下载清单策略调整：
  - 默认只取 `mix + MIDI + metadata`，不下载 stems；需要分轨时显式 `--slakh-include-stems`；
  - 默认 Slakh 曲目上限 20 → **40 首**；估算 mix+MIDI 约 15MB/首，40 首约 0.59GB；
  - manifest 增加 `download_scope`、`midi_expected_dir`、`stems_expected_dir`；
  - `--slakh-mb-per-track` / `--slakh-stems-mb-per-track` 可调体积估算；
  - 测试更新 Slakh scope 断言，unittest 553；版本 3.1.5。
- **已完成（3.1.6）**：外部样本下载器：
  - 新增 `instrument_external_download.py`；文件之间顺序下载，单文件 Range 分块多线程（默认 4 线程）；
  - 进度显示百分比/字节/速度，支持分块断点续传、Range 不可用时自动回退单线程流式下载；
  - 支持 `--manifest` + `--url-template` 或带 `url`/`path` 列的 tasks CSV；输出目录受限安全检查；
  - 本地支持 Range 的测试服务器验证多线程合并成功；无网络下载实际数据；
  - 测试新增 `tests/test_instruments_external_download.py` 3 项，unittest 553 → 555；版本 3.1.6。
- **已完成（3.1.7）**：Range 不可用时下载回退策略：
  - Range 可用：文件顺序、单文件分块多线程；
  - Range 不可用：自动收集并切换多文件多线程（`--file-workers`，默认 4），单文件内流式；
  - 本地无 Range 测试服务器验证 2 文件并发回退成功；有 Range 测试保持多线程合并成功；
  - 未执行真实网络下载；版本 3.1.7。
- **已完成（3.1.8）**：外部下载命令改用合法镜像 `https://hf-mirror.com/`：
  - FSD50K 标签：`hf-mirror.com/datasets/Fhrozen/FSD50k/resolve/main/labels/eval.csv`；
  - FSD50K 音频模板：`.../clips/eval/{item_id}.wav`；
  - Slakh 音频模板：`hf-mirror.com/datasets/DreamyWanderer/Slakh2100-FLAC-Redux-Reduced/resolve/main/data/{audio_expected_path}`；
  - 镜像目录/文件名可能变化，执行前需核对实际文件树；MIDI 在镜像中可能是 `all_src.mid`，与官方 `midi/` 布局不同；
  - 无新增测试，unittest 555；版本 3.1.8。
- **已完成（3.1.9）**：验证 `aifasthub.com` 可下载 FSD50K：
  - `clips/eval/37199.wav` 直链 200，529,278 字节，WAV 44.1kHz/16-bit/单声道；
  - 用 `huggingface_hub` 设置 `HF_ENDPOINT=https://aifasthub.com` 成功下载 FSD50K eval clips；
  - 项目外部下载器对 aifasthub 直链验证 Range 分块、进度显示和成功下载；
  - `labels/eval.csv` 也可通过 aifasthub 直接访问；`10000.wav` 返回 404 是因为不是 eval clip；
  - README FSD50K 命令切换为 aifasthub 主用、hf-mirror 备用；版本 3.1.9。
- **已完成（3.1.10）**：修复下载器“无启动进度”问题：
  - 原因：原实现先把 577 个任务全部 probe 完才开始下载，且 HEAD 慢/被防火墙拦截时没有进度；
  - 改为逐任务探测并立即下载，首个文件立即启动；Range 探测改为优先 GET Range 0-0（20 秒短超时），HEAD 只作后备；
  - 首个文件不支持 Range 时后续任务直接进入多文件多线程回退队列；
  - 用 aifasthub 单文件重新验证：529,278 字节下载成功，进度正常；
  - 无新增测试，unittest 555；版本 3.1.10。
- **已完成（3.2.0）**：FSD50K GitHub Actions 下载工作流：
  - 新增 `.github/workflows/instrument-fsd50k-download.yml`，支持 workflow_dispatch；
  - runner 从 HuggingFace 官方源下载 labels/eval.csv 与目标 clips；
  - 生成 manifest、打包 `fsd50k_selected_clips.tar.gz`，上传短期 artifact（默认保留 7 天）；
  - 修复 FSD50K 标签中下划线归一化（`Electric_guitar` → `electric guitar`）；
  - 当前目录无 `.git`，需用户提交工作流后手动触发；无新增测试，unittest 555；版本 3.2.0。
- **已完成（3.3.0）**：Slakh2100 GitHub Actions 下载工作流：
  - 新增 `.github/workflows/instrument-slakh-download.yml`；
  - 从 HuggingFace/aifasthub 的 `DreamyWanderer/Slakh2100-FLAC-Redux-Reduced` 列出 test tracks；
  - 只下载 mix.flac + all_src.mid，不下载 stems；默认最多 40 首，可指定 track_ids 或 max_tracks=0 全量 test；
  - 打包为 `slakh_selected_mix_midi.tar.gz`，上传 7 天短期 artifact；
  - workflow YAML 校验通过；无新增测试，unittest 555；版本 3.3.0。
- **已完成（3.3.1）**：FSD50K + Slakh 外部 benchmark 评估：
  - 解压 FSD50K 683 个 eval WAV、Slakh 40 tracks（mix + all_src.mid）；
  - 新增 `instrument_external_benchmark.py`；修复 MIDI parser 的 meta 事件后 running status 处理及 MThd 头偏移；
  - FSD50K：683 clips，10 个可评估类别，micro-F1 0.3172 / precision 0.2110 / recall 0.6388 / mean_predicted 3.34；
  - Slakh：40 tracks，micro-F1 0.3822 / precision 0.3680 / recall 0.3976 / mean_predicted 6.73；仅 5 类 support≥20；
  - 结果确认域外误报偏多，模型尚未达到稳健性达标；外部 benchmark v1 固定保留，不用于训练/调阈值；
  - 测试新增 `test_midi_program_parser_after_meta_events`，unittest 555 → 556；版本 3.3.1。
- **已完成（3.3.2）**：外部 benchmark 错误分析：
  - 新增 `instrument_external_error_analysis.py`，输出 FP/FN 类排行、置信度对比、标签审计；
  - FSD50K：FP 集中在 piano 428 / mallet_percussion 369 / accordion 169；TP 平均置信度 0.817 vs FP 0.787；仅覆盖 10 个当前模型类别；
  - Slakh：FP 集中 mallet_percussion 26 / cello 23 / clarinet 17 / violin 17；FN 集中 drums 35 / bass 31 / voice 19 / guitar 15；TP 0.7611 vs FP 0.6217；
  - 测试新增 error analysis 1 项，unittest 556 → 557；版本 3.3.2。
- **已完成（3.3.3）**：外部标签核查与独立校准集准备：
  - 用 mido 交叉校验 40 首 Slakh MIDI program；修正 running status 后 40/40 完全一致；更新 Slakh 基线为 micro-F1 0.3822 / precision 0.3680 / recall 0.3976 / macro-F1 0.2558；
  - FSD50K 高置信误报原始标签多为 Harp/Harmonica/Mallet_percussion 等未覆盖声源；FSD50K 仍只覆盖当前 20 类中的 10 类；
  - 新增 `.github/workflows/instrument-fsd50k-dev-calibration.yml`（默认 300 clips / 每类 30，artifact `fsd50k-dev-calibration`），用于独立校准/验证；
  - `read_fsd50k` 新增 `split="dev"` 与 CLI `--fsd-split dev`；测试新增 FSD split 覆盖；
  - 测试数 558；版本 3.3.3。
- **已完成（3.3.4）**：FSD50K dev 校准与冻结 benchmark 验收：
  - dev 300 clips；拟合温度 T=3.90 与 10 个 FSD 可映射类别阈值；
  - dev micro-F1 0.2896 → 0.3333，precision 0.1860 → 0.2318，recall 0.6536 → 0.5929；
  - 冻结 benchmark 验收未通过：FSD50K micro-F1 0.3172 → 0.3100；Slakh 0.3822 → 0.3182；只有 FSD precision 略升；
  - 结论：dev 校准过拟合/域偏移，不写入生产模型；保留 `calibration_v1.json` 为失败基线；下一步做 dev 交叉验证/阈值收缩或转向特征/训练稳健化；
  - 测试新增 2 项，unittest 558 → 560；版本 3.3.4。
- **已完成（3.4.0）**：训练策略升级实验：
  - `train_instruments.py` 新增 `input_noise` 与 `pos_weight_power` 选项；
  - 新增 `instrument_training_experiments.py`，比较 4 种候选与概率集成，仅使用 OpenMIC val/test + FSD dev，不触碰 benchmark v1；
  - `noise_power`：test micro-F1 0.7076、dev F1 0.2937（baseline 0.7004 / 0.2896），但 dev recall 0.4893 vs 0.6536、dev mAP 0.3021 vs 0.3151；
  - `wide_noise_power`/`noise_only`/`strong_noise` dev F1 0.2777/0.2810/0.2588；集成最好 dev F1 0.2946 但 recall 0.5571，未稳定改善外部域；
  - 结论：不替换生产模型；下一阶段转向特征提取/域适应；
  - 测试新增 1 项，unittest 560 → 561；版本 3.4.0。
- **已完成（3.5.0）**：instrument-features-v2 特征实验：
  - 新增 `features_v2.py`（v1 42 维 + 12 维高采样率频谱特征，共 54 维）；
  - 新增 `openmic_features_v2.py` 断点续跑缓存提取；12 条样本单进程约 9 秒、0 错误；
  - `train_instruments.py` 支持 `--feature-set v2`；
  - 全量 20,000 条提取耗时较长，留给用户手动执行；
  - 当前 v2 不接入生产推理，未训练 v2 模型；
  - 测试新增 1 项，unittest 561 → 562；版本 3.5.0。
- **已完成（3.5.1）**：v2 特征全流程验证：
  - 全量 20,000 条 features-v2 提取完成（0 错误）；
  - v2 模型（54 维）OpenMIC val micro-F1 0.7135 / mAP 0.6676；test micro-F1 0.7011 / mAP 0.6616；
  - 相比 v1：test micro-F1 +0.0007，但 val micro-F1 −0.0085、val mAP −0.0115、test mAP −0.0090；
  - FSD dev v2 F1 0.2809 / precision 0.1814 / recall 0.6214 / mAP 0.3009，均低于 v1 0.2896/0.1860/0.6536/0.3151；
  - 不替换生产模型，benchmark v1 未触碰；达到启动“器乐新思路”的条件；
  - 版本 3.5.1，测试数仍 562。
- **已完成（3.5.2）**：回归测试性能优化：
  - 新增 `dev/run_unittest_parallel.py`，按测试模块并行；`unittest` 395.8s → 130.0s；
  - `examples/run_examples.py` 新增 `--jobs`，按无依赖示例并行（保留 10→23、17→27、14→32/33 依赖），131.1s → 83.8s；
  - `dev/run_checks.py` 新增 `--jobs`（默认最多 4，`--jobs 1` 串行回退），在 4 核机器完整六层 569s → **238s**；
  - 全部 562 项 unittest、37 条示例、viewer/editor/player/GUI 通过，6/6；测试数不变 562；版本 3.5.2。
- **不做段落角色**（已决定用多维度数据呈现替代）。
- 候选方向（建议 2.23.0 起）：
  1. **开放接口 / 自定义情绪规则**：完整评估、差距清单、分期与 ruleset 草案见 `ROADMAP.md`
     （结论：最小闭环 3–4 天、工具链再 1.5–2 周；硬约束是"规则是数据不是代码""同规则同输出"，
     权重定制的定位是领域定制而不是提准——依据 §5.6 的 AUC 结果）；
  2. 标签三层化（`待办事项/标签三层化（物理-感受-构念）.md`）：tier 字段、构念引擎、证据链；
     能量/走向/库模式/动态分档已在 2.10–2.13 校准，构念阈值在设计时再定；
     **它也是"自定义原型"的前置条件**（规则开放的结构级那一步）；
  3. 库模式的可选扩展：索引里同时带两套向量（现在一次只能按 --by 之一聚类）；
     两套向量的权重（目前等权）可在有语料时再校准。
- 已决（2.8.0）：`--whole` 的口径是"只参照、不合并"——`finalReport` 不动，标签各自保留；
  以后若想做"融合结论"，那是另一个功能，别再往 `reconcile` 里塞合并逻辑。

## 5.6 校准核查（2.13.1，未改代码）

- **向量权重**：用 313 首语料的 1866 个同 stratum 对 + 5510 个跨 stratum 对做 AUC。
  等权 **0.571**；随机搜索最优 train 0.639 / test 0.616，但把 明亮度/低频/走向 压到 ≈0；
  约束 [0.5,2.5] 后 test 仍只有 0.613，且三维贴下界。单维 AUC：谐波性 0.60、能量 0.59、
  明亮度 0.55、其余 0.50–0.54。结论：**不采纳**，保持等权——收益弱且会牺牲可解释性；
  指纹的用途是库内相对排序/粗聚类，不是风格分类器。记录在此，避免以后重复调参。
- **MIXED_MARGIN 0.06**：313 首里并列率 **8%**（25/313），合理，保持。
- **对账容差 0.15**：7 首结构差异较大的曲子抽查，6 首坐标差 >0.15（最大 0.295），
  但标签一致 6/7。说明"坐标 false"对前奏/结构差异大的曲子是常态，不是 bug；
  暂不改，等更大样本再定（要改的话候选 0.25）。

## 6. 已知数据与陷阱

- `result3.json` 是当前产物（2.41.0 重跑，88 段；随 2.41.0 谐波性重做，finalReport 指纹 `谐波性`
  从 0.27 → 0.80，质地标签「谐波丰富 · 紧绷 · 偏暗」，约 1.0 MB；段条目带 `fingerprint` 与
  `key_source` 等字段）；`result2.json` 是旧基线，**不要覆盖**。2.14.0 重跑曾与 2.13.1 旧产物逐字段
  对比数值零差异（当时只差 `version` + 新增字段 + 顶层 `source`）；2.41.0 起音色/谐波性数值已按新口径更新。
- `_test.sections.txt` 是从旧产物还原的分段文本，**每段带 bpm**（130 / 112 / 77.1 / 120）。
  不要把所有段写成同一个 bpm——速度占唤醒度 0.34，统一后会抹平唤醒曲线（踩过坑）。
- 复现命令：`python lib/main.py test.mp3 --struct _test.sections.txt --out result3.json`（2–3 分钟）。
- 2.3.0 是 breaking：旧代码若读 `features.build_seconds` / `audio["build_gain_db"]`，
  必须改成 `rise_*`；旧产物不再提供 `build_*`。
- 指纹是**七维等权**，`走向` 的方差比六条坐标大（平铺歌 0~0.15、爬升歌可到 1），
  所以"一首爬升、一首平"会被拉低相似度。要改权重要先有语料，别拍数字。
- 指纹跟着分析窗口走（默认只看前 60 秒）；`--similar` 只给排序，不给"像/不像"的绝对阈值。
- 库模式的并簇门槛 **0.89（音色）/ 0.93（情绪）**：音色门槛在 2.41.0 重算谐波性后用 293 首语料重定
  （0.89 约 32 簇、最大 36；0.90 约 38 簇、最大 25；0.88 约 22 簇、最大 36），情绪 0.93 未变。
  换语料或改音色向量定义要重定。
  LEADER 聚类对路径顺序敏感（扫描前按路径排序），也没有增量索引——改一首歌要整库重扫；
  M3U 写绝对路径，移动文件后歌单会失效。
- `--whole` 只做参照：`finalReport` 与不带 `--whole` 时逐字节一致（有测试盯着）；
  对账容差 0.15 是拍的，且整首参照用 CLI 的 bpm（分段里的手动 bpm 不会传进去）——
  两边速度线索对不上时会有一条提示，别把它当 bug。
- 自动分段只找"变化点"：渐变的转场会漏，密集重复的段落会被多切；段数对 `--min-seconds`
  与 `--threshold` 很敏感。31 分钟的 test.mp3 在默认参数下切成 76 段（人工 88 段），
  耗时约 46 秒；置信度是"高出门槛几个 σ"，不是概率。
- 语料目录现状：`E:\音乐下载\校准样本` 314 个文件（12 个翻唱/误配已移到 `_rejected`，
  21 首修复样本已并入，1 个重名跳过）；`E:\音乐下载\修复样本` 只剩 1 个重复文件；
  完整路径表见 `待办事项/标签三层化（物理-感受-构念）.md` §0.4；
  最终审计匹配 313，缺失 24 行（多为无版权/被替换的旧行），
  1 个未匹配（Schindler's List 标题语言不同），5 个歧义（Barber Adagio 的两个版本、
  Clair de Lune 的两个版本等）。这些不影响分档，需要精确归属时用 `--aliases`。
- 动态有两套数：`dynamic_db`（整曲，1 秒 RMS 宏观）与 `frame_dynamic_db`（段内，帧级）。
  报告里同名「动态」行在两种 scope 下用不同字段与不同词，别把段内值当整曲值比较。
- 语料审计的匹配会列出未匹配文件/缺失语料/歧义，别静默忽略：下载版本与语料不是同一版时
  （换了演奏者/换了曲目），用 `--aliases` 别名表兜底或换文件，不要硬认。
- 303 首语料的审计暴露了质量问题，清单在 `data/corpus/needs_review.csv`：18 首"歌手对不上"
  （含同名不同曲的误配）、3 个文件对不上、13 行没下载到；S11_动态宽广 8 首里 5 首是翻唱，
  **别用它校准动态范围**；4'33" 是静音（能量 0），统计时留意。
- 整首审计（`--full`）的产物是 `data/corpus/audit_full.json`；它和 60 秒版 `audit.json` 的差异
  主要在后段 build（走向）与整曲动态范围，定走向阈值用它。
- 测试里版本号硬编码在 `tests/test_cli.py`、`tests/test_sections.py`、`test_tags.py`（当前 `"3.5.2"`），
  升版本时要一起改。
- **浏览器：别在受限 shell 里拉 Chromium。** 本机只有 Edge（没有 Chrome）。在工作区沙箱下启动
  headless Edge 会死在 crashpad `OpenProcess`（0x5）与 `FATAL mojo platform_channel`，加
  `--single-process --no-sandbox` 也一样——是进程/IPC 被拦，不是缺临时目录。
  要浏览器就用宿主侧的官方插件：工作区 `_agent-browser/bundle`（`@local/agent-browser`）挂了
  `@deepseek-ai/dsh-browser-use` + `chrome-devtools-mcp`，工具名是 `mcp__chrome-devtools-mcp__*`。
  它**只对插件加载之后新建/恢复的会话**生效，已经在跑的会话拿不到；**子代理会话能拿到**
  （2.16.0 的编辑器就是靠子代理做的页面验证）。两个坑：`take_screenshot` 的 `filePath`
  与 `upload_file` 都受 MCP 根目录白名单限制，**项目路径会被拒**——先把文件复制到 `%TEMP%`
  （可写）再上传/写出，截图再从那里拷回工作区。
- `archive/lyrics/` 不参与测试发现；不要从主包 import。
- PowerShell 直接 `Get-Content`/`Set-Content` 读写 UTF-8 会毁文件（曾把 README 弄乱），
  批量改文件用 Python 脚本；PowerShell 也不支持 `<<'PY'` heredoc。

## 6.5 自动分段 → 分析的端到端样例

`test2.mp3`（30 分钟）已经跑通整条链路：

```bash
python lib/tools/auto_sections.py test2.mp3 --out test2.sections.txt --json test2.sections.json
python lib/main.py test2.mp3 --struct test2.sections.txt --whole --out test2.result.json
```

- 自动分段：79 段 / 78 个边界（默认最短 8 秒、1.0σ），最高边界置信 0.94；
- 分析结果：整体「紧张（混入 伤感 / 平静）」，效价 -0.29 / 唤醒 0.35 / 能量 0.46，
  标签分布 紧张 42% · 伤感 29% · 平静 28%；质地「慢 · 噪声性为主 · 偏暗」（2.14 当时口径）；
- `--whole` 对账：全曲单次也是「紧张」，坐标差在 0.1 内，三项 agreement 全 true。

## 7. 常用命令

```bash
python -m unittest discover -s tests -t . -v        # 全量测试（458）
python lib/main.py data/sample_audio/happy_fast.wav      # 单曲文本报告
python lib/main.py data/sample_audio/happy_fast.wav --json
python lib/main.py data/sample_audio --similar          # 音色指纹最近邻
python lib/main.py a.wav b.wav --similar --json          # 相似度文档（默认音色指纹）
python lib/main.py 目录/ --similar --by mood              # 情绪向量相似度（V/A 侧）
python lib/main.py 歌.mp3 --struct 分段.txt --whole        # 全曲参照 + 对账
python lib/main.py 歌.mp3 --key Gm                        # 手动指定调性（覆盖自动判定）
python lib/main.py 歌.mp3 --bpm 96 --key Am               # 速度和调性都给
python lib/tools/sections_gen.py --duration 96 --bpm 128 --bars 4,4,8,8 \
  --key Gm --embed-key                                # 分段文本自带 key=Gm
python lib/main.py data/sample_sections/段落对比.wav \
  --struct data/sample_sections/段落对比.sections.txt --out /tmp/r.json
python lib/tools/library.py data/sample_audio --csv 库.csv --m3u 歌单/   # 库模式（音色）
python lib/tools/library.py data/sample_audio --by mood                   # 库模式（情绪）
python lib/tools/dev/corpus_audit.py --dir 校准样本 --out data/corpus/audit.json  # 语料审计
python lib/tools/auto_sections.py 歌.mp3 --json 草稿.json  # 自动分段草稿（再交给 --struct）
python lib/tools/auto_sections.py 歌.mp3 --min-confidence 0.15 --json 草稿.json  # 弱边界并给更强的邻居
python lib/tools/auto_sections.py 歌.mp3 --draft 草稿.txt --out 补全.txt  # 加工半成品草稿，只补缺失 bpm/key
python lib/tools/auto_sections_high_precision.py 歌.mp3 --json 草稿.json  # 高精度版（边界精修 + 重复一致性 + 稳定元数据）
python lib/tools/dev/tag_audit.py result3.json               # 场景审计
node dev/viewer_smoke.js result3.json              # viewer 冒烟
node dev/sections_editor_smoke.js                   # 编辑器冒烟（116 项，不需要浏览器）
node dev/player_smoke.js result3.json               # 播放器冒烟（78 项，不需要浏览器）
python dev/run_checks.py                            # 六层全跑（单元 → 示例 → 三个浏览器冒烟 + GUI 冒烟）
python examples/run_examples.py                       # 37 个功能示例（同时是整链路冒烟，约 40 秒）
python lib/main.py --version
python gui.py                                       # 桌面 GUI（需要 PyQt5）
python dev/gui_smoke.py                             # GUI 冒烟（144 项，不需要显示器）
```

## 8. 新对话的起手提示（可直接粘贴）

> 接手「音乐mood重构」项目，先读 `HANDOFF.md`、`CHANGELOG.md`、`README.md`。
> 当前 3.3.4（纯音频，562 项测试；能量轴、每段多维数据、音色指纹、库模式、自动分段草稿（标准版 / 高精度版）、
> 情绪向量、全曲参照与对账、动态双刻度、手动 BPM/调性、自动分段置信门槛、半成品草稿加工已完成）。
> 下一步：
> (a) 标签三层化（`待办事项/标签三层化（物理-感受-构念）.md`）：加 tier、构念引擎、证据链；
>     能量/走向/库模式/动态分档已在 2.10–2.13 校准，构念阈值在设计时再定；
> (b) 可选：库模式索引同时带两套向量；两套向量的权重校准（目前等权）。
> 动手前按约定备份到 `backups/mood-snapshot-v3.5.2-<时间>/`，完成后升版本、写 CHANGELOG、
> 跑全量测试与 viewer 冒烟、重新生成 `result3.json`。
> 注意：描述层不得影响 V/A；不要引入歌词路径；不要做段落角色硬规则；
> 音色指纹与情绪向量是两个空间，别合并；`--whole` 只做参照，别把对账做成融合；
> 自动分段只找变化点，不许判段落角色。

## 9. 后续想法（暂缓，待器乐识别完成后启动）

### 人读叙述层 / 语义转义层（narrative layer）

目标：将报告中的物理测量和分档结果（如速度、节拍稳定度、响度、动态、频谱质心、过零率、调性明确度等）转成人类可直接理解的句子，而不是只展示原始数值表。

建议实现（纯代码、可审计，不依赖模型）：

1. 新增 `lib/mood/narrative.py`；
2. 复用现有 `descriptors` 的分档常量，建立字段 → 感知短语映射；
3. 按主题组合摘要：范围/技术来源 → 整体印象 → 音色 → 节奏/律动 → 动态/响度 → 调性 → 限制说明；
4. 输出 `summary`、`claims`、`evidence`、`scope`、`limitations`，保留原始数值和手动/自动来源；
5. 人读摘要作为主视图，原始特征表作为可展开依据；
6. 不通过叙述层输出乐器/流派/构念判断，不使用 LLM 自由发挥，不做新的声学推断。

记录时间：2026-12-21。当前不实现；等器乐识别 3.0.0 工作完成后再进入该更新。

### 结项前重构规范输出报告 JSON（最后时刻收尾）

记录时间：2026-12-22。当前不实现；这是项目结项前最后阶段的事项，应在器乐识别和人读叙述层完成后再做。

- 当前报告 JSON 结构是项目立项时确定的，后续只做过一次局部字段调整，长期没有整体重构；
- 结项前需要统一审查报告 schema：顶层字段、命名、嵌套层级、报告元信息、版本、scope、证据字段和可选扩展；
- 重点处理：
  - `audio` / `audio_features` 与描述层的边界；
  - `emotion` / `scene` / `tags` / `tag_groups` / `fingerprint` / `mood_vector` 的命名和层级一致性；
  - 器乐识别、人读叙述、手动 BPM/调性来源、规则/模型版本如何进入 schema；
  - 可选的 `schema_version` / `report_version`；
  - 向后兼容、废弃字段迁移、viewer/editor/library/工具与测试同步；
  - 避免重复字段和仅为展示而存在的冗余字段；
- 该重构应在最后时刻做，因为新增功能（器乐、叙述层）可能会改变最终字段需求；
- 验收要求：JSON 契约清晰、版本可追溯、现有分析语义不因结构整理而改变、viewer 与工具同步、全量测试和示例通过。

### 报告手动编辑与关联字段联动（结项最终功能内容）

记录时间：2026-12-22。当前不实现；排在报告 schema 重构之后，属于结项时的最后功能内容。

目标：生成的报告不仅能阅读，还允许用户手动调整，并在修改后同步更新所有有关联的数据，避免报告内部出现互相矛盾。

- **可编辑对象**：段落边界/标题、BPM/key、场景标签、人工备注、人工修正的标签/分类；物理测量默认只读，避免把测量值和人工判断混在一起；
- **数据来源标记**：每个字段区分 `measured`（音频测量）、`derived`（派生计算）、`manual`（人工覆盖）和 `stale`（依赖已变更但尚未重算）；
- **依赖关系**：建立报告字段依赖图；
  - 修改段落区间 → 重新计算覆盖时长、段落时长、加权汇总、段落相关向量；
  - 修改段落 BPM/key → 重新计算对应段落的情绪/标签，再更新整曲汇总；
  - 修改标签/场景 → 重新对齐 `tag_groups`、`tags`、`tag_weights` 等派生字段；
  - 只改人工备注 → 不触发统计重算；
- **重算规则**：优先用纯代码确定性重算；音频特征无法在不重新解码的情况下重算时，明确标记为 `stale`，不得悄悄保留旧值；
- **人工覆盖优先级**：人工值可覆盖派生值，必须保留原始值和覆盖原因；撤销覆盖后恢复原值；
- **一致性与校验**：修改后立即校验区间重叠、字段类型、BPM/key 格式、汇总一致性；校验失败不能保存或明确标记无效；
- **持久化与版本**：编辑结果写回带 schema_version 的报告 JSON；保留变更记录/来源，确保可审计、可回滚；
- **UI**：在 viewer/编辑器中提供受控编辑、未保存提示、重算按钮或实时联动；不直接修改原始音频测量表；
- **验收**：任一关联字段修改后相关派生字段同步变化；未关联字段不变；无效修改被拒绝；重新加载后结果一致；现有只读分析报告默认行为可保持。

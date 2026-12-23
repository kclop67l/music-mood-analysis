# 更新日志

版本号从 **1.0.0** 开始记录；此前的内部迭代不计入版本号，也不写入本日志。

## [3.5.2] - 2026-12-23

### 新增（回归测试性能优化）

- 新增 `dev/run_unittest_parallel.py`：
  - 按 `tests/test_*.py` 模块并行；
  - `unittest` 层 395.8s → **130.0s**；
- `examples/run_examples.py` 新增 `--jobs`：
  - 无依赖示例并行，保留 10→23、17→27、14→32/33 依赖链；
  - examples 层 131.1s → **83.8s**；
- `dev/run_checks.py` 新增 `--jobs`（默认最多 4，`--jobs 1` 串行回退）；
- 完整六层回归 569s → **238s**（4 核实测），全部通过：562 unittest、37 examples、viewer/editor/player/GUI，6/6；
- 版本 3.5.2，测试数不变 562。

## [3.5.1] - 2026-12-23

### 新增（features-v2 全流程验证）

- 用户完成 20,000 条 features-v2 特征提取（0 错误）；
- v2 模型训练结果：
  - OpenMIC val micro-F1 0.7135，val mAP 0.6676；
  - test micro-F1 0.7011，test mAP 0.6616；
  - test micro-F1 相对 v1 +0.0007，但 val mAP −0.0115、test mAP −0.0090；
- FSD dev 验证：F1 0.2809，precision 0.1814，recall 0.6214，mAP 0.3009；全部低于 v1；
- 结论：v2 特征不替换生产模型；benchmark v1 未使用；
- 已达到既定启动条件，下一步可启动“器乐新思路”独立分叉实验；
- 版本 3.5.1，测试数 562。

## [3.5.0] - 2026-12-23

### 新增（instrument-features-v2 特征实验）

- 新增 `lib/instruments/features_v2.py`：
  - v1 42 维 + 12 维高采样率（约 11 kHz）频谱特征，共 54 维；
  - 频段 250–1000 / 1000–2500 / 2500–4000 / 4000–Nyquist；
  - 高频质心、85/95% 滚降、高频平坦度、谐波峰值占比、ZCR、谱通量、高频能量占比；
- 新增 `lib/tools/dev/openmic_features_v2.py`：OpenMIC v2 特征缓存，可断点续跑；
- `train_instruments.py` 新增 `--feature-set v2`；
- 12 条样本单进程验证约 9 秒、0 错误；全量 20,000 条留给用户手动提取；
- v2 仍为实验特征，不接入生产推理；
- 测试新增 1 项，unittest 561 → **562**；版本 3.5.0。

## [3.4.0] - 2026-12-23

### 新增（训练策略升级实验）

- `train_instruments.py` 新增：
  - `--input-noise`：训练特征高斯噪声；
  - `--pos-weight-power`：正样本权重幂调节；
- 新增 `instrument_training_experiments.py`：
  - 候选：baseline_like / noise_power / wide_noise_power / strong_noise / noise_only；
  - 评估 OpenMIC val/test + FSD dev，benchmark v1 不参与调参；
- 结果：
  - baseline：test micro-F1 0.7004，dev F1 0.2896，dev mAP 0.3151；
  - noise_power：test micro-F1 0.7076，dev F1 0.2937，但 dev recall 0.4893（baseline 0.6536）、dev mAP 0.3021；
  - wide_noise_power / noise_only / strong_noise dev F1 0.2777 / 0.2810 / 0.2588；
  - 概率集成 best test micro-F1 0.7113，但 dev F1 0.2946、recall 0.5571；
- 结论：训练正则/权重调整未稳定改善外部 dev，**不替换生产模型**；下一阶段转向特征提取/域适应；
- 测试新增训练选项回归 1 项，unittest 560 → **561**；版本 3.4.0。

## [3.3.4] - 2026-12-23

### 新增（FSD50K dev 外部校准与冻结验收）

- 新增 `instrument_external_calibration.py`：
  - 读取 FSD50K dev 校准集 300 clips；
  - 拟合温度缩放 `T=3.90` 与 10 个 FSD 可映射类别阈值；
  - dev baseline micro-F1 0.2896 → calibrated 0.3333；
- 新增 `instrument_external_calibration_eval.py`：
  - 在冻结 benchmark v1 上验收校准；
  - FSD50K micro-F1 0.3172 → 0.3100（−0.0072）；
  - Slakh2100 micro-F1 0.3822 → 0.3182（−0.0640）；
  - 仅 FSD precision 从 0.2110 提升到 0.2267，但 recall 从 0.6388 降至 0.4900；
- 结论：校准 v1 存在 dev 过拟合/域偏移，**不写入生产模型**；保留 `calibration_v1.json` 作为失败基线；
- 测试新增 2 项，unittest 558 → **560**；版本 3.3.4。

## [3.3.3] - 2026-12-23

### 新增（外部标签核查与独立校准集准备）

- Slakh MIDI 标签核查：
  - 与 mido 对照校验 40/40 首曲目；
  - 修复 SMF running status 解析，修正后程序集合与 mido 完全一致；
  - 更新 Slakh benchmark：micro-F1 **0.3822**，precision 0.3680，recall 0.3976，macro-F1 0.2558；
  - support≥20：bass/drums/guitar/piano 均 40，synthesizer 21；
- FSD50K 高置信误报标签核查：
  - 典型原始标签为 Harp、Harmonica、Mallet_percussion 等当前模型未覆盖或相近声源；
  - FSD50K 仅覆盖当前 20 类中的 10 类；
- 独立校准集：
  - 新增 `.github/workflows/instrument-fsd50k-dev-calibration.yml`；
  - `instrument_external_subset.py` 支持 `--fsd-split dev`，默认 300 clips / 每类 30；
  - artifact `fsd50k-dev-calibration` 用于独立校准/验证，不与 benchmark v1 混用；
- 测试 `unittest` 557 → **558**；版本 3.3.3。

## [3.3.2] - 2026-12-23

### 新增（外部 benchmark 错误分析）

- 新增 `instrument_external_error_analysis.py`：
  - 输出 top FP / top FN 类别、最高置信 FP 样例；
  - 比较 TP 与 FP 的平均置信度；
  - 列出 FSD50K mask 未覆盖的当前类别；
  - 输出 `instrument_external_error_analysis.json` / `.txt`；
- 结果：
  - FSD50K FP：piano 428、mallet_percussion 369、accordion 169；TP 置信度 0.817 vs FP 0.787；
  - FSD50K FN：guitar 58、voice 47、trumpet 34；
  - Slakh FP：mallet_percussion 26、cello 23、clarinet 17、violin 17；FN：drums 35、bass 31、voice 19、guitar 15；
  - FSD50K 未覆盖当前类别：banjo、cello、clarinet、flute、mandolin、saxophone、synthesizer、trombone、ukulele、violin；
- 测试新增 `test_error_analysis_ranks_false_positives`，unittest 556 → **557**；版本 3.3.2。

## [3.3.1] - 2026-12-23

### 新增（FSD50K / Slakh 外部 benchmark）

- 新增 `lib/tools/dev/instrument_external_benchmark.py`：
  - FSD50K eval 评估：使用 smeared labels，mask 当前模型可评估的 10 类；
  - Slakh2100 test 评估：从 `all_src.mid` 的 MIDI program 推导器乐集合；
  - 输出每类 support、precision、recall、F1、status counts；
- 结果：
  - FSD50K（683 clips）：micro-F1 0.3172，precision 0.2110，recall 0.6388，mean_predicted 3.34；
  - Slakh（40 tracks，60 秒）：micro-F1 0.3822，precision 0.3680，recall 0.3976，mean_predicted 6.73；
  - Slakh 仅 bass/drums/guitar/piano/synthesizer 达到 support≥20；其他类别不作正式结论；
- 修复 MIDI parser：MThd 头长度偏移、meta/sysex 后 running status 清除；
- 测试新增 `test_midi_program_parser_after_meta_events`，unittest 555 → **556**；版本 3.3.1。

## [3.3.0] - 2026-12-22

### 新增（GitHub Actions 下载 Slakh2100 test 子集）

- 新增 `.github/workflows/instrument-slakh-download.yml`：
  - 手动 `workflow_dispatch`；
  - 从 HuggingFace 或 aifasthub 上 `DreamyWanderer/Slakh2100-FLAC-Redux-Reduced` 的 `data/test` 读取 track 目录；
  - 只下载 `mix.flac + all_src.mid`，不下载 stems；
  - 支持 `max_tracks`（默认 40，0=全部）与可选 `track_ids`；
  - 打包 `slakh_selected_mix_midi.tar.gz` 并上传默认 7 天 artifact；
- workflow YAML 校验通过；无新增测试，unittest 555；版本 3.3.0。

## [3.2.0] - 2026-12-22

### 新增（GitHub Actions 下载 FSD50K 目标子集）

- 新增 `.github/workflows/instrument-fsd50k-download.yml`：
  - 手动 `workflow_dispatch`；
  - runner 从 HuggingFace 官方源下载 FSD50K labels 与目标 clips；
  - 生成目标 manifest，打包 `fsd50k_selected_clips.tar.gz`；
  - 上传短期 artifact（默认保留 7 天），避免长期占用 GitHub 存储；
- 修复 FSD50K 标签归一化：下划线转空格，支持 `Electric_guitar` 等标签；
- 当前目录无 `.git`，工作流需用户提交到 GitHub 仓库后手动触发；
- 无新增测试，unittest 555；版本 3.2.0。

## [3.1.10] - 2026-12-22

### 修复（下载器启动无进度）

- 修复 `instrument_external_download.py` 预扫描全部任务导致“长时间不启动”：
  - 原先先对全部 577 个文件 probe，之后才开始下载；
  - 现改为逐任务探测、Range 可用即立即下载；日志立即显示任务；
  - Range 探测优先 GET `bytes=0-0`（短超时），HEAD 仅作后备；
  - 首个文件不支持 Range 时，后续任务直接进入多文件多线程回退；
- 使用 aifasthub 单文件验证通过：529,278 字节，进度正常；
- 无新增测试，unittest 555；版本 3.1.10。

## [3.1.9] - 2026-12-22

### 文档（验证 aifasthub 镜像）

- 实测 `https://aifasthub.com/datasets/Fhrozen/FSD50k/resolve/main/clips/eval/37199.wav` 可下载：
  - HTTP 200，529,278 字节，WAV 44.1kHz/16-bit/单声道；
- 使用 `huggingface_hub` + `HF_ENDPOINT=https://aifasthub.com` 成功下载 FSD50K eval clips；
- 项目外部下载器对 aifasthub 直链完成 Range 分块、进度显示和下载；
- `labels/eval.csv` 可通过 aifasthub 直接访问；`10000.wav` 是 dev clip，不是 eval clip，404 属正常现象；
- README 的 FSD50K 下载命令改为 aifasthub 主用、hf-mirror 备用；
- 无新增测试，unittest 555；版本 3.1.9。

## [3.1.8] - 2026-12-22

### 文档（外部下载镜像命令）

- 外部下载命令改为使用合法镜像 `https://hf-mirror.com/`；
- FSD50K metadata：`Fhrozen/FSD50k` 的 `labels/eval.csv`；
- FSD50K 音频 URL 模板：`clips/eval/{item_id}.wav`；
- Slakh 音频镜像示例：`DreamyWanderer/Slakh2100-FLAC-Redux-Reduced` 的 `data/{audio_expected_path}`；
- 说明镜像文件布局可能变化，MIDI 在镜像中可能是 `all_src.mid`，需先核对文件树；
- 版本 3.1.8；unittest 555 项。

## [3.1.7] - 2026-12-22

### 改进（下载器 Range 回退）

- `instrument_external_download.py` 增加自动回退策略：
  - Range 可用：文件之间顺序下载，单文件内 `--threads` 分块多线程；
  - Range 不可用：切换到**多文件多线程**，`--file-workers` 控制并发文件数（默认 4），每个文件内部单线程流式下载；
  - 进度显示继续保留；Range 模式仍支持 `.parts` 断点续传；
- 本地无 Range 测试服务器验证 2 文件并发回退下载成功；Range 模式多线程合并验证成功；
- 版本 3.1.7；unittest 555 项。

## [3.1.6] - 2026-12-22

### 新增（外部样本单文件多线程下载器）

- 新增 `lib/tools/dev/instrument_external_download.py`：
  - 文件之间严格顺序下载，避免多文件并发；
  - 单文件使用 HTTP Range 分块多线程（默认 4 线程、1 MiB 分块）；
  - 进度显示百分比、字节数、速度；TTY 使用单行刷新，否则逐行输出；
  - 分块 `.parts` 断点续传；不支持 Range 时自动回退单线程流式下载；
  - 支持 manifest + `--url-template`，或含 `url`/`path` 列的 tasks CSV；
  - 输出路径进行目录越界校验；
- 本地 Range 测试服务器验证多线程合并成功；未执行真实网络下载；
- 测试新增 `tests/test_instruments_external_download.py` 3 项，unittest 553 → **555**；版本 3.1.6。

## [3.1.5] - 2026-12-22

### 改进（Slakh 下载清单策略）

- Slakh 默认只保留下载所需文件：`mix + MIDI + metadata`，不下载 stems；
- 新增 `--slakh-include-stems`（显式开启 stems）、`--slakh-no-midi`；
- Slakh 默认曲目上限 20 → **40**；
- manifest 新增 `download_scope`、`midi_expected_dir`、`stems_expected_dir`；
- 体积估算参数：`--slakh-mb-per-track`（默认 15，mix+MIDI）、`--slakh-stems-mb-per-track`（默认 50，含 stems）；
- 40 首 mix+MIDI 约 0.59GB；FSD50K 1500 clips 约 1.29GB，合计约 1.9GB；
- 无新增测试项，unittest 553；版本 3.1.5。

## [3.1.4] - 2026-12-22

### 改进（外部样本量调整）

- FSD50K 默认 `--fsd-max-total` 由 1000 调整为 **1500**；每类上限仍为 100；
- Slakh2100 默认保持 20 tracks；
- 估算体积：
  - FSD50K 1500 clips ≈1.29GB（2000 clips ≈1.72GB）；
  - Slakh 20 tracks ≈1.0GB（30≈1.5GB、40≈2.0GB）；
  - 默认组合约 2.3GB；严格 ≤2GB 时 FSD1500+Slakh10~15 约 1.8–2.0GB；建议预留 3–4GB 临时空间；
- 版本 3.1.4；unittest 553 项。

## [3.1.3] - 2026-12-22

### 改进（外部评估选集限流）

- `instrument_external_subset.py` 新增 `select_balanced` 与上限参数：
  - FSD50K：`--fsd-max-total 1000`、`--fsd-max-per-class 100`；
  - Slakh2100：`--slakh-max-tracks 20`；
  - 按目标类轮转抽样，避免全量下载；
  - summary 输出 `available_target_samples` 与 `estimated_download_gb`；
- 体积估算：FSD50K 1000 clips ≈0.84GB，Slakh 20 tracks ≈1.0GB，合计约 1.8GB；
- 测试新增 `select_balanced` 1 项，unittest 552 → **553**；版本 3.1.3。

## [3.1.2] - 2026-12-22

### 新增（外部评估目标类清单生成器）

- 新增 `lib/tools/dev/instrument_external_subset.py`：
  - 读取 FSD50K `eval.csv`（及可选 metadata CSV），映射到 canonical class；
  - 读取 Slakh2100 `metadata.yaml` 目录，提取乐器类别；
  - 输出 `fsd50k_target_manifest.csv`、`slakh_target_manifest.csv`、`target_subset_summary.json`；
  - 区分当前 20 类 `benchmark_classes` 与未来扩展候选 `expansion_classes`；
  - 只生成下载清单，不自动下载音频；
- 目标类别清单：`data/open_datasets/instrument_external/target_classes.json`；
- 当前环境无法访问 Zenodo/HuggingFace，metadata 需用户手动准备后运行脚本；
- 测试新增 `tests/test_instruments_external_subset.py` 2 项，unittest 550 → **552**；版本 3.1.2。

## [3.1.1] - 2026-12-22

### 新增（置信度/窗口支持率多档位扫描）

- 新增 `lib/tools/dev/instrument_gating_sweep.py`：
  - OpenMIC `min_confidence` 多档位扫描；
  - MTG 长音频窗口概率缓存 + `min_window_support × min_confidence` 网格扫描；
- 结果：
  - OpenMIC test micro-F1：0.3=0.7012，0.4=0.7034，0.5=0.6984，0.6=0.6749，0.7=0.6187，0.8=0.5082；
  - MTG（120 首/60 秒）固定 conf=0.5、support 0.3→0.9：弱 F1 0.359→0.366，平均预测 4.58→3.17；
  - 固定 support=0.5、conf 0.5→0.8：弱 F1 0.353→0.402，但 OpenMIC test micro-F1 降至 0.508；
  - 没有单一门槛同时保住 OpenMIC 与外部域指标，默认保持 `min_confidence=0.5`、`min_window_support=0.5`；
- 测试新增 `tests/test_instruments_stability.py` 1 项，unittest 549 → **550**；版本 3.1.1。

## [3.1.0] - 2026-12-22

### 新增（器乐窗口支持率与证据不足状态）

- **推理层**：
  - `analyze_audio` 新增 `min_window_support=0.5`；
  - 顺序：模型概率/阈值 → 白名单/黑名单 → 窗口支持率 → top-k；
  - 概率达标但支持率不足的类别进入 `uncertain`，不进入 `instruments`；
  - 顶层新增 `status`：`ok` / `uncertain` / `no_strong_match` / `filtered`；
  - 窗口支持率使用实际生效阈值（含 `min_confidence`）；
- **接口**：CLI `--instrument-min-window-support`；GUI 单曲页/流水线页新增支持率控件；文本/Markdown/viewer 显示 `uncertain` 和状态；
- **MTG 弱标签复跑（120 首，60 秒，门槛 0.5）**：
  - 弱 micro-F1 0.3587 → 0.3525；正例召回 0.6178 → 0.6000；
  - 平均预测类别 4.58 → 4.51；整曲/窗口 Jaccard 0.5218 → 0.5138；
  - 窗口门槛 0.5 对域外误报改善有限，说明误报多为跨窗口稳定出现，需进一步校准/外部域验证；
- 测试新增 `tests/test_instruments_stability.py` 2 项，unittest 547 → **549**；版本 3.1.0。

## [3.0.3] - 2026-12-22

### 新增（器乐三项稳健性验证）

- **`instrument_descriptor_seeds.py`**：多随机种子（42/43/44）对比基线和 +6 描述轴：
  - val micro-F1 +0.0038，但 test micro-F1 -0.0020、macro-F1 -0.0018、mAP +0.0005；
  - 单次 seed=42 的 test 增益不能复现，不升级生产特征/模型；
- **`instrument_external_audit.py`**：
  - MTG 本地音频中 1325 首有可映射的弱 instrument 标签，抽取 120 首前 60 秒；
  - 弱 micro-F1 0.3587，正例召回 0.6178，弱精确率 0.2527，平均每首预测 4.58 类；
  - 长音频整曲 vs 窗口级并集 Jaccard 0.5218，约 52% 的窗口级类别未进入整曲 mean 聚合；
  - FSD50K/Slakh 尚未本地下载，正式外部 benchmark 暂缺；
- 测试新增 `tests/test_instruments_external.py` 2 项，unittest 546 → **547**；版本 3.0.3。

## [3.0.2] - 2026-12-22

### 新增（器乐稳健性审计）

- 新增 `lib/tools/dev/instrument_robustness.py`：
  - 校准指标：ECE、Brier、平均置信度/准确率；
  - 验证集拟合、测试集评估的温度缩放诊断；
  - 置信度覆盖/拒识曲线；
  - 追加 6 条 `mood.descriptors` 音色轴（`明亮度/谐波性/颗粒/起音/低频/能量`）的模型增益实验；
- 当前审计结果：
  - test ECE 0.0766 / Brier 0.1835，平均置信度 0.5059 vs 准确率 0.4293；
  - 温度缩放 T=1.20 后 test ECE 0.0740 / Brier 0.1820；
  - 描述轴实验 test micro-F1 0.7036 / macro-F1 0.6804 / mAP 0.6781，基线为 0.7004 / 0.6772 / 0.6706；
  - 描述轴实验仍为单次实验，尚未替换生产模型；需要外部域和多次随机种子验证；
- 新增 `instruments.features.descriptor_axes_from_vector`；
- 测试新增 `test_descriptor_axes_from_vector`，unittest 545 → **546**；版本 3.0.2。

## [3.0.1] - 2026-12-22

### 改进

- **GUI 器乐黑白名单下拉列表中文对照**：显示“钢琴（piano）”等中文+英文项，选择后仍写入英文类别名；
- **移除器乐识别的“实验性”标记**：报告文本/Markdown、viewer、GUI 复选框、CLI 帮助和 JSON 输出不再带 `experimental` 字段或“实验性”字样；
- 黑白名单仍保留，用于人工约束和优化器乐组合；
- 测试新增 `test_instrument_chinese_labels_complete`，unittest 544 → **545**；版本 3.0.1。

## [3.0.0] - 2026-12-22

### 正式发布：器乐识别（OpenMIC-2018，默认关闭）

- **阶段 0~2 数据与特征**：
  - OpenMIC-2018 数据治理：20,000 段，官方 train/test 14915/5085，按 artist 抽 val 2242；
  - 稀疏标注：relevance>=0.5 正例、<0.5 已观察负例、缺失为未观察；
  - `instrument-features-v1`：42 维纯 Python 特征，10 秒滑窗。
- **阶段 3 模型**：
  - 20 类独立 sigmoid MLP（隐藏 32），masked BCE；
  - val micro-F1 0.7220 / macro-F1 0.6979 / mAP 0.6791；
  - test micro-F1 0.7004 / macro-F1 0.6772 / mAP 0.6706。
- **阶段 4 推理与集成**：
  - `--instruments`，整曲滑窗、mean/max 聚合、top-k/置信度门槛；
  - 段落级结果；黑白名单策略；CLI、Markdown、viewer、GUI 同步；
  - GUI 黑白名单为可编辑下拉框。
- **阶段 5 验收**：
  - 新增器乐相关单元测试；全量 unittest 544 项、examples 37 项、viewer/editor/player/GUI 冒烟全部通过；
  - 3.0.0 发布；JSON schema 重构和更多器乐数据集扩展留待后续版本。

## [2.73.0] - 2026-12-22

### 改进

- **GUI 器乐黑白名单输入**：从普通文本框改为可编辑下拉框 `_InstrumentListCombo`：
  - 下拉列出 OpenMIC 20 类；
  - 选择项目后追加到逗号分隔名单，重复选择不重复添加；
  - 支持手工输入、清空和占位提示；
  - 单曲分析页与流水线分析页同步；
- GUI 冒烟 144 项通过；unittest 544 项；版本 2.73.0。

## [2.72.0] - 2026-12-22

### 新增（器乐黑白名单）

- **`lib/instruments/policy.py`**：器乐黑白名单策略：
  - 白名单非空时仅允许白名单类别；黑名单优先；未知类别报错；
  - 支持 JSON 策略文件与命令行逗号分隔名单；
- **推理策略顺序**：模型阈值 → 白名单 → 黑名单 → top-k；
  - 被过滤且原本达标的预测保存在 `suppressed` 中，包含 `name`、`confidence`、`reason`；
  - 全曲与段落统一应用；默认名单为空，旧输出不变；
- **CLI/GUI**：新增 `--instrument-whitelist`、`--instrument-blacklist`、`--instrument-policy`；GUI 单曲和流水线页新增白/黑名单输入；
- 测试新增 `tests/test_instruments_policy.py` 2 项，unittest 542 → **544**；版本 2.72.0。

## [2.71.0] - 2026-12-22

### 改进

- **器乐识别段落级输出**：
  - `--struct --instruments` 为每个段落执行区间滑窗推理，结果写入
    `analysis[i].report.instruments` 和 `finalReport.sections[i].instruments`，顶层全局 `instruments` 保留；
  - 普通 `--segments` 的每个 segment 同样附带 `instruments`；
  - `instruments.features` 支持 `start/end` 区间窗口与一次解码复用的 `source`；
  - `instruments.inference` 支持区间推理并输出 `range`；
  - 测试新增 1 项，unittest 541 → **542**；版本 2.71.0。

## [2.70.0] - 2026-12-22

### 新增（器乐识别阶段 4）

- **`lib/instruments/inference.py`**：整曲器乐滑窗推理：
  - 10 秒窗口、5 秒 hop，mean/max 聚合；
  - 输出 top-k 组合，默认 `min_confidence=0.5`、`top_k=5`；
  - 输出每类 mean/max 概率、窗口支持率、模型/特征版本和实验标记；
- **CLI**：`--instruments`、`--instrument-model`、`--instrument-top-k`、`--instrument-min-confidence`、`--instrument-window-seconds`、`--instrument-hop-seconds`、`--instrument-aggregate`、`--instrument-window-details`；默认关闭；
- **报告/界面**：可选 `instruments` 字段、文本/Markdown 显示、viewer 器乐块、GUI 单曲与流水线复选框；
- 测试新增 1 项，unittest 540 → **541**；版本 2.70.0。

## [2.69.0] - 2026-12-22

### 新增（器乐识别阶段 3）

- **`lib/instruments/model.py`**：器乐多标签模型前向、归一化与组合解码：
  - 20 类独立 sigmoid；`decode()` 按每类阈值输出多个器乐组合；
- **`lib/tools/dev/train_instruments.py`**：OpenMIC masked BCE 多标签 MLP：
  - 训练 12673 / val 2242 / test 5085；42 维特征、隐藏 32、20 类；
  - val micro-F1 0.7220 / macro-F1 0.6979 / mAP 0.6791；
  - test micro-F1 **0.7004** / macro-F1 **0.6772** / mAP **0.6706**；
  - 输出 `instrument_model.json`、`instrument_metrics.json`、`instrument_report.txt`、`instrument_training.log`；
  - 组合输出可工作，但当前阈值偏 recall，低置信 FP 较多；尚未接入默认报告；
- 测试新增 `tests/test_instruments_model.py` 3 项，unittest 537 → **540**；版本 2.69.0。3.0.0 发布待阶段 4 推理/报告集成。

## [2.68.0] - 2026-12-21

### 新增（3.0.0 器乐识别阶段 0~2）

- **`lib/instruments/features.py`**：器乐特征与 10 秒滑窗：
  - `instrument-features-v1`：30 项基础声学量 + 12 维 chroma；
  - `window_specs` 覆盖整首、`extract_file`/`extract_windows` 解码一次并提取，`aggregate_windows` 支持 mean/max。
- **`lib/tools/dev/openmic_data.py`**：OpenMIC 数据治理：
  - 生成 20,000 段稀疏标注主表；官方 train 14915 / test 5085，按 artist 抽 val 2242；
  - relevance>=0.5 正例、<0.5 已观察负例、未出现为未观察；
  - 输出 `data/open_datasets/openmic_2018/openmic_manifest.csv`、`openmic_summary.json`、`openmic_classes.json`。
- **`lib/tools/dev/openmic_features.py`**：OpenMIC 10 秒窗口特征提取，JSONL 断点缓存、4 并发可选；2 段冒烟成功，20k 全量建议手动执行。
- 测试新增 `tests/test_openmic_data.py` 2 项，unittest 535 → **537**；版本 2.68.0。3.0.0 正式发布待模型/推理入口集成。

## [2.67.0] - 2026-12-21

### 新增

- **`lib/tools/dev/mtg_baseline.py`**：用当前引擎重审旧 313/303 首校准语料：
  - 分别跑 60 秒和整首，输出旧 artifact、同引擎重构基线及逐曲能量/动态/走向差值；
  - 结果写到 `old_baseline_reaudit.json` / `old_baseline_reaudit.txt`；
  - 同引擎重审发现旧 artifact 与当前整首能量/走向逐曲差为 0、动态范围平均差 6.23 dB；
    同引擎旧 313 60 秒动态窄/中/宽为 38.98%/37.06%/23.96%，MTG 为 49.6%/31.5%/18.9%；
  - 测试新增 `tests/test_mtg_baseline.py` 1 项，unittest 534 → **535**；版本 2.67.0。

## [2.66.0] - 2026-12-21

### 新增

- **`lib/tools/dev/mtg_stage4.py`**：冻结史诗感构念规则的外部验证：
  - 5 项前提（响度上升≥8秒且≥6dB、动态≥14dB、时长≥120秒、低频≥30%、速度60–110）满足 4/5 命中；
  - 单标签 epic 4/29（13.8%），非 epic 15.0%，响亮非史诗 18.1%，AUC 0.5406；旧 S7 3/14（21.4%）；
  - 多标签 epic 23/120（19.2%），非 epic 15.9%，AUC 0.5115；多标签缺失标签按弱负例处理；
  - 不改规则阈值；测试新增 `tests/test_mtg_stage4.py` 2 项，unittest 532 → **534**；版本 2.66.0。

## [2.65.0] - 2026-12-21

### 新增

- **`lib/tools/dev/mtg_stage3.py`**：阶段 3 小样本对账复现：
  - 从主表按标签分层抽取 36 首，覆盖 `<60s`、`>600s`、多标签/交叉曲；
  - 逐首运行 `auto_sections` 和 `lib/main.py --struct ... --whole`；
  - 统计效价 0.30 / 唤醒 0.18 / 能量 0.10 三轴绝对差通过率，并对照旧 14/20；
  - 实测 36 首全部完成，通过 23/36（63.9%）；唤醒 36/36、能量 36/36，失败全部集中在效价；
    长曲 >600s 仅 2/6 通过；逐曲结果落盘、支持断点续跑；测试新增 `tests/test_mtg_stage3.py` 2 项，unittest 530 → **532**；版本 2.65.0。

## [2.64.0] - 2026-12-21

### 新增

- **`lib/tools/dev/mtg_stage2.py`**：MTG 阶段 2 向量与库模式复现：
  - 读取阶段 1 的 60 秒缓存，不重新分析音频；
  - 单标签同/跨 tag 配对 AUC：音色七维等权 MTG 0.5373（旧 313 0.5734），情绪二维 MTG 0.5101（旧 313 0.5107）；
  - 库模式 0.85/0.90/0.93/0.95 门槛的组数、最大簇占比、单曲簇占比、分离度和标签 Jaccard；
  - 音色 0.90/0.93 簇粒度与旧语料接近；情绪 0.93 在 MTG 上明显更粗；标签 Jaccard 提升普遍很小；
  - 测试新增 `tests/test_mtg_stage2.py` 3 项，unittest 527 → **530**；版本 2.64.0。

## [2.63.0] - 2026-12-21

### 新增

- **`lib/tools/dev/mtg_audit.py`**：
  - 阶段 0：合并单标签/多标签 manifest 为 2632 首主表，含 23 首失败、369 首重叠、标签并集、单标签目标、来源、时长/许可、MD5 重复组与长短曲标记；
  - 阶段 1：对 2609 首成功音频按 60 秒窗口做分布审计，复用 `audit_runner` 的并行与缓存；输出总体能量/动态/走向/速度/质心/低频/紧张度、按单/多标签分组统计，并对照旧 313/303 首审计基线；
  - 只报告漂移，不修改阈值；测试新增 `tests/test_mtg_audit.py` 2 项，unittest 525 → **527**；版本 2.63.0。

## [2.62.0] - 2026-12-21

### 新增

- **`lib/tools/dev/train_labels.py`**：标签系统顺序训练入口：
  - 读取单标签/多标签 manifest，按歌手统一划分 train/val/test（同一歌手不跨 split）；
  - 输出 `single_samples.csv`、`multi_samples.csv`、各 split CSV 与 `artist_splits.csv`；
  - 当前清单：单标签 1495、多标签 1483、唯一曲目 2609、865 位歌手；59 个标签在 train/val/test 全部覆盖；
  - 声学特征提取（45 维）使用 JSONL 断点缓存、进度显示、多进程并行；受限环境自动回退串行；
  - 顺序训练：单标签 softmax 分类器 → 多标签 sigmoid 分类器（使用单标签权重初始化），
    包含类别权重、多标签阈值校准、验证/测试指标和模型 JSON 输出；
  - 默认分析前 60 秒，可传 `--full`；`--prepare-only` 只生成清单；纯 Python 标准库 CPU 训练；
  - 测试新增 `tests/test_train_labels.py` 3 项，unittest 522 → **525**；版本 2.62.0。

### 验证

- `python dev/run_checks.py` → 六层全过（525 / 37 / viewer / editor 116 / player 78 / GUI 144）。

## [2.61.0] - 2026-12-20

### 新增

- `mtg_jamendo_repair.py` 支持多标签 manifest 补位：
  - 新增 `--metadata moodtheme|full`、`--tag-prefix`、`--min-tags`；
  - 候选从完整元数据加载并保持“至少 2 个 mood/theme 标签”，避免用单标签曲目替入多标签训练集；
  - 多标签下载结果：1501 首中 1232 成功（下载 62 + 已存在 1170）、269 失败且全为 HTTP 404。
- 版本 2.61.0；测试数保持 522。

### 验证

- `python dev/run_checks.py` → 六层全过（522 / 37 / viewer / editor 116 / player 78 / GUI 144）。

## [2.60.0] - 2026-12-20

### 新增

- **完整 autotagging 多标签支持**：
  - 修正 `row_tags()` 对 `raw_30s_cleantags_50artists.tsv` 每行额外 tab 标签列的解析；
  - `load_meta_files` / `load_tracks` 支持按 key 加载和按 `--tag-prefix`、`--min-tags` 过滤；
  - CLI 新增 `--metadata moodtheme|full`（full 使用 55,609 首、195 标签的完整元数据）；
  - 生成 `data/open_datasets/mtg_jamendo_multilabel_audio/manifest.csv`：1501 首、59 个 mood/theme 标签全覆盖、
    平均 2.45 标签/首；其中 343 首与已下载的 1495 首重合；
  - 新增 `tag_balance_report.csv` 统计多标签可用量、配额、选中目标数和标签出现次数。
- 测试：`tests/test_mtg_jamendo.py` 新增额外 tab 标签解析断言（共 13 项），unittest 521 → **522**；版本 2.60.0。

### 验证

- `python dev/run_checks.py` → 六层全过（522 / 37 / viewer / editor 116 / player 78 / GUI 144）。

## [2.59.1] - 2026-12-20

### 新增

- `mtg_jamendo_repair.py` 实时修复进度：
  - `[修复 成功/初始缺口] 百分比 | 成功替换 | 候选失败 | 剩余缺口 | 当前轮次 | 已用 | 预计剩余 | 最近处理曲目`；
  - 候选失败时在终端输出提示；每轮结束换行并打印汇总；
  - 测试新增 `repair_progress_line` 断言，unittest 520 → **521**；版本 2.59.1。

## [2.59.0] - 2026-12-20

### 新增

- **`lib/tools/dev/mtg_jamendo_repair.py`**：修复 MTG-Jamendo 下载失败曲目：
  - 读取 `manifest.csv`，保留 `downloaded` / `exists` 曲目，按标签统计失败缺口；
  - 从同标签未使用、带许可的候选池补位，受歌手上限约束，支持多轮替换；
  - `--dry-run` 只打印每个标签缺口与可用候选数；
  - 下载支持 `--workers` 并发、断点跳过、失败候选下一轮继续换；更新 manifest，追加 `repair.log`；
  - 标签候选耗尽时保留缺口并列出。
- 当前实测（D:\训练样本\MTG训练集）：1500 首中 1267 成功、233 失败；其中 230 个 HTTP 404、3 个网络异常；
  `holiday` 仅剩 1 首可用候选，无法补齐全部缺口。
- 测试：新增 `tests/test_mtg_jamendo_repair.py` 2 项，unittest 518 → **520**；版本 2.59.0。

### 验证

- `python dev/run_checks.py` → 六层全过（520 / 37 / viewer / editor 116 / player 78 / GUI 144）。

## [2.58.0] - 2026-12-20

### 新增

- `mtg_jamendo.py` 多线程下载：
  - 新增 `--workers N`（默认 4，1 为串行）；使用 `ThreadPoolExecutor` 有界提交任务，最多同时排队 `workers × 2`；
  - 主线程统一更新 manifest、进度计数和 `download.log`，日志写入加锁；
  - 每个任务仍保留原有重试、`[track_id].mp3` 跳过、`.part` 重新下载和 `--delay` 间隔；
  - 实时进度改为按完成顺序刷新（最近完成曲目 + 并发下载计数 + ETA）；`limit` 试跑时不再打印大量“未达配额”提示。
- 测试：`tests/test_mtg_jamendo.py` 新增下载任务重试/失败 2 项（共 12 项），unittest 516 → **518**；版本 2.58.0。

### 验证

- `python dev/run_checks.py` → 六层全过（518 / 37 / viewer / editor 116 / player 78 / GUI 144）。

## [2.57.1] - 2026-12-20

### 修复

- 修正 `mtg_jamendo.py` 的许可解析：兼容 `Available under License Art Libre:` 这种不带冠词/末尾
  `license` 的许可行；重新生成 1500 首 manifest 后，此前空许可的 6 首已补齐。
- 校对更新后的 MTG-Jamendo 元数据：
  - mood/theme：18,486 首、18,486 个唯一 track_id、59 个标签、无重复、无多标签行；
  - `raw.meta.tsv`：56,552 行；1 首选集曲目没有标题/歌手元数据（下载时由 Jamendo 页面补全）；
  - 当前 manifest：1500 首，59 标签全部达标（配额 20~40），709 位歌手，许可字段不再为空。
- 测试：`tests/test_mtg_jamendo.py` +1（共 10 项），unittest 515 → **516**；版本 2.57.1。

## [2.57.0] - 2026-12-20

### 新增

- **`mtg_jamendo.py` 选集公平性调整**：
  - 新增 `--balance-mode proportional|uniform`；默认 `proportional`（最低配额 + 近似原池比例），
    `uniform` 保留每标签完全等量模式；
  - 默认 `--target-total 1500`、`--min-per-tag 20`、`--max-per-tag 100`、`--max-per-artist 3`；
  - 当前元数据重新生成选集：**1500 首、59 标签全部达标（配额 20~40）、709 位歌手**；
  - 新增 `build_tag_quotas()`，`select_tracks()` 支持 `tag_quotas`；
  - 新增 `tag_balance_report.csv` 记录可用曲目/歌手、自然占比、配额、选中数与缺口。
- 测试：`tests/test_mtg_jamendo.py` 新增 proportional 配额测试（共 9 项），unittest 514 → **515**；版本 2.57.0。

### 验证

- `python dev/run_checks.py` → 六层全过（515 / 37 / viewer / editor 116 / player 78 / GUI 144）。

## [2.56.0] - 2026-12-20

### 新增

- `mtg_jamendo.py` 增加实时进度和日志：
  - 终端逐首刷新 `[当前/总数] 百分比 | 下载/已存在/失败 | 已用时间 | 预计剩余 | 当前曲目`；
  - 默认写 `<dir>/download.log`，记录开始参数、选曲结果、每首下载/跳过/重试/失败、最终统计与中断；
  - `--log PATH` 可改日志路径，`--log -` 关闭文件日志；
  - 重试/失败时同时在终端输出可读提示，TTY 下使用回车刷新避免刷屏；
  - 断点续跑按 `[track_id].mp3` 后缀识别已存在文件（不依赖标题/歌手是否变化），
    残留 `.part` 不会当作成品，重启后重新下载该曲目。
- 测试：`tests/test_mtg_jamendo.py` 增补进度/时长/日志格式断言（共 8 项），unittest 511 → **514**；版本 2.56.0。

### 验证

- `python dev/run_checks.py` → 六层全过（514 / 37 / viewer / editor 116 / player 78 / GUI 144）。

## [2.55.0] - 2026-12-20

### 新增

- **`lib/tools/dev/mtg_jamendo.py`**：标签系统深度训练集自动选集/下载：
  - 从 MTG-Jamendo 拉取 mood/theme 元数据、曲名歌手和逐曲许可；大文件支持 CDN 回退，
    元信息缺失时仍可继续（标题/歌手在下载时从 Jamendo 页面补充）；
  - 按 mood/theme 标签轮转均衡选曲，支持 `--per-tag`、`--tags`、`--max-per-artist`、
    `--limit`、`--select-only`；
  - 只下载选中的曲目：解析 Jamendo 公开页面 `og:audio`，自动跳过已存在文件，
    记录失败原因与重试，优先使用 `certifi` 证书上下文；
  - 输出 `manifest.csv`，字段含曲目、标签、Jamendo URL、音频路径、许可、状态与错误；
  - 实测选集与 2 首音频下载成功。
- 测试：新增 `tests/test_mtg_jamendo.py` 6 项；unittest 505 → **511**；版本 2.55.0。

### 验证

- `python dev/run_checks.py` → 六层全过（511 / 37 / viewer / editor 116 / player 78 / GUI 144）。

## [2.54.0] - 2026-12-20

### 修复

- **临时校准亮度分档**（用 313 首语料频谱质心 p5 / p25 / p75 / p95）：
  - `BRIGHTNESS_BANDS`：`暗淡 <475 Hz · 偏暗 <565 Hz · 均衡 <705 Hz · 偏亮 <785 Hz · 明亮 ≥785 Hz`；
  - `AXIS_POINTS["明亮度"]`：`250 / 475 / 565 / 705 / 785 / 950 Hz`；
  - `音色偏暗`（明亮度轴 <0.4）在语料中的触发比例从约 **72.5%** 降到约 **24.9%**，均衡约 50%；
  - 只修改描述层亮度轴与标签，未改 `CENTROID_RANGE`（valence / arousal 的亮度归一化留待深化训练）。
- 测试：`test_descriptors` 新增亮度校准回归；`test_granular` 中间档 fixture 的质心改为 635 Hz；
  unittest 503 → **505**；版本 2.54.0。

### 验证

- `python dev/run_checks.py` → 六层全过（505 / 37 / viewer / editor 116 / player 78 / GUI 144）。

## [2.53.0] - 2026-12-19

### 新增

- `auto_sections.py` / `auto_sections_high_precision.py` 增加 `--no-bpm`、`--no-key`：
  - 生成草稿时分别关闭 BPM / 调性的自动补充，不写入对应字段；
  - `--draft` 模式下关闭的字段既不补也不报缺，草稿里已有值保持原样；
  - JSON 的 `params` 记录 `include_bpm` / `include_key`。
- GUI：
  - 流水线第 2 步（自动分段 / 补全已有草稿）新增「补充 BPM」「算法补充 key」复选框，默认勾选；
  - 工具箱 auto_sections 页同步新增这两个复选框；
  - `build_auto_sections_args` 增加 `no_bpm` / `no_key`，映射到 `--no-bpm` / `--no-key`。
- 测试：`test_auto_sections` +6（标准版单独/同时关闭、两种草稿开关、高精度开关），unittest 497 → **503**；
  GUI 冒烟 142 → **144**；版本 2.53.0。

### 验证

- `python dev/run_checks.py` → 六层全过（503 / 37 / viewer / editor 116 / player 78 / GUI 144）。

## [2.52.0] - 2026-12-19

### 新增

- **恢复网易云采集工具** `lib/tools/dev/netease.py`（原 `_trash`）：搜索、解析 song_id、
  建/写歌单、导出导入清单；搜索增加 `/api/search/get`、`/api/cloudsearch/pc`、
  `/api/search/get/web` 回退，遇到限流（code 405 / -462）抛出错误而不是当成 missing。
- **新增 `lib/tools/dev/netease_playlist.py`**：
  - `resolve`：给歌单 CSV 批量补充 `song_id`、`netease_url`、`download_url`、`status`、`match` 等列，
    支持缓存（`--cache`）与断点续跑；
  - `download`：按网易云外链（最低可用音质，通常 128kbps MP3）下载到目录，支持 `--cookie`、
    跳过已存在文件、失败报告 `_download_report.csv`。
- 歌单文件增加网易云 ID 列（见 `data/corpus/PLAYLIST_README.md`）；原 675 首标签歌单与
  440 首器乐歌单均完成 song_id 解析。
- 测试：恢复 `test_netease_tool` 25 项 + 新增 `test_netease_playlist` 4 项；
  unittest 468 → **497**；版本 2.52.0。

### 验证

- `python dev/run_checks.py` → 六层全过（497 / 37 / viewer / editor 116 / player 78 / GUI 142）。

## [2.51.0] - 2026-12-19

### 新增

- **还原分叉版语料审计的性能优化**：
  - 新增 `lib/tools/dev/audit_runner.py` / `audit_worker.py`：用普通子进程分片执行测量（不依赖 `multiprocessing`），
    结果按任务原顺序合并；子进程失败或未返回时记录为错误项。
  - `corpus_audit.py` 新增 `--jobs N`（0=自动，最多 8；1=串行）与 `--cache PATH`
    （按“绝对路径 + 大小 + mtime + 窗口 + full + 版本 + worker”失效，原子写入缓存文件）。
  - 匹配阶段改用归一化预处理 + token/长度/quick_ratio 预筛，评分矩阵只算一次，
    贪心匹配与歧义检查复用同一份分数，避免重复计算。
  - `corpus_audit` 的 `params` 记录实际 `jobs`。
- 测试：`test_corpus_audit` 新增 `--jobs 2` 与串行结果一致、`--cache` 二次运行复用结果，
  以及 `--jobs -1` 参数校验；unittest 466 → **468**；docs / README / API / HANDOFF 同步。
- 版本 2.51.0。

### 验证

- `python dev/run_checks.py` → 六层全过（468 / 37 / viewer / editor 116 / player 78 / GUI 142）。

## [2.50.2] - 2026-12-19

### 调整

- `gui.py` 移除全部“不落盘”字样：输入提示改为“草稿文本通过标准输入传入”，
  流水线输出摘要改为“内存（第 5 步再导出）”。
- GUI 复选框补充命令行参数的中文说明，例如“严格分区（--strict-sections）”“输出 JSON（--json）”
  “不补尾声（--no-tail）”“关闭边界精修（--no-boundary-refine）”；“不分段”改为“不分段（整首分析）”。
- 测试数量不变（unittest 466 / examples 37 / editor 116 / player 78 / GUI 142）；版本 2.50.2。

### 验证

- `python dev/run_checks.py` → 六层全过（466 / 37 / viewer / editor 116 / player 78 / GUI 142）。

## [2.50.1] - 2026-12-19

### 调整

- **段落报告不再输出空 `tag_groups.scene`**：`emotion.tag_groups(tags, scope="track")` 支持
  `scope="section"`，段落报告只返回 `{"emotion": [...]}`；整曲 / `finalReport` / `wholeReport` 仍保留
  `{"emotion": [...], "scene": [...]}`。
- `audio_mood`、`report.py`、`tag_audit.py` 按 `tag_scope` 传递；查看器与相关读取均使用
  `groups.get("scene", [])`，兼容缺少 `scene` 键。
- 测试：`test_tags` +1（段落 `tag_groups` 仅 `emotion` + 整曲保留 `scene`）→ unittest 466；
  示例产物按新结构重新生成；版本 2.50.1。

### 验证

- `python dev/run_checks.py` → 六层全过（466 / 37 / viewer / editor 116 / player 78 / GUI 142）。

## [2.50.0] - 2026-12-19

### 变更（报告结构清理）

- **移除 `MoodReport.stats` 字段**：删除 `chars` / `lines` / `raw_lines` / `repeated_lines` / `tokens` /
  `emotion_words` / `distinct_emotion_words` / `pronoun_ratio` 等歌词时代字段，以及 `density` / `coverage` /
  `consistency` / `sections` / `duration`；报告 JSON 不再输出 `stats`。
  - `report.py` 的分段规模行改为由 `report.segments` 计算；`_descriptor_block` 去掉“歌词”来源分支；
  - `compact_json` 的 lean 裁剪表去掉 `stats`；`dev/viewer_smoke.js` fixture 同步删除旧 `stats` / `lines` / `evidence`；
  - 测试断言报告 JSON 不含 `stats`。
- **移除语种标签残留**：删除 `emotion.LANGUAGE_WEIGHT`、`tag_profile` / `tag_summary` / `tags_for` 的
  `language` 参数、`tag_groups` 的 `language` 分组；`tag_groups` 只保留 `emotion` / `scene`。
  - `aggregate.py`、`sections.py`、`report.py`、`viewer.html` 不再读取语种分组；
  - 测试同步改为断言无语种标签/分组。
- 版本 2.50.0；unittest 465 / examples 37 / editor 116 / player 78 / GUI 142 数量不变（示例产物按新结构重新生成）。

### 验证

- `python dev/run_checks.py` → 六层全过（465 / 37 / viewer / editor 116 / player 78 / GUI 142）。

## [2.49.1] - 2026-12-19

### 调整

- GUI 帮助窗口改为左右布局：左侧主题目录（`QListWidget`），右侧帮助正文（只读文本区），
  中间用 `QSplitter` 分隔；点击左侧主题切换右侧内容，打开时默认选中首个主题。
- 测试数不变（unittest 465 / examples 37 / editor 116 / player 78 / GUI 142）；版本 2.49.1。

### 验证

- `python dev/run_checks.py` → 六层全过（465 / 37 / viewer / editor 116 / player 78 / GUI 142）。

## [2.49.0] - 2026-12-19

### 调整

- **代码注释与界面标签清理**：`lib/mood/*.py`、`lib/tools/*.py`、`lib/tools/dev/*.py`、`gui.py`
  的模块/函数 docstring 与内联注释改为短技术说明，移除叙述性、对话式与重复强调文字；
  GUI 的输入框占位、复选框与分组标题缩短为核心名词/参数名，长说明改由帮助接口与 tooltip 承载；
  HTML 工具（分段编辑器 / 查看器 / 播放器）的状态提示与标题同步精简。
- **集中帮助接口 `lib/mood/help.py`**：按主题提供 `overview`、`valence`、`arousal`、`energy`、
  `emotion`、`fingerprint`、`formats`、`sections`、`auto_sections`、`auto_sections_high_precision`、
  `sections_gen`、`compact_json`、`library`、`sections_editor`、`gui`；
  API 为 `topics()` / `get(topic)` / `text(topic)` / `render(topic)` / `render_topics()`。
- CLI 新增 `--list-help-topics` 与 `--help-topic TOPIC`；GUI 顶栏新增「帮助」按钮，
  可浏览全部主题，主要分组与控件通过 tooltip 显示对应帮助。
- 测试：`test_cli` 新增 3 项帮助接口测试；unittest 462 → **465**；GUI 冒烟 140 → **142 项**
  （帮助主题可读、帮助按钮存在）；examples 37 条不变。

### 验证

- `python dev/run_checks.py` → 六层全过（465 / 37 / viewer / editor 116 / player 78 / GUI 142）。

## [2.48.1] - 2026-12-19

### 修复

- **`sections_editor.html` 列表双击段落不跳播放指针**：普通单击原先走 `selectIndex()` →
  `refresh()` → `renderList()`，第一击就重写 `rowsBody.innerHTML` 替换掉 `<tr>`，浏览器因此不会在
  同一行上触发 `dblclick`。现在列表行单击走 `selectIndex(index, true)`，新增 `markSelectedRow()`
  原地更新行的 `.sel` 状态（只重绘状态栏与时间轴，不重建列表），双击可正常把上方播放指针移到段首；
  Ctrl+点击定位、播放中不跳转等既有行为不变。
- `dev/sections_editor_smoke.js` 115 → **116 项**（1 条静态回归断言：单击选中原地更新、不重建 rowsBody）；
  浏览器实测 `demo.wav` + 3 段草稿：双击第 2 段播放指针到 0:12.00、双击第 3 段到 0:32.00。
- 文档：README / HANDOFF 编辑器说明同步；版本 2.48.1；unittest 462 / examples 37 / GUI 140 不变。

### 验证

- `python dev/run_checks.py` → 六层全过（462 / 37 / viewer / editor 116 / player 78 / GUI 140）。

## [2.48.0] - 2026-12-19

### 新增

- **高精度版自动分段 `lib/tools/auto_sections_high_precision.py`** 入库（原项目根目录的精细加强版）：
  - 在标准版检测之上默认多做三步：边界时间精修（短窗变化起点）、重复段落一致性（相同音频区间共用
    相对切分）、按旧式粗分段区域继承稳定 `bpm` / `key`；分别可用
    `--no-boundary-refine` / `--no-repeat-consistency` / `--no-key-consistency` 关闭；
  - 输出头改为 `lib/tools/auto_sections_high_precision.py`，`--json` 带 `repeat` 与三项开关状态；
  - **同步草稿补全**：`--draft PATH`（`-` 读标准输入）与标准版共用 `auto_sections.run_draft_mode` /
    `load_draft` / `parse_draft` / `fill_draft_metadata` / `render_refined_text` / `build_refined_document`
    （保留标签、区间原文与已有元数据，只补缺失的 `bpm` / `key`；默认写回草稿本身；`--json` 的
    `mode="refine"`、`tool="auto_sections_high_precision"`、`sections[].added`、`skipped` 同标准版）；
  - 标准版 `auto_sections.py` 同步抽出 `run_draft_mode`，并在 `--json` 增加 `"tool": "auto_sections"`。
- **GUI 可选版本**（`gui.py`）：`build_auto_sections_args(..., high_precision=False, no_repeat_consistency=False,
  no_boundary_refine=False, no_key_consistency=False)`；工具箱 auto_sections 页加「工具版本」下拉
  （标准版 / 高精度版）与三个关闭开关；流水线第 2 步加「自动分段版本」下拉，自动分段与补全已有草稿都按
  所选版本调用对应脚本（仍走 stdin / stdout，不落盘）。
- **示例**：新增 36（高精度自动分段）与 37（高精度版补全草稿）。

### 测试

- `test_auto_sections` 33 → 37：高精度版生成可被 `--struct` 读回且默认开启三项增强、三个 `--no-*` 开关、
  `--draft` 补全保留/补齐且 JSON `tool` 正确、补全核心结果与标准版一致；
- unittest 458 → **462**；examples 35 → **37** 条；`dev/gui_smoke.py` 131 → **140 项**
  （高精度版拼参 + 控件存在 + 流水线高精度自动生成 / 补全已有草稿端到端）；示例产物按 2.48.0 重新生成；
- 文档：README / API / HANDOFF / dev README / examples README 同步；版本 2.48.0。

### 验证

- `python dev/run_checks.py` → 六层全过（462 / 37 / viewer / editor 115 / player 78 / GUI 140）。

## [2.47.0] - 2026-12-19

### 新增

- **`auto_sections.py` 支持加工半成品草稿**：新增 `--draft PATH`（`-` 从标准输入读）。
  - 保留草稿里原有的**标签、时间区间原文**与已写好的 `bpm` / `key`，只对每段缺失的字段
    按该段音频补自动检测值（与直接生成草稿时同源）；未检测到（静音 / 过短 / 超出音频时长）
    的段保持原样，终端和 `--json` 的 `skipped` 里逐条交代；
  - 默认输出写回草稿本身（`--out` 可另存，`--out -` 打印到 stdout）；给 `--draft` 时不做边界检测，
    `--min-seconds` / `--threshold` / `--min-confidence` / `--window` / `--hop` 不生效；
  - `--json` 在 `mode="refine"` 下输出 `sections[].added`（该段补了哪些字段）、`range`（原区间写法）
    与 `skipped`，`boundaries` / `candidates` / `merged` 为空数组，便于与自动草稿共用同一份 JSON 结构；
  - 新 API：`load_draft` / `parse_draft` / `fill_draft_metadata` / `render_refined_text` /
    `build_refined_document`。
- **GUI 同步**（`gui.py`）：工具箱 auto_sections 页增加「已有草稿」输入与「生成 / 补全草稿」；
  流水线第 2 步新增「补全已有草稿（auto_sections --draft）」模式——草稿经 stdin 传入、结果从 stdout
  回填草稿框，不写临时文件；`build_auto_sections_args(..., draft=None)` 透传 `--draft`。
- **示例**：新增 `examples/drafts/04-partial-meta.sections.txt` 与第 35 条示例（半成品草稿加工），
  `examples/py/api_tools.py` 同步演示新 API。

### 测试

- `test_auto_sections` 24 → 33（+9）：保留标题 / 区间原文 / 已有元数据、只补缺失字段、
  `--json` 的 `mode=refine` / `added`、补全后可喂 `--struct`、默认写回草稿、`--draft -` 经 stdin、
  非法草稿 / 缺失草稿退出码 2、静音与超界段保持未补全；unittest 449 → **458**；
- `examples` 新增 1 条（35-auto-refine）→ 35 条；`dev/gui_smoke.py` 126 → **131 项**
  （补全草稿拼参、`auto_draft` 控件、流水线 `--draft -` 端到端 3 项）；各示例产物按 2.47.0 重新生成；
- 文档：README / API / HANDOFF / dev README / examples README 同步；版本 2.47.0。

### 验证

- `python dev/run_checks.py` → 六层全过（458 / 35 / viewer / editor 115 / player 78 / GUI 131）。

## [2.46.1] - 2026-12-18

### 调整

- **分段草稿编辑器时间网格线视觉微调**（`sections_editor.html`）：
  - 线宽 1 → **1.5px**，颜色 `rgba(255,255,255,.07)` → **`rgba(255,255,255,.16)`**（更浅/更亮）；
  - 绘制顺序从波形之前移到**波形之后、段落半透明色块与标题之前**，避免被波形和色块盖住；
  - 浏览器截图确认开启「时间网格」后网格清晰可见，刻度/段落边界/播放指针等仍保持原有样式。
- `dev/sections_editor_smoke.js` 114 → **115 项**（1 条静态断言：网格颜色与线宽）。
- 文档：README 时间网格段落补充线宽/颜色说明；版本 2.46.1；unittest 449 / examples 34 / viewer 冒烟 / GUI 126 不变。

### 验证

- `python dev/run_checks.py` → 六层全过（449 / 34 / viewer / editor 115 / player 78 / GUI 126）。

## [2.46.0] - 2026-12-18

### 新增

- **分段草稿编辑器播放条当前时间改为可编辑**（`sections_editor.html`）：
  - `#time-current` 从文本改为输入框 `.time-input`；点击聚焦自动全选，输入 `12.5` / `0:12.5` / `1:02:03`
    后按**回车**或**失焦**跳转（截到 0~音频时长）；`Esc` 取消编辑；格式错误恢复原值并在右侧提示；
  - 播放中聚焦编辑时实时 `timeupdate` 不覆盖正在输入的内容，回车提交后继续播放；
  - `timeupdate` / `movePlayhead` 统一走 `setTimeDisplay`（非聚焦时才刷新显示）；
  - 样式沿用播放条外观（透明边框，悬停/聚焦才显示输入框描边与蓝色光圈），不影响总时长显示与其它控件。
- `dev/sections_editor_smoke.js` 113 → **114 项**（1 条静态断言：当前时间为可编辑输入框且有 `commitTimeEdit`）。
- 浏览器实测：回车 `0:20.00` → 20 秒；失焦 `30` → 30 秒；非法 `abc` → 恢复原值并提示；
  播放中聚焦输入 `0:05.00` 持续 500ms 不被刷新覆盖，回车跳到 5 秒继续播放。
- 文档：README 编辑器小节（播放条表格与可编辑时间说明）同步；版本 2.46.0；
  unittest 449 / examples 34 / viewer 冒烟 / GUI 126 不变。

### 验证

- `python dev/run_checks.py` → 六层全过（449 / 34 / viewer / editor 114 / player 78 / GUI 126）。

## [2.45.0] - 2026-12-18

### 新增

- **分段草稿编辑器（`sections_editor.html`）三项增强**：
  - **吸附到播放指针**：工具条新增复选框，勾选后 `snapContext` 把播放头 `audio.currentTime`
    作为磁吸目标（与网格 / 段落边界同取 10 像素阈值，多个候选取最近的）；拖选区间、拖边界、移动整段都会吸附。
  - **全局撤销 / 重做**：顶部新增「↶ 撤销」「↷ 重做」按钮，支持 `Ctrl+Z` / `Ctrl+Y` / `Ctrl+Shift+Z`；
    快照式历史覆盖添加、编辑、删除、合并、Alt 拖动整段、拖段落边界、写入敲击 BPM；最多 100 步；
    撤销 / 重做后下方列表滚动并聚焦到受影响行、右侧表单同步回填；若操作涉及起止时间（时长边界，
    含增删 / 合并 / 拖动 / 拖边界），播放区也选中该段并把播放指针移到该段开头；仅改名称 / bpm / key 时
    播放指针不动。重新打开草稿或新建空白会清空历史；输入框内 `Ctrl+Z` 仍保留浏览器文本撤销。
  - **Shift+滚轮平移步长调小**：每格从视野的 50% 降到 5%。
- `dev/sections_editor_smoke.js` 107 → **113 项**（新增 3 个静态 id + 3 条静态断言：吸附播放指针、
  全局撤销/重做、Shift 平移步长）。
- 浏览器实测（`demo.wav` + `19-auto.sections.txt`）：吸附播放指针 25.10 → 25.00；编辑段 2 尾部
  36→30 后撤销恢复 36、列表聚焦行 1、播放指针 12.50，重做回 30；仅改 BPM 后撤销指针保持 7；
  删除段 3 后撤销恢复行与段 3、播放指针 36.00。
- 文档：README 编辑器小节（吸附开关、撤销/重做、Shift 步长、工具条表格）同步；版本 2.45.0；
  unittest 449 / examples 34 / viewer 冒烟 / GUI 126 不变。

### 验证

- `python dev/run_checks.py` → 六层全过（449 / 34 / viewer / editor 113 / player 78 / GUI 126）。

## [2.44.0] - 2026-12-18

### 新增

- **分段草稿编辑器上下联动**（`lib/tools/sections_editor.html`）：
  - 下方段落列表**双击**某段：暂停时把上方播放指针跳到该段开头；播放中双击不移动指针；
  - 上方播放区（时间轴）**单击**任意位置：暂停时播放指针跳到点击处；播放中点击不跳转
    （仍可选中段落 / 拖选区间 / 拖边界；点在已有区间内部且未拖动也按单击跳转处理）；
  - **Ctrl+点击**段落（时间轴或列表行）：选中该段，下方列表滚动并聚焦到对应行
    （`tr` 增加 `tabindex="-1"` 与 `:focus` 描边），右侧编辑表单同步显示该段数据；不改变播放位置；
  - 新增内部 `seekIfPaused(seconds)` / `locateSectionInList(index)`；键盘 `T`（敲击测速）、`空格`、`Delete` 等原有快捷键不变。
- `dev/sections_editor_smoke.js` 104 → **107 项**（3 条静态断言：列表双击、Ctrl 定位、仅暂停可跳转）；
  浏览器实测（`demo.wav` + `19-auto.sections.txt`）：暂停双击第 2 段 → 0:12.50；播放中双击 → 不跳；
  暂停点击 30 秒处 → 0:30.00 且表单回填段 2；播放中点击 40 秒处 → 不跳；
  Ctrl+点击 40 秒所在段 → 列表行 `focus`（data-index=2）、表单显示段 3、currentTime 不变。
  版本 2.44.0；unittest 449 / examples 34 / viewer 冒烟 / GUI 126 不变。

### 验证

- `python dev/run_checks.py` → 六层全过（449 / 34 / viewer / editor 107 / player 78 / GUI 126）。

## [2.43.0] - 2026-12-18

### 新增

- **分段草稿编辑器加入 BPM 敲击分析（tap tempo）**：位于 `sections_editor.html` 右侧面板底部；
  - 点击大按钮或按 `T` 键跟着节拍敲击（`Space` 仍是播放/暂停；输入框内不触发、按住重复与 <0.15 秒误触忽略）；
  - 取最近 12 次敲击、最近 8 个有效间隔（0.15~3.0 秒，对应 20~400 BPM）；先取间隔中位，
    再用离中位 ±20% 内的间隔求平均，抗一次误敲；停顿超过 3 秒自动重新开始；BPM 显示 1 位小数；
  - 「重置」「填入 bpm」（写上方表单输入框）、「写入选中段」（直接改当前选中段落的 bpm）；
    状态显示已敲次数与参与计算的间隔数；
  - 核心纯函数 `SectionsCore.tapBpm(times)`，UI 只负责计时与按键。
- `dev/sections_editor_smoke.js` 93 → **104 项**：静态 id 检查 3 项 + `tapBpm` 8 项
  （空/单次、120 BPM、80 BPM、离群间隔、过慢/过快间隔、计数）。
- 文档：README 编辑器小节补充快捷键与敲击测速说明；版本 2.43.0；unittest 449 / examples 34 /
  viewer 冒烟 / GUI 126 不变。

### 验证

- `python dev/run_checks.py` → 六层全过（449 / 34 / viewer / editor 104 / player 78 / GUI 126）。

## [2.42.0] - 2026-12-18

### 新增

- **`auto_sections.py` 草稿每段自动附 `bpm` / `key` 元数据**：
  - 边界定稿（按 `--min-confidence` 合并后的最终段）后，逐段调用
    `features_from_source(src, start=…, end=…, full=True)`，取自动检测 BPM 与调性
    （与 `--struct` 省略元数据时的自动判定同源）；静音段不写；
  - 草稿行尾格式 `段 1=0:00.00-0:10.00, bpm=58.2, key=C 大调`，与 `--struct` 解析完全兼容；
    `--json` 的 `sections[]` 同时带 `bpm` / `key` 字段；终端摘要也显示；
  - `--struct` 读入后按段内手动覆盖生效（`tempo_source` / `key_source` 为 `manual`）；
    改边界后需要重跑 auto_sections，或手动同步/删掉旧元数据；
  - 代价：生成草稿时每段多一遍特征提取，长音频会比之前慢一些。
- 新增 `auto_sections.attach_metadata(sections, src)` 可供 API 调用。

### 测试

- `test_auto_sections` 23 → 24：草稿文本与 JSON 都带 `bpm` / `key`、`--struct` round-trip 后
  `tempo_source`/`key_source` 为 `manual` 且 BPM 一致、静音段不写元数据；
- unittest 448 → **449**；examples 19 的检查增加 `bpm=` / `key=` 断言（示例产物 19/20 重新生成）；
  GUI 冒烟 126 项不变；README / API / HANDOFF / dev README 同步；版本 2.42.0。

### 验证

- `python dev/run_checks.py` → 六层全过（449 / 34 / viewer / editor 93 / player 78 / GUI 126）。

## [2.41.1] - 2026-12-18

### 修复

- **`viewer.html` 歌曲地图时间标尺与色块的定位错位**：`.ticks` 原来是五等分 grid + 每格左对齐，
  中间三个标签（25% / 50% / 75% 的时间值，如 `7:37.12 / 15:14.23 / 22:51.35`）实际画在
  20% / 40% / 60% 处，而色块宽度按真实时间比例分配，导致标尺看起来“不等长”。
  改为 `.ticks` 相对定位、各 `span` 绝对定位在 `left: 0 / 25% / 50% / 75% / 100%`
  （中间标签 `translateX(-50%)` 居中，首标签贴左，末标签 `translateX(-100%)` 贴右），
  时间刻度与地图色块位置一一对应。
- `dev/viewer_smoke.js` 增加一条静态回归断言（`.ticks` 必须按 0/25/50/75/100% 绝对定位）；
  viewer 冒烟通过，用 `result3.json` 在浏览器实际渲染确认标尺对齐。
- 版本 2.41.1；unittest 448 / examples 34 / GUI 126 不变。

### 验证

- `python dev/run_checks.py` → 六层全过（448 / 34 / viewer / editor 93 / player 78 / GUI 126）。

## [2.41.0] - 2026-12-18

### 变更（谐波性重做）

- **「谐波性」不再用谱平坦度反推**：旧值 = `1 - axis(flatness, (0, .08, .20, .35, .50))`，真实混音里鼓/镲/
  混响把 20~2000 Hz 填满导致 `flatness` 偏高，`test.mp3` 被标成 0.27，但频谱图满是谐波线。
- 新增 `AudioFeatures.harmonicity`（`audio["harmonicity"]`，audio 48 → **49 键**）：每帧统计
  **谱峰功率占比** = 高于该帧中位幅度 3 倍的局部极大 bin 的功率 / 20~2000 Hz 总功率，再按帧平均
  （`audio_features._peak_power_share`）。实测：白噪声 0.06，合成和声 0.54~0.60，`test.mp3` 片段 0.49~0.52。
- `音色·谐波性` 档位（293 首语料 `data/corpus/audit_harmonicity.json` 校准）：谐波稀疏 <0.34 ·
  谐波偏少 <0.40 · 谐波适中 <0.45 · 谐波清晰 <0.50 · 谐波丰富 ≥0.50（占比 4 / 22 / 26 / 30 / 17%）。
- 坐标/指纹 `AXIS_POINTS["谐波性"] = (0.31, 0.40, 0.445, 0.485, 0.54)`
  （语料 p1/p25/p50/p75/p95 = 0.310/0.398/0.446/0.484/0.540，坐标 p10/p50/p90 = 0.14/0.50/0.90）。
  `test.mp3` 片段 0.49~0.52 → 坐标 0.79~0.89；`result3.json` 重跑后 finalReport 谐波性 0.80（旧 0.27）。
- 谱平坦度移出「谐波性」：改名为 `频谱·频谱平坦度`（`FLATNESS_BANDS`，阈值保持 0.08/0.20/0.35/0.50，
  取值 频谱集中 / 频谱较集中 / 频谱偏平 / 频谱平坦 / 频谱很平），并加入 `TEXTURE_EXCLUDE`；
  `HARMONIC_BANDS` 现在指新谐波性档位。`TEXTURE_NEUTRAL` 的谐波性中性档改为「谐波适中」。
- 音色速写：低谐波性写「谐波结构弱」（原「频谱平坦」），高谐波性仍写「音高清晰」；`noise.wav` 速写变为
  「谐波结构弱，起音不明显，低频偏薄。」
- `corpus_audit` 的物理层统计新增谐波性一栏（`PHYSICAL_BANDS` 9 项：谐波性 + 频谱平坦度 + …）。
- **下游指纹/库模式**：七维指纹仅「谐波性」维度换算法。293 首语料上同/跨 stratum 音色相似度
  p50 0.827 / p90 0.893、≥0.90 命中 16.2% / 8.1%；聚类 0.89 → 32 簇/最大 36（0.88 → 22/36，
  0.90 → 38/25），因此 `library.DEFAULT_THRESHOLDS` 音色 **0.90 → 0.89**（情绪 0.93 不变）。
  `--threshold` 显式传值的行为不变。
- 语料产物：新增 `data/corpus/audit_harmonicity.json`（293 首，v2.41.0，含 harmonicity 与重算后的指纹/统计）；
  `result3.json` 用 2.41.0 重跑（88 段，约 1030 KB；compact 表与 gzip 数字在 README 同步更新）。
- 测试 / 文档：`test_physical` 更新平坦度→频谱平坦度断言并新增谐波性档位、特征与高/低对比测试
  （unittest 446 → **448**）；`test_library`/`test_corpus_audit` 同步 0.89 与 9 项物理档位；
  examples 34 检查更新并通过；GUI 冒烟 126 项不变；README / API / HANDOFF / dev README 同步；版本 2.41.0。

### 验证

- `python dev/run_checks.py` → 六层全过（448 / 34 / viewer / editor 93 / player 78 / GUI 126）。

## [2.40.0] - 2026-12-15

### 变更

- **流水线步骤 4「查看结果」直接显示完整报告 JSON**（`gui.py`）：此前结果区只有一句「报告已生成并保存在
  内存中（… 未落盘）」，旁边的「保存输出…」存下来的也只有这句话，属于多此一举。现在：
  - 分析完成后，下方只读文本框直接显示整份报告 JSON（与内存 / 文件里的报告一致，可复制）；
  - 保存按钮改名为「保存 JSON…」，默认文件名 `报告.json`，保存的就是完整 JSON；
  - 报告来自文件时同样把文件内容读进文本框显示；单曲模式也显示完整 JSON；
  - 「在查看器中打开 / 用播放器跟播」仍经预览服务读取（内存报告不落盘）；步骤 3 输出路径仍可留空。
- README GUI 小节第 4 步、`dev/gui_smoke.py` 同步：新增 3 项断言（步骤 4 文本框可解析为完整 JSON、
  与内存报告逐字一致、单曲模式同样展示 JSON）→ GUI 冒烟 123 → **126 项**；版本 2.40.0；
  其余计数不变（unittest 446 / examples 34 / Node 冒烟 78·93）。

### 验证

- `python dev/run_checks.py` → 六层全过（446 / 34 / viewer / editor 93 / player 78 / GUI 126）。

## [2.39.1] - 2026-12-15

### 修复

- **流水线在报告只留在内存时，点「下一步：提纯 / 导出 →」会误报「还没有结果」**：`_pipe_next` 的
  步骤 4 → 5 判断只检查了 `pipe_result`（文件路径），没有把 `pipe_report_text`（内存报告）算进去。
  现改为 `pipe_result or pipe_report_text`，与步骤 4 的按钮、预览和提纯判断保持一致。
- `dev/gui_smoke.py` 增加 1 项回归：内存报告在步骤 4 调 `_pipe_next()` 应进入步骤 5（不再弹窗）→ 123 项；
  版本 2.39.1，其余计数不变（unittest 446 / examples 34 / Node 冒烟 78·93）。

### 验证

- `python dev/run_checks.py` → 六层全过（446 / 34 / viewer / editor 93 / player 78 / GUI 123）。

## [2.39.0] - 2026-12-15

### 变更

- **GUI 流水线的中间产物不再落盘**（`gui.py`）：
  - 第 2 步草稿（`auto_sections --out -` / `sections_gen` 省略 `--out` 的输出）经 stdout 回填草稿框，
    不写临时文件；
  - 第 3 步分段分析经 `main.py 音频 --struct -` 从**标准输入**读草稿；输出路径留空时使用 `--out -`，
    报告 JSON 从 stdout 收入内存（单曲模式 `--json` 同理）。填了输出路径才直接写文件；
  - 第 4 步报告在内存时，查看器 / 播放器经本地预览服务直接读取内存 JSON 字节
    （`PreviewServer.report_bytes`），不落盘；
  - 第 5 步才主动「导出报告」（写文件）或「提纯」（`compact_json.py - --out …`，stdin → 文件；
    也可对已有文件）；`_pipe_export_report` 负责导出与默认路径（`_pipe_default_out`）。
  - `ProcessRunner` 改为 stdout / stderr 分开读取：stdout（干净的草稿 / JSON）作为回调参数，两路都写进面板；
    `_start(..., stdin_text=...)` 支持把草稿从标准输入喂给子进程；删除 GUI 的临时目录（`tempfile`）与清理逻辑。
  - 工具箱里的「结构化分段」也改用 stdin 传草稿，不再写临时文件。

### 新增（CLI 管道模式，通用能力）

- `main.py --struct -`：从标准输入读结构化分段草稿；
- `main.py --out -`（配合 `--struct`）：JSON 写到标准输出、不写文件；人类可读摘要走 stderr；
- `auto_sections.py --out -`：草稿文本打印到标准输出、不写文件；摘要走 stderr；
- `sections_gen.py` 原本就支持省略 `--out` 打印到 stdout；
- `compact_json.py -` 从 stdin 读纯文本 JSON；`--out -` 输出到 stdout、不写文件（不与 `--gzip` 同用）；
  stdin 且未给 `--out` / `--out -` 时报错（退出码 2）。

### 测试

- unittest 441 → **446**：`test_cli` 2 项（`--struct -` 从 stdin、`--out -` JSON 走 stdout）、
  `test_auto_sections` 1 项（`--out -` 不落盘）、`test_compact_json` 2 项（stdin→stdout、stdin 缺输出报错）；
- `dev/gui_smoke.py` 105 → **122 项**：内存报告（无文件、无默认文件）、内存预览路由、直接从内存提纯（不先导出）、
  主动导出、单曲模式内存报告 + 导出、sections_gen / auto_sections stdout 回填且不留文件；
- 文档：README（GUI 小节、CLI 表、auto_sections / compact_json 小节）、dev/README、HANDOFF、API.md 同步；
  版本 2.39.0；examples 34 / Node 冒烟 78·93 不变。

### 验证

- `python dev/run_checks.py` → 六层全过（446 / 34 / viewer / editor 93 / player 78 / GUI 122）。

## [2.38.0] - 2026-12-15

### 变更

- **GUI 主界面改为「流水线」**（`gui.py`）——把原来并排的六个工具标签页收进顶层第二个标签页
  **「工具箱（全部命令）」**，默认页变成按步骤推进的 5 步流水线，前一步的结果自动带进下一步：
  1. **选音频**：选文件（或「用示例跑一遍」= `demo.wav` + 3 段草稿），显示文件名 / 大小；
  2. **分段草稿**：自动分段（`auto_sections` 的最短段长 / 新颖度 / 置信门槛）、按乐段生成
     （`sections_gen` 的时长 / BPM / 拍号 / 小节数 / 标题）、手写或加载草稿；也可勾选
     「不分段，整首分析」直接走单曲报告；草稿框可编辑 / 保存；
  3. **分析**：分段 → `main.py 音频 --struct 草稿 --out 输出.json`（可带 `--whole` /
     `--strict-sections` / `--bpm` / `--key`）；单曲 → `main.py 音频 --json`（整首或前 N 秒；
     GUI 把 stdout 的 JSON 写到输出路径）；底部主按钮在步骤 3 变为「开始分析」；
  4. **查看结果**：成功后自动跳到本步，可「在查看器中打开」「用播放器跟播（音频 + 报告）」
     「打开分段草稿编辑器」「打开输出所在文件夹」；
  5. **提纯 / 导出**：对刚生成的 JSON 跑 `compact_json.py`（full / lean / mini、gzip、pretty），
     可在查看器打开提纯结果；「重新开始」清空整条流水线。
- 顶层标签页现在只有两个：`流水线`、`工具箱（全部命令）`；工具箱里的六个页面与全部参数保持原样
  （批量分析 / 相似度 / 库模式 / 两个草稿工具 / 提纯与审计 / 网页工具），与流水线调用同一套命令。
- 子进程回调改为携带完整 stdout（`callback(code, output)`），单曲模式的 JSON 落盘与 `--struct`
  输出摘要都靠它；后台执行器（线程 + `subprocess.Popen`）不变。
- `dev/gui_smoke.py` 扩到 **105 项**：顶层两页 + 工具箱 6 页 + 流水线 5 步与控件；流水线端到端
  （示例填入 → 步骤 3 分析 → 自动进入步骤 4 → 提纯 mini → 重新开始）、单曲模式（隐藏分段选项、
  stdout JSON 落盘可解析）、`sections_gen` 生成草稿自动回填。
- README「桌面 GUI：gui.py」小节按流水线重写；dev/README、HANDOFF、API.md 基线、run_checks 同步；
  版本 2.38.0；unittest 441 / examples 34 / Node 冒烟 78 / 93 均不变。

### 验证

- `python dev/run_checks.py` → 六层全过（441 / 34 / viewer / editor 93 / player 78 / GUI 105）；
- 原生 Windows 平台离屏截图确认流水线步骤条、步骤 1 与步骤 3 页面布局和中文显示正常。

## [2.37.0] - 2026-12-15

### 新增

- **桌面 GUI：`gui.py`**（根目录；PyQt5 是唯一可选依赖，核心库仍是纯标准库）。六个标签页覆盖
  项目全部命令与工具；所有按钮都调用 `lib/main.py` 或 `lib/tools/*`（与 CLI 同参数、同输出）：
  - **1 单曲 / 批量分析**：`main.py` 全部参数——文本 / JSON / Markdown、`--seconds` / `--full` /
    `--start` / `--end`、`--bpm` / `--key`、`--segments`、`--demo`、裸 PCM 三项
    （`--raw-format` / `--raw-rate` / `--raw-channels`）、`--decoder`、`--no-transcode`；文件 / 目录列表；
  - **2 结构化分段**：草稿文本编辑器（加载 / 保存 / 示例草稿）+ `--struct`（`--out`、`--whole`、
    `--strict-sections`、BPM / 调性），完成后可一键「在查看器中打开」「用播放器打开」；
  - **3 相似度 / 库模式**：`--similar`（timbre / mood / JSON）与 `library.py` 全部选项
    （扫描路径、`--from-index`、`--by`、`--threshold`、`--seconds` / `--full`、`--bpm` / `--key`、
    `--out` / `--csv` / `--m3u`）；
  - **4 分段草稿工具**：`sections_gen.py` 与 `auto_sections.py` 的全部选项；生成的草稿可一键送进
    「结构化分段」；
  - **5 JSON 提纯 / 审计**：`compact_json.py`（full / lean / mini、gzip、pretty）、`tag_audit.py`、
    `corpus_audit.py`、`make_demo_audio.py`；
  - **6 网页工具**：系统浏览器打开 `viewer.html` / `player.html` / `sections_editor.html`；前两个经
    `127.0.0.1` 临时 HTTP 服务自动带当前报告 / 音频（关闭窗口停服）；另可直接打开 README / API / CHANGELOG。
  - 子进程在后台线程运行（`subprocess.Popen`；不用 QProcess），输出逐行实时写入各页文本区、可保存。
    `build_*_args` 是不依赖 Qt 的纯函数。
  - `player.html` 增加 URL 参数：`?audio=…&report=…`（fetch 后走原有 loadAudio / loadJson），
    配合 GUI 的「用播放器打开」；`viewer.html` 沿用已有的 `?src=`。
- **`dev/gui_smoke.py`**：offscreen Qt 冒烟 66 项——13 个拼参函数、6 个标签页与关键控件、真跑一次
  单曲分析（`--seconds 4`）与一次 `--struct` 分段（`examples/audio/demo.wav` + 3 段草稿）、以及
  本地预览服务的报告 / 音频 / HTML 路由与播放器 URL 参数。没有 PyQt5 时打印跳过（退出码 0）。

### 变更

- `dev/run_checks.py` 增加第六层 `gui`（`needs_qt`，没有 PyQt5 记 SKIP），`--only` 支持 `gui`；
  描述改为“三个浏览器冒烟与 Qt GUI 冒烟”。
- README 增加「桌面 GUI：gui.py」小节，根目录树、dev 树、测试命令同步；把 PyQt5 写成唯一可选依赖
  （顶部“依赖：无”旁注明只有 `gui.py` 需要）。dev/README 表格、HANDOFF、API.md 基线、CHANGELOG 同步。
- 版本 2.37.0；测试数不变（441 项 unittest；示例 34 条；三个 Node 冒烟 78 / 93 不变；GUI 冒烟 66 项）。

### 验证

- `python dev/run_checks.py` → 六层全过（441 / 34 / viewer / editor 93 / player 78 / GUI 66）；
- 原生 Windows 平台离屏截图确认第 1 页布局与控件文字正常；
- 浏览器实测 `player.html?audio=/examples/audio/demo.wav&report=/examples/output/10-struct.json`：
  自动载入 3 段报告与音频，currentTime 拖到 15 s 面板变为「主歌」；
- 说明：本机环境中 QProcess 无法拿到子进程 stdout（cmd / python 都为空），所以 GUI 的子进程执行器
  改用后台线程 + `subprocess.Popen`；相关原因已写在 `ProcessRunner` 的注释里。

## [2.36.0] - 2026-12-15

### 新增

- **跟播播放器 `lib/tools/player.html`**（单文件、零依赖、支持明暗主题）：
  - 接收一个音频文件 + 一份分段分析 JSON；自绘播放/暂停、进度滑块、时间与**段落地图**
    （每段一个色块：颜色 = 主导情绪、宽度 = 时长，位置按真实时间轴排）；
  - 播放（拖动或自动）进入哪一段，下方「当前段落」就切换成那一段的分析：效价 / 唤醒度 /
    能量 / 强度 / 置信度、音色速写与质地标签、六维条形图、情绪 / 场景标签、标签分布、情绪构成、
    描述特征（含 `频谱` / `信号` 两组物理描述）、该段音频特征、可展开的原始 JSON；
  - 点段落地图色块跳转并开始播放；段间空隙 / 超出末段时显示"当前不在已标注段落内"、下一段起点与空隙列表；
  - 支持 `--struct` 分段文档、任意单曲报告（整首当作一段）、`compact_json.py` 的 lean / mini 档
    （缺字段的区块自动省略）；区间取 `analysis[*].range`，缺失时回退 `report.audio.segment_start/end`；
    按左闭右开查找当前段，重叠时取开始较晚者；
  - 纯逻辑在 `#core` 的 `PlayerCore`（`formatClock` / `parseRange` / `parseDocument` / `sectionAt` /
    `nextSection` / `findGaps`），UI 在 `#ui`；文件拖入按 MIME / 扩展名分流到音频或 JSON。
- **`dev/player_smoke.js`**：静态自包含检查（无外链、关键控件 id、`#ui` 语法与引用 id 存在）
  + `#core` 的 40 余项纯逻辑断言（时间格式、区间四种分隔符、乱序重排、range 回退、缺区间计数、
  单曲报告、边界/空隙/重叠取值、nextSection、findGaps）+ 可选真实产物（`result3.json` / `14-whole.json`）；
  本次运行 78 项（带 result3.json）。

### 变更

- `dev/run_checks.py` 增加第五层 `player`（`node dev/player_smoke.js result3.json`，78 项），
  `--only` 支持 `player`；描述改为三个浏览器冒烟。
- README 新增「跟播播放器：player.html」小节、目录树与测试命令；examples/README 第 8 节改为三个 HTML 工具；
  dev/README 表格加 `player` 层与冒烟脚本；HANDOFF（树、已完成条目、常见命令）同步；版本 2.36.0。
- 测试数量不变（441 项 unittest；示例 34 条）。

### 验证

- `python dev/run_checks.py` → 五层全过（441 / 34 / viewer 冒烟 / 编辑器冒烟 93 / 播放器冒烟 78）；
- 真实浏览器流程：载入 `examples/audio/demo.wav` + `examples/output/10-struct.json`，
  切到 15 s 显示「主歌」、40 s 显示「尾声」，播放时进度与当前段同步；
- 修正一个页面级问题：补 `link rel="icon" href="data:,"` 避免浏览器请求 favicon 产生 404 控制台噪音。

## [2.35.0] - 2026-12-15

### 物理层语料分布校准

- 在 293 首真实曲目（每首前 60 秒；`data/corpus/audit_physical.json`，由 `corpus_audit.py` 产出）上
  检查了八个物理测量的分布与档位占比，按分位调整四张档位表（`lib/mood/descriptors.py`）：

  | 描述 | 原阈值 → 新阈值 | 原档位占比 → 新档位占比 |
  | --- | --- | --- |
  | 谱峰密度 | 8 / 20 / 60 → 30 / 60 / 120 | 0/2/43/54 → 9/38/42/12 |
  | 音级分散度 | 0.40 / 0.70 / 0.85 → 0.92 / 0.97 / 0.99 | 0/0/1/99 → 9/36/41/15 |
  | 安静帧平坦度 | 0.10 / 0.25 → 0.30 / 0.50 | 1/10/89 → 24/49/28 |
  | 削波 | 0.05% / 0.5% → 0.005% / 0.05% | 99/1/0 → 94/6/1 |
  | 谐波性 | 保持 0.08 / 0.20 / 0.35 / 0.50 | 0/5/34/39/21（与六维坐标 / 指纹锚点绑定，低频档在真实混音里本来就少） |
  | 峰值 / 直流偏移 / 静音比例 | 保持 | 18/45/37；98/1/0；95/4/0（分布已合理，缺陷类保持稀疏） |

  语料分位等细节见 README「物理层语料校准（2.35.0）」一节。

### 变更

- `corpus_audit.py`：`measure()` 增加 `clipping_ratio` / `peak_dbfs` / `dc_offset` / `silence_ratio` 四个
  逐首字段；`overall.physical` 给出八个测量的分位（`stats`）与当前档位占比（`bands`）；
  文字表新增「物理描述分布」与两行分位；docstring 补第 4 个问题。
- 新增语料产物 `data/corpus/audit_physical.json`（293 首，版本 2.35.0）。
- 测试：`tests/test_corpus_audit.py` 新增 1 项（物理汇总字段与档位占比之和为 1）→ 总数 440 → **441**；
  `tests/test_physical.py` 阈值用例同步新档位。
- README（档位表、校准小节、示例输出里的 `音级集中`）、API.md、dev/README、dev/run_checks.py、
  HANDOFF 同步；版本 2.35.0。

### 验证

- `python dev/run_checks.py` → 四层全过（441 / 34 / viewer 冒烟 / 编辑器冒烟 93）。

## [2.34.0] - 2026-12-15

### 退役

- **「噪声」标签整体退役**：不再有「谐波清晰 / 略显噪声 / 噪声明显 / 噪声性为主」的噪声词档位、
  形态括注、`noise_form()`、`NOISE_FORMS` / `NOISE_FORM_MIN_FLATNESS`，以及速写里的「噪声感明显」。
  原先被打包成一个词的职能拆给一组物理描述，各自有测量值与阈值：

  | 组 | 描述项 | 档位 |
  | --- | --- | --- |
  | 音色 | 谐波性（谱平坦度） | 谐波清晰 / 谐波为主 / 频谱偏平 / 频谱平坦 / 频谱很平 |
  | 频谱 | 谱峰密度 | 谱峰稀疏 / 谱峰中等 / 谱峰较密 / 谱峰密集 |
  | 频谱 | 音级分散 | 音级集中 / 音级较集中 / 音级较分散 / 音级分散 |
  | 频谱 | 安静帧平坦度 | 安静处干净 / 安静处偏平 / 安静处平坦 |
  | 信号 | 削波 / 峰值 | 无削波 / 轻微削波 / 明显削波；余量充足 / 接近满幅 / 贴顶 |
  | 信号 | 直流偏移 / 静音比例 / 声道 | 正常 / 有偏移 / 偏移明显；几乎无静音 / 有静音段 / 静音段较多；单声道 / 立体声 |

- 音色速写对应分句改为「频谱平坦」；`timbre_summary(axes)` 去掉 2.33 临时加的 `noise` 参数。
- `TEXTURE_EXCLUDE` 增加 `频谱` / `信号` 两组（与「和声·调性」一样不进质地标签）；
  `TEXTURE_NEUTRAL` 的谐波性中性档改为「谐波为主」。
- 效价公式里的过零项改名「粗糙度」（`VALENCE_ROUGH_WEIGHT` / `rough_signal`），数值不变。

### 新增

- **`AudioFeatures` 四个物理测量**（并写入 `to_dict()`）：

  | 字段 | 含义 |
  | --- | --- |
  | `clipping_ratio` | 达到满幅（±99.9%）的样本占比 |
  | `peak_dbfs` | 样本峰值 dBFS |
  | `dc_offset` | 样本均值（[-1, 1] 尺度） |
  | `silence_ratio` | 低于 −60 dBFS 的包络帧占比 |

  在 `features_from_source` 里对原始声道样本（分析区间）遍历一遍得到前三个；`report.audio` 键数 44 → 48。

### 测试与示例

- 删除 `tests/test_noise_form.py`（13 项），新增 `tests/test_physical.py`（15 项：各物理描述档位、
  无「噪声」词断言、速写措辞、削波 / 直流 / 静音 / 样音端到端）→ 总数 438 → **440**；
- `tests/test_granular.py` 起音取值断言改为按名称查找（不再假设起音是最后一项）；
- examples 34 改为「物理描述」断言（`noise.wav` → 频谱很平 / 谱峰密集 / 音级分散 / 安静处平坦，
  且输出无「噪声」字样）→ 仍为 34；
- README 特征表、描述层说明、输出示例、已知局限，examples/README、API.md、dev/README、HANDOFF 同步。

### 验证

- `python dev/run_checks.py` → 四层全过（440 / 34 / viewer 冒烟 / 编辑器冒烟 93）。

## [2.33.0] - 2026-12-15

### 新增

- **「噪声」按声学形态细分**（原先平坦度 ≥ 0.35 一律叫「噪声性为主」）：

  | 形态 | 判定（优先级从上到下） | 含义 |
  | --- | --- | --- |
  | 宽带噪声 | `key_corr < 0.60`，或谱峰 ≥ 100 且音级分散度 ≥ 0.95 | 调性结构丢失，听感上是噪声 |
  | 底噪型 | `frame_dynamic_db ≥ 12 dB` 且 `floor_flatness ≥ 0.25` | 安静处也噪：底噪 / 录音噪点 |
  | 多声源叠加 | `chroma_entropy ≥ 0.85` 且 `peak_count ≥ 18` | 音级被占满、谱峰密：多声部 / 多乐器叠加 |
  | 谐波复杂 | 其余（平坦度 ≥ 0.20、音级集中、谱峰少） | 波形 / 泛音本身复杂 |
  | （不细分） | 平坦度 < 0.20（谐波清晰 / 略显噪声） | 还不到噪声档位 |

  形态写在 `谐波性` 的取值里（如 `噪声性为主（多声源叠加）`），并同步进 `timbre_summary`
  （`噪声感明显（宽带噪声）`）、质地标签与 viewer 详情。**这是声学形态的启发式分类，不是成因断言**；
  阈值按合成素材先定，`lib/tools/dev/corpus_audit.py` 的逐首输出补上了这些测量，重跑语料审计后可再校准。
- **`AudioFeatures` 新增三个测量**（并写入 `to_dict()`）：

  | 字段 | 含义 |
  | --- | --- |
  | `peak_count` | 每帧 20~2000 Hz 内高于帧峰值 3% 的局部极大值个数（谱峰数/帧） |
  | `floor_flatness` | 最安静 20% 帧的谱平坦度（底噪线索） |
  | `chroma_entropy` | 归一化 chroma 的熵 / log(12)：0 = 单一音级，1 = 十二音级均匀 |

  `lib/tools/dev/corpus_audit.py` 的 `measure()` 同步输出这四个字段（`flatness` 之外新增三项）。

### 变更

- `mood.descriptors` 新增 `noise_form(features)` 与常量 `NOISE_FORMS` / `NOISE_FORM_MIN_FLATNESS`；
  `timbre_summary(axes, noise=None)` 增加可选形态参数（不传时行为与旧版一致）；`__all__` 增加 `noise_form`。
  指纹七维、情绪公式、`HARMONIC_BANDS` 分档边界均未改动。
- examples 新增 34 条（`noise.wav` → 断言 `谐波性` 取值带 `（宽带噪声）`），总数 33 → **34**；
  README 加「噪声形态」说明与特征表三行、examples/README、API.md、dev/README、HANDOFF 同步。

### 验证

- `tests/test_noise_form.py`：13 项（四种形态与阈值边界、描述项取值与证据、速写括注、端到端噪声 / 纯音）
  → 总数 424 → **438**；
- `python dev/run_checks.py` → 四层全过（438 / 34 / viewer 冒烟 / 编辑器冒烟 93）。

## [2.32.0] - 2026-12-14

### 新增

- **`lib/tools/compact_json.py`：分析产物的 JSON 提纯 / 压缩工具**（纯标准库、确定性）：

  ```bash
  python lib/tools/compact_json.py 报告.json                          # 默认 lean，写 报告.compact.json
  python lib/tools/compact_json.py 报告.json --profile mini --out 小.json
  python lib/tools/compact_json.py 报告.json --gzip                   # 写 报告.compact.json.gz
  python lib/tools/compact_json.py 报告.json --profile full --pretty  # 字段不动，只保留缩进
  ```

  - 三档 `--profile`：`full`（字段一个不动，只去掉缩进空白）、`lean`（默认：每个报告去掉
    `descriptors` / `stats` / `segments`，`audio` 去掉 `cues` / `chroma`）、`mini`（只要结论：
    报告只留核心字段，`finalReport` 另保留 `sections` / `coverage` / `total_duration` / `contrast` /
    `highlights` / `label_distribution` / `tag_weights` / `tag_groups` / `polarities` /
    `dimension_confidence`，文档级去掉 `wholeReport` / `reconcile`）；
  - `--gzip` 再压一层（`mtime=0`，同输入同字节）；输入本身是 `.json.gz` 也能直接读；
  - 支持单曲报告、报告数组、`--struct` 分段文档三种形态；默认输出 `<原名>.compact.json(.gz)`；
  - **`lean` / `mini` 产物仍能被 `lib/tools/viewer.html` 正常渲染**（用 viewer 冒烟验过
    `result3.json` 的三个档位：`tr=89 seg=88 svg=2`）；
  - 终端打印档位 / 形态 / 原始 KB → 输出 KB（压缩百分比）/ 已写入。

  **实测 `result3.json`（88 段，818.5 KB）**：`full` 445.7 KB（-45%）、`lean` 235.1 KB（-71%）、
  `mini` 134.3 KB（-84%）；叠 `--gzip` 后分别为 47.3 / 27.4 / 16.6 KB（-94% / -97% / -98%）。

- `tests/test_compact_json.py`：13 项测试（档位裁剪、不改原对象、三种形态、编码确定性、
  CLI 默认输出 / `--gzip` 往返 / 读 gzip 输入 / `--pretty` / 非法输入返回 2），总数 411 → **424**。
- examples 新增 32/33 两条（`lean` 提纯、`mini + gzip`），总数 31 → **33**；README 加
  「JSON 提纯与压缩」一节，examples/README、API.md、dev/README、HANDOFF 同步。

### 验证

- `python dev/run_checks.py` → 四层全过（424 项单元 / 33 条示例 / viewer 冒烟 / 编辑器冒烟 93）；
- `node dev/viewer_smoke.js` 对 `lean`、`mini`、`full` 三份产物均通过。

## [2.31.0] - 2026-12-14

### 变更

- **`auto_sections.py` 的 `--min-confidence` 默认值从 `0`（全量导出）改为 `0.15`**：
  默认就把置信度低于 0.15 的弱边界并掉（与 README 的「经验门槛」表一致：31 分钟曲目 76 个边界
  在 0.15 下保留约 55 段，是日常草稿的推荐起点）；想全量导出仍可显式传 `--min-confidence 0`。
  新增常量 `DEFAULT_MIN_CONFIDENCE = 0.15`，帮助文案同步；顺带修掉 `--help` 里
  `lib/lib/tools/auto_sections.py` 的笔误。
- **`corpus_audit.py`、`tag_audit.py`、`make_demo_audio.py` 移到 `lib/tools/dev/`**（与 `synth.py` 一起）：
  它们属于开发/审校类工具，不混进 `lib/tools/` 的日常外围工具（那里留 `sections_gen` / `auto_sections` /
  `library` / `viewer.html` / `sections_editor.html`）。
  - 引导路径多上溯一级（`LIB` = 三级，`ROOT` = 四级），`ROOT/data` 默认路径不变；
  - 导入改为 `from tools.dev import corpus_audit, tag_audit, make_demo_audio`；
  - `tests/test_corpus_audit.py`、`tests/test_tags.py`、`examples/run_examples.py`（22/23 条）、
    `examples/py/api_tools.py` 与各自 usage 文案同步。
- README / HANDOFF / API.md / examples/README / dev/README 的目录树与命令同步。

### 验证

- `python lib/tools/auto_sections.py examples/audio/demo.wav` → 默认门槛 0.15，弱边界
  0:27.50（置信 0.03）被合并，输出显示「置信门槛 0.15」；
- 受影响的 51 项测试（test_auto_sections / test_corpus_audit / test_tags）通过；
- `python dev/run_checks.py`：四层全过（411 / 31 / viewer 冒烟 / 编辑器冒烟 93）。

## [2.30.0] - 2026-12-14

### 新增

- **三个 Python API 示例**（`examples/py/`，进 `run_examples.py` 的 29–31 条，示例总数 28 → **31**）：
  - `api_core.py`：`mood.__all__` 全部 13 个名字——`analyze_audio`（`max_seconds` / `start` / `end` /
    `segments` / `bpm` / `key` / `title`）、`extract` / `read_audio` / `analyze_features`、裸 PCM（`raw`）、
    `parse_sections` / `load_sections` / `analyze_sections`（`strict` 抛 `SectionError`、`whole=True` 对账且
    `finalReport` 不变）、`compose` / `tags_for` / `PROTOTYPES`、`mood.descriptors` 的函数式入口、
    `mood.report.to_dict` / `render_text` / `render_markdown` / `render_json`；
  - `api_similarity.py`：`fingerprint` / `emotion_vector` / `vectors` 的 `of` / `similarity` /
    `differences` / `rank`，并验证「特征、报告对象、JSON 字典三种入口得到同一份指纹」与
    「无公共维度返回 `None`」；
  - `api_tools.py`：`lib/tools` 五个工具的函数式入口（`plan_sections→render`、`scan→cluster→build_index`
    并写出索引/CSV/M3U、`prune_boundaries`/`render_text`/`build_document`、`match`/`measure`、`tag_audit`
    `load_document→audit→render_text`）与 `tools.dev.synth` 合一条 7 秒素材再分析。
- `run_examples.py` 加了对应的三条断言（检查输出标记与 `examples/output/31-tools-*` 产物）；
  README / examples/README / dev/README / API.md 的示例数量与说明同步。

### 验证

- `python examples/run_examples.py` → **31/31 通过**；`python dev/run_checks.py` → 四层全过。

## [2.29.0] - 2026-12-14

### 新增

- **`API.md`：Python API 参考**。内容：
  - 导入方式（没有 pyproject，用 `sys.path` / `PYTHONPATH=lib`，并注明未打包的现状）；
  - `mood.__all__` 13 个顶层名字的签名、返回值与用途；
  - 参数语义：分析窗口优先级（`start/end` > `full` > `max_seconds` > 默认 60 秒）、
    `bpm`/`key` 手动覆盖与"段内 > 参数 > 自动"、`raw`/`decoder`/`allow_transcode`、`analyze_features` 的 `scope`；
  - 返回结构：`MoodReport` 字段分组与 `mood.report.to_dict` 顶层键、`audio` 的 41 个键、
    `AudioFeatures` 字段、`WavSource` 属性、分段文档（`analysis` / `finalReport` / `coverage` / `whole` / `strict`）；
  - 子模块 API：`fingerprint` / `emotion_vector` / `vectors`、`descriptors`、`emotion`、`audiofile`、`sections`、异常树；
  - `lib/tools/` 6 个工具的函数式入口（含两步式用法：`plan_sections → render`、`scan → cluster → build_index`）；
  - 典型流程示例与限制（无 pip、`tools` 顶层包名、`main(argv=None)` 是 CLI 入口等）。
- README 目录树与「作为库使用」一节加了指向 `API.md` 的链接；`examples/README.md` 第 6 节同步；
  HANDOFF 目录树与版本号同步。

### 验证

- 按 API.md 的代码示例实测（`analyze_audio(bpm=96, key="Am")` → `manual manual`、
  `analyze_sections(..., whole=True)` → `reconcile.agreement`、`fingerprint.rank` / `emotion_vector.rank` 正常）；
- `python lib/main.py --version` → 2.29.0；版本敏感的三个测试模块通过。

## [2.28.0] - 2026-12-14

### 变更

- **项目目录改名为 `music-mood-analysis`**（kebab-case、小写 ASCII，符合常见仓库/目录命名规范），
  原名为 `音乐情绪分析`。目录内结构不变（`lib/main.py` + `lib/mood/` + `lib/tools/`，
  根下 `dev/`、`tests/`、`examples/`、`data/`、文档与素材）。
- README 目录树的根名同步；HANDOFF 的版本号与快照名同步。

### 验证

- `python dev/run_checks.py`：四层全过（411 / 28 / viewer 冒烟 / 编辑器冒烟 93）。

## [2.27.0] - 2026-12-14

### 变更

- **`synth.py` 移入 `lib/tools/dev/synth.py`**（原来在根 `dev/synth.py`）。
  它是测试与示例共用的音频合成工具，跟着 `lib` 走；又因为它不是外围工具，
  所以单独收在 `lib/tools/dev/` 下，不混进 `lib/tools/` 那一层用户工具链。
- 导入路径：15 个测试文件、`examples/make_assets.py`、`lib/tools/make_demo_audio.py`
  的 `from dev.synth import` 全部改成 `from tools.dev.synth import`；
  `lib/tools/make_demo_audio.py` 的引导改为插入 `lib`（`LIB = 上两级 / ROOT = 再上一级`）；
  `examples/make_assets.py` 也插入 `lib` 后导入。
- 根 `dev/` 现在只剩 `run_checks.py` 与两个冒烟脚本，`dev/__init__.py` 删除（不再有可导入的模块）。
- 文档同步：README / HANDOFF 目录树（`lib/tools/dev/synth.py`）、dev/README、
  examples/README 的素材说明。

### 验证

- `python dev/run_checks.py`：四层全过（411 / 28 / viewer 冒烟 / 编辑器冒烟 93）。
- `python lib/main.py --version`、`from tools.dev.synth import chord_track`、
  `from tools import make_demo_audio` 均正常。

## [2.26.0] - 2026-12-14

### 变更

- **再收一层目录**：`main.py`、`tools/`、`viewer.html` 全部并入 `lib/`——
  - `main.py` → **`lib/main.py`**（入口变为 `python lib/main.py ...`）；
  - `tools/` → **`lib/tools/`**，`viewer.html` → **`lib/tools/viewer.html`**；
  - `lib/` 现在是一份可整体拷走的东西：`lib/main.py` + `lib/mood/` + `lib/tools/`。
  项目根只剩 `dev/`、`tests/`、`examples/`、`data/`、`archive/`、`_trash/` 与文档/素材。
- 导入路径随之调整：
  - `lib/tools/*.py` 的引导改为「`LIB = 上两级`、`ROOT = 再上一级`」，`corpus_audit` 与
    `make_demo_audio` 的 `<项目根>/data` 路径不变；工具的 usage 文案与生成的草稿注释头也改成 `lib/tools/...`；
  - `lib/main.py` 把 `lib/` 自己放进 `sys.path`（`python lib/main.py` 从任何目录都能跑）；
  - `dev/viewer_smoke.js`、`dev/sections_editor_smoke.js` 改为读 `lib/tools/*.html`；
  - `examples/run_examples.py` 里的 28 条命令改成 `lib/main.py` / `lib/tools/*.py`；
  - `tests/__init__.py` 不变（仍把 `lib` 放进 `sys.path`），unittest 命令照旧。
- 文档同步：README / HANDOFF 的目录树（`lib/` 下含 `main.py`、`mood/`、`tools/` 与 `viewer.html`）、
  examples/README、dev/README、ROADMAP 里的路径与命令。

### 验证

- `python dev/run_checks.py`：四层全过（411 / 28 / viewer 冒烟 / 编辑器冒烟 93）。
- 手工验过：`python lib/main.py --version` / `--demo`、在别的目录下跑 `python ..\lib\main.py`、
  `lib/tools/` 下六个工具的 `--help` 与实际运行。

## [2.25.0] - 2026-12-14

### 变更

- **目录结构调整**：项目根从 `音乐情绪分析-v2.13.1` 改名为 **`音乐情绪分析`**，
  核心分析库移入 **`lib/mood/`**（`lib/` 只放核心代码，可单独拷走复用）。
  项目根保留：`main.py`（入口）、`tools/`、`dev/`、`tests/`、`examples/`、`data/`、`archive/`、
  `viewer.html`、文档（README / HANDOFF / ROADMAP / CHANGELOG）与素材（`result3.json`、
  `test.mp3`、`_test.sections.txt`）、`_trash/`。
- 入口与导入路径：
  - `main.py` 先把自己同级的 `lib/` 加进 `sys.path` 再调 `mood.cli`（`python main.py ...` 用法不变）；
  - `tools/*.py` 与 `examples/py/library_usage.py` 改为插入 `<项目根>/lib`；
  - **`tests/__init__.py`** 负责把 `lib` 放进 `sys.path`，所以
    `python -m unittest discover -s tests -t .` 照旧可跑（不必设 `PYTHONPATH`）；
  - `lib/mood/cli.py` 的 `_sample_dirs()` 上溯三级定位 `<项目根>/data`（`--demo` 仍能找到样例）。
- 文档同步：README 目录结构树（`lib/mood/`）、「作为库使用」一节补了把 `lib` 放进 `sys.path`
  的说明、HANDOFF 的目录树与历史引用、ROADMAP 与 examples/README 里的路径。

### 验证

- `python dev/run_checks.py`：四层全过（411 项单元测试 / 28 条示例 / viewer 冒烟 / 编辑器冒烟 93 项）。
- 逐个手工验了入口与工具：`python main.py --version`、`--demo`、`tools/sections_gen.py`、
  `tools/library.py`、`tools/tag_audit.py`、`tools/auto_sections.py`、`tools/corpus_audit.py`、
  `examples/py/library_usage.py`。

## [2.24.0] - 2026-12-13

### 新增

- **`dev/run_checks.py`：一条命令跑完全部测试**（`python dev/run_checks.py`）：
  单元测试 → 28 条功能示例 → viewer 冒烟 → 编辑器冒烟。逐层打印结果与耗时，
  某层失败时打印它的输出尾部并返回退出码 1；`--only unittest,editor` 可以单独复跑，
  没有 Node.js 时后两层记 SKIP（不算失败，但汇总里会写明）。

### 修复

- **viewer 冒烟长期失败**（`viewer.html` 与 `dev/viewer_smoke.js` 的口径不一致），现在全绿：
  - 面板命名对齐文档：`时间轴` → **`歌曲地图`**，`覆盖告警` → **`覆盖口径`**（README 与冒烟都用的这两个名字）；
  - **覆盖口径面板不再被隐藏**：之前"没有重叠也没有空隙"时整块 panel 直接返回 null，
    恰恰是 README 承诺"严格分区时显示覆盖率 100%"的场景看不到；现在总是显示覆盖率、覆盖时长与
    "无重叠、无空隙"，并补上 `out_of_order` 提示；
  - 单曲报告那条 `details > 5` 的断言改成了 `details >= 2`（单曲页现在是一整块面板 + 原始 JSON，
    不再是一摞可折叠块；断言注释里写明了原因）。

### 验证

- `python dev/run_checks.py` → 四层全过；`node dev/viewer_smoke.js result3.json` 在真实产物上也通过
  （tr=89 / seg=88 / svg=2）。
- 反过来用 `examples/output/12-overlap.json` 验了覆盖口径面板（有重叠/空隙的情况）。

## [2.23.0] - 2026-12-13

### 变更

- **测试/开发工具从 `tools/` 拆到 `dev/`**：`tools/` 只留用户与分析工具链
  （`sections_gen` / `auto_sections` / `corpus_audit` / `tag_audit` / `library` /
  `make_demo_audio` / `sections_editor.html`），新的 `dev/` 放开发与测试基础设施：

  | 移出 | 现在 | 谁在用 |
  | --- | --- | --- |
  | `tools/synth.py` | `dev/synth.py` | 411 项 unittest、`examples/make_assets.py`、`tools/make_demo_audio.py` |
  | `tools/viewer_smoke.js` | `dev/viewer_smoke.js` | 开发时手动跑 |
  | `tools/sections_editor_smoke.js` | `dev/sections_editor_smoke.js` | 开发时手动跑 |

  约定写进 `dev/README.md`：`dev/` 不 import `mood`（`synth.py` 只依赖标准库），
  这样测试基础设施不会反过来依赖被测代码；合成音频仍然可复现。
- 15 个测试文件的 `from tools.synth import` 改为 `from dev.synth import`；
  `tools/make_demo_audio.py` 与 `examples/make_assets.py` 同步；
  README / HANDOFF / examples 文档里的命令与目录树一并更新（CHANGELOG 里的历史命令保留原样）。

### 验证

- 411 项单元测试、28 条 examples、`node dev/sections_editor_smoke.js`（93/93）全部通过。
- 目录跑完后再清一次 `__pycache__`（`dev/` 下新增的那个也一并移走）。

## [2.22.1] - 2026-12-13

### 新增

- **`ROADMAP.md`**：开放接口 / 自定义情绪规则的路线评估（基线 2.22.0）。含现状盘点
  （110 个模块级常量里约 55 个属于规则、8 个模块 40 处调用点）、三档距离估算、A–H 工作项、
  分期建议、验收标准、明确不做的清单，以及一份**默认值即当前常量**的 ruleset JSON 草案。

### 清理

- 删掉没有调用者的定义：`mood/wavfile.read_wav`、`descriptors.DYNAMIC_BANDS`（2.13.0 拆分动态后留下的
  兼容别名）、`tests/test_formats.py` 的 `write_temp`。
- `mood/sections.py` 去掉三个未使用的 re-export（`_blend` / `_split_share` / `_texture`）；
  **保留** `_global_tags` 与 `_label_distribution`——测试是经 `sections.*` 使用它们的，删了会黄。
- 运行产生的 `__pycache__` 移到 `_trash/`（自动再生）。

### 验证

- 411 项单元测试、28 条 examples、两套 JS 冒烟（viewer / 编辑器）全过；删的都是无调用者的定义，
  默认行为与 2.22.0 一致。

## [2.22.0] - 2026-12-13

### 新增

- **`examples/` 功能巡览**：28 个可执行示例，覆盖命令行、结构化分段、相似度、库模式、
  自动分段、语料审计、标签审计、裸 PCM、Python API，一条命令全跑完：

  ```bash
  python examples/make_assets.py     # 生成素材（确定性，可重复）
  python examples/run_examples.py    # 跑全部示例 → examples/output/
  ```

- **素材自造**：`examples/make_assets.py` 只用 `tools/synth.py` 加一个定长 LCG 噪声生成
  72 秒明亮、24 秒暗淡、16 秒噪声、48 秒"安静→明亮→安静"四段音频，外加一段裸 PCM 和
  3 首"歌手 - 歌名"命名的 12 秒语料；不引入任何外部素材。
- **示例即冒烟**：`run_examples.py` 逐条执行、断言退出码与产物字段，把每条命令的
  stdout/stderr 存成 `output/<编号>.log`，再写 `output/summary.json`；失败直接退出码 1。
  其中 `13-struct-strict` 是**预期失败**用例（严格模式应当报错），用 `expect_fail` 标注。
- **`examples/py/library_usage.py`**：不走命令行的 Python API 例子（分析、两套向量相似度、分段汇总）。
- **`examples/README.md`**：人读版目录——每条示例对应哪个功能、怎么看结果、产物在哪。

### 变更

- README 增加「一键示例」小节与目录树条目；HANDOFF 的常用命令补上 `run_examples.py`。

### 验证

- `python examples/run_examples.py` → **28/28 通过**（约 30 秒）。
- 语料审计示例自带小语料：3 个文件全部匹配（匹配分 1.0），匹配表可见。
- `--full` 示例用 72 秒素材，确认越过默认 60 秒窗口（`analyzed_seconds = 72.0`）。

## [2.21.0] - 2026-12-13

### 变更

- **版面改成左右两栏**（`tools/sections_editor.html`）：右栏是表单，**通高**、宽度不变（330px）；
  左栏上下按 **3 : 2** 分成"播放器 / 段落列表"。之前列表横跨整页、长高时按比例压缩播放器，
  现在左栏的行比例固定，**加段落不会改变播放器与波形的高度**，列表只在自身区域内部滚动。
- 列表挪进左栏后，表格面板的内边距收窄（`8px 14px`），窄窗口（≤900px）下退化成单列：
  播放器 → 列表（最高 40vh）→ 表单，整页恢复滚动。
- 「新建空白草稿」会把提示行（`#hint`）复位成默认文案——之前清空后仍停在"已载入草稿 xxx（14 段）"。

### 验证

- `node tools/sections_editor_smoke.js` → **93/93**（纯布局改动，DOM 行为由浏览器验收覆盖）。
- 浏览器验收（Chrome DevTools MCP）：1448×576 与 1024×700 下"0 段 → 14 段"两次测量，
  `.player` 高度与位置完全不变、列表内部滚动、状态栏完整、整页不滚；1920×1080 下左栏比例约 3:2。
  截图见 `_agent-browser/shots/split-*.png`。

## [2.20.0] - 2026-12-13

### 修复

- **缩放状态下拖段落边界会把视野复位成"全曲"**。两个原因：一是拖动开始时把 `state.view` 设成了当时窗口
  （等于给用户强加了一个"冻结的缩放"），二是松手时用"全曲长度 > 可视窗口末端"判断"是否变长了"——
  只要处于缩放状态这个条件恒为真，于是每次都 `state.view = null`。
  现在改成拖动期间只用独立的 `dragView` 冻结映射、**完全不碰** `state.view`，松手也不再复位；
  拖动范围限制在"拖动开始时的可视窗口"内（想拖更长先缩小/复位）。
- **时间轴上方留白**：播放器面板改成撑满窗口高度，时间轴用弹性高度（`flex: 1`），
  下方列表在剩余空间里内部滚动。窗口越矮、波形越矮，但不会再出现"播放器下面一大片空"。
  播放器设了 `min-height` 下限（`main` 300px）与 `overflow: hidden`，所以列表再长也只压到下限、
  不会把状态栏挤出面板；状态栏改成不换行，文件名单列用省略号，窄窗口下不会被裁掉。

### 变更

- 布局从「自然高度 + 整页滚动」改成「100vh 三段式」：header 固定、`main` 弹性、列表可收缩并内部滚动；
  表单面板超高时自己滚（`max-height: 100%`），不会把列表挤出去。
- 时间轴尺寸变化（窗口缩放、列表行数变化）由 `ResizeObserver` 同步重设画布，
  不再只依赖 `window.resize`。

### 验证

- `node tools/sections_editor_smoke.js` → **93/93**（布局与视图冻结属于 DOM 行为，由浏览器验收覆盖）。
- 浏览器验收（Chrome DevTools MCP，1448×576）：放大到 240 秒后拖 A 终点、拖选择区间右端，
  `#zoom-label` 保持「视野 2xx 秒」不复位；播放器撑满、整页无滚动、多段时列表内部滚动。
  截图见 `_agent-browser/shots/layout-*.png`。

## [2.19.0] - 2026-12-13

### 修复

- **吸附网格改成"磁吸"**：之前是量化——只要开着吸附，任何位置都会被拽到最近的网格线，
  等于"离散能级"。现在只有落到网格线 `threshold`（10 像素对应的时长）以内才吸，
  两条线之间可以自由落点；段落边界吸附本来就是磁吸，两者取更近的那个候选。
  `snapTime` / `snapMove` 的网格分支都加了阈值判断，冒烟里补了"格间自由落点"的用例。
- **添加段落后清空选择区间**：之前 `state.selection` 会一直留着，蓝色框和抓手一直在，
  下次拖选容易误拖动旧区间。现在 `addSection` 会同时清掉选择、表单与拖拽状态。

### 新增

- **拖放载入**：把音频文件或分段草稿（`.txt`）直接拖到页面上就能载入——按文件类型分派，
  音频走 `打开音频`、其余按草稿解析；拖动经过时整页显示虚线提示。
- **段落边界可拖动改长度**：指针在段落起点/终点 8 像素内变成 `col-resize`，拖动即可改该段长度
  （最短 0.5 秒），受两个吸附开关影响；拖动时表单实时跟随，松手后表格重排。
  拖动期间视野被冻结，否则把最后一段往右拉时时间轴会跟着变长、鼠标下的时间一直跑；
  拖出原范围后松手会自动把时间轴重新适配。
- **选择区间可平移、可改长度**：拖选出来的区间，中间拖动是整体平移（`move` 光标），
  两端有抓手可以改长度（`col-resize` 光标），两者都按当前吸附设置吸附；点空白处会取消选择。

### 验证

- `node tools/sections_editor_smoke.js` → **93/93**（网格吸附改为阈值语义后新增/改写 3 项断言）。
- 浏览器验收（Chrome DevTools MCP）：磁吸的"近吸远不吸"、添加后清空、drop 载入草稿与音频、
  边界改长度、选择区间平移/改长度、悬停光标，截图见 `_agent-browser/shots/fix-*.png`。

## [2.18.0] - 2026-12-13

### 新增

- **Alt+左键拖动段落**（`tools/sections_editor.html`）：在时间轴上按住 Alt 拖某个段落，整段平移、
  段长不变；拖动时右侧表单的起止时间实时跟着变，松手后表格重新排序并保持选中。
  范围夹在 `[0, 全曲]` 内，拖出边界会被挡住。
- **时间网格开关**：工具条上的「时间网格」画出竖向网格线，步长随缩放自适应
  （`niceStep`，全曲 31 分钟约 1 分钟一格，缩到 4 分钟变 10 秒一格），读数是「网格 60 秒 / 10 秒」这种。
- **两种吸附开关**：
  - **吸附网格**：对拖选新区间与 Alt 拖动都生效；网格量化（不是阈值），所以只在网格打开时可用，
    关掉网格会自动取消勾选并置灰。
  - **吸附段落边界**：磁吸其它段落的起止，外加 0 与全曲两端，阈值是 10 像素对应的时长；
    两个都开时取更近的那个候选。
  - 拖动整段时在"起/止两条边界"里挑需要最小调整的那条去吸，因此**段长始终不变**。

### 变更

- 吸附数学（`niceStep` / `snapTime` / `snapMove`）放进 `#core`，可被 Node 冒烟直接测；
  `snapMove` 的取舍是"离哪条候选线更近就按哪条平移"，不是分别吸两端（那会改段长）。
- 网格步长与吸附步长共用同一个 `niceStep(viewSpan, 40)`，保证"看到的格子"和"吸到的位置"一致。

### 验证

- `node tools/sections_editor_smoke.js` → **92/92**（新增 12 项：网格步长、单点吸附、整段吸附的段长保持）。
- 浏览器验收（Chrome DevTools MCP）：网格开关与读数随缩放变化、吸附网格的联动禁用、
  拖选吸附到 60 秒整数倍、Alt 拖动保持段长、吸附边界吸到相邻段起点；截图见 `_agent-browser/shots/grid-*.png`。

## [2.17.0] - 2026-12-13

### 新增

- **分段草稿编辑器支持时间轴缩放**（`tools/sections_editor.html`）。31 分钟的曲子整条铺开只有 1 秒/像素，
  看不出段落结构；现在可以：
  - 在时间轴上**滚轮缩放**（以指针位置为锚点）；
  - **Shift+滚轮**或**Shift+拖拽**左右平移；
  - 播放器右侧的 **− / 视野 xx 秒 / ＋ / 复位** 按钮；
  - 缩放后底部出现自适应**时间刻度**（0.5 秒到 30 分钟一档），播放时视野跟着播放头走；
  - 选中的段落在视野外时，点它会自动把视野挪过去。
- 波形改用**每桶 min/max** 存（每秒 24 桶、上限 4 万桶），所以放大到几秒也还有细节，
  而不是把 1200 个粗桶拉长。

### 变更

- 视野逻辑（`clampWindow` / `zoomWindow` / `panWindow`）放在 `#core` 里，可被 Node 冒烟直接测：
  最小视野 0.5 秒、越界自动收回、平移在两端止住。
- 只打开草稿、没加载音频时，时间轴按"最后一个段的终点"铺开，拖选仍然可用。

### 验证

- `node tools/sections_editor_smoke.js` → **80/80**（新增 8 项视野断言）。
- 浏览器验收（Chrome DevTools MCP）：31 分钟的 `test.mp3` 加载、滚轮缩放、按钮缩放、
  Shift+平移、全曲复位、缩放后段落色块仍对齐时间轴；截图见 `_agent-browser/shots/zoom-*.png`。

## [2.16.0] - 2026-12-13

### 新增

- **分段草稿编辑器 `tools/sections_editor.html`**：单文件、无依赖、双击即用。载入音频后像播放器一样
  播放与拖动，在时间轴上**拖选区间**给草稿打标签：名称、`bpm`、`key`（写法与命令行一致）
  与起止时间。可以「打开草稿」接着改（兼容 `auto_sections.py` 的输出与 `--struct` 的语法），
  也可以「新建空白草稿」从 0 开始；「导出草稿」生成带注释头的 `标题=起-止[, bpm=N][, key=Gm]`
  文本，可直接喂给 `main.py --struct`。
- 编辑器附带列表视图（编号/名称/区间/时长/bpm/key）、试听单个段落、与下一段合并、
  空格播放暂停、Delete 删除选中段；状态栏实时给出段数、覆盖时长、重叠与空隙。
- **`tools/sections_editor_smoke.js`**：Node 冒烟测试，不启动浏览器——把 `#core` 里的纯逻辑
  取出来在 `vm` 里跑（时间解析/格式化、调性写法、bpm 范围、草稿解析与导出往返、重叠/空隙/合并），
  并静态检查 UI 脚本语法与「UI 引用的每个 id 都真的存在」。72 项断言。

### 变更

- 编辑器的核心逻辑与 Python 侧口径对齐：时间写 `分:秒.百分秒`（与 `auto_sections._clock` 相同），
  调性写法与 `mood.audio_features.validate_key` 相同，导出文本能被 `mood.sections.parse_sections`
  原样读回（已用 `main.py --struct` 做过端到端核对）。
- 草稿比音频长时的口径与 `--struct` 对齐：**终点**超出照收（分析时段尾会截到音频末尾），
  状态栏显示「标注超出音频 X 秒」，时间轴右侧用暗色底 + 虚线标出没有声音的部分；
  只有**起点**本身超出音频的段落被拒绝。波形只铺在"有音频"的宽度上，不再被拉伸到整条时间轴。
- 添加成功后清空表单，避免下一段沿用上一段的名称。
- README 增加编辑器章节与目录条目，HANDOFF 的 tools 清单、常用命令与"浏览器怎么来"同步。

### 验证

- `node tools/sections_editor_smoke.js` → 72/72 通过。
- 端到端：编辑器导出的三行草稿（含 `key=Gm`）交给 `python main.py demo.wav --struct 导出.txt`
  正常出段报告，`key_source=manual` 生效。
- 视觉验收：用官方 `browser-use` 插件驱动 Chrome DevTools MCP 在真实浏览器里跑了一遍
  （加载草稿 → 表单回填 → 并下一段 → 新增 → 导出 → 加载音频 → 截图），全链路零 console 报错。
  这一轮修掉三个问题：草稿比音频长时段落被挤到右边缘画不出来、提示文字压住波形、
  「超出音频」徽标因为拿"起点最靠后那段"的终点而不更新（`maxEnd` 改为对全段取最大终点，有 4 项断言）。
  截图在 `_agent-browser/shots/`。
- 说明：当前会话的 shell 被限制在工作区、拉不起 Chromium；浏览器工具只对插件加载之后
  新建或恢复的会话生效，子代理会话可以拿到。

## [2.15.0] - 2026-12-13

### 新增

- **自动分段草稿加置信门槛 `--min-confidence`**（`tools/auto_sections.py`）：低于门槛的边界不写进草稿，
  它两侧的段随之合并，不必先全量导出再手工删。默认 `0` = 全量导出，**边界与分段和旧版完全一致**
  （多出来的只有摘要里的门槛读数和 JSON 的 `kept`/`merged` 字段）。
- **合并方向的口径**（这一版最要紧的一条）：**由边界决定，不由段决定**。一段两侧各有一条边界，
  砍掉哪条，这段的时长就并给"保留下来的那条"那一侧——等于永远丢掉更弱的结构关节、保留更可靠的变化点。
  以实测草稿里的真实片段为例（段 1 `0:00–0:08.5`、段 2 `0:08.5–0:25.5` 起界 **0.07**、
  段 3 `0:25.5–1:15.5` 起界 **0.29**）：

  | 门槛 | 结果 |
  | --- | --- |
  | 0（默认） | 3 段全留 |
  | 0.15 | 砍 0:08.5 → **段 1 + 段 2 合并**，0:25.5 保留 |
  | 0.35 | 两条都砍 → 3 段并成 1 段 |

  反过来若 0:08.5 更强（0.40）、0:25.5 只有 0.07，则砍后者 → 段 2 并入段 3。
  所以"段 2 该并给段 1 还是段 3"不需要额外启发式（不比段长、不比能量相似度），
  方向是"两侧边界谁更弱"的直接结果。
- 透明化：终端逐条打印 `合并 0:08.50（置信 0.07 < 0.15）→ 段 1 + 段 2 = 0:00.00–0:25.50`；
  `--json` 新增 `merged`（每条被砍边界的 time / confidence / threshold / between / merged_start /
  merged_end）、`boundaries[].kept`、`params.min_confidence`；草稿头部注释写明砍了几条弱边界。

### 变更

- 终端摘要多一项「置信门槛」；`--min-confidence` 不在 0~1 之间直接退出码 2。
- 经验门槛（同一首 31 分钟曲子、76 个边界、置信 p50 = 0.29）：0.10 → 63 段、**0.15 → 55 段**、
  0.25 → 46 段、0.35 → 32 段。这几个数是经验值，**不是语料校准结果**；置信度是 σ 的倍数，
  换素材分布会漂，真要用就先跑一次 `--json` 看自己的分布。

### 验证

- 测试 402 → **411 项**：新增 9 项——纯函数 `prune_boundaries` 的 6 项（0 门槛不动、
  弱左界并左、弱右界并右、全砍并一、合并后仍连续、`kept` 标记回写）+ CLI 3 项
  （默认全量、高门槛合并后仍能喂 `--struct`、非法门槛退出码 2）。
- 默认路径不变：`--min-confidence 0` 时边界与分段和 2.14.0 完全一致（`prune_boundaries` 在无弱边界时
  原样返回，连取整都不重跑）。

## [2.14.0] - 2026-12-13

### 新增

- **手动指定调性 `--key`**：单曲、`--struct`、`--segments` 都用得上；`tools/library.py` 也加了一个
  （和 `--bpm` 出现在同样的位置）。写法是"根音 + 可选的大/小调后缀"：`C`、`Am`、`F#m`、`Bb`、
  `Db 大调`、`C#min` 都认，大小写与 `♯` / `♭` 也认；升降号保留用户写法，`Bb` 不会被改写成 `A#`。
  写错（`H`、`C dorian`、`Cmm`）直接报错并给出示例，不会静默忽略。
- **结构化文本支持段内 `key=`**：

  ```
  intro=0:00-0:12.1, bpm=120
  主歌=0:12.1-0:32.5, key=Gm
  副歌=0:32.5-1:01.44, bpm=125 key=G
  ```

  优先级与 bpm 同一套：**段内 key > 命令行 --key > 自动判定**。顺带支持**省略逗号**
  （`bpm=125 key=G` 与 `bpm=125, key=G` 等价）；切分只在空白后紧跟已知参数名时发生，
  所以 `key=Db 大调` 这种带空格的取值不会被切开。
- 新增字段 `key_source`（`detected` / `manual`）、`key_detected`（手动时保留自动判定值）、
  `mode_strength_detected`（自动判定的调性明确度）。`viewer.html` 早就在读这三个字段，
  这次是把后端补齐。
- **`tools/sections_gen.py` 支持把调性写进分段文本**：`--key Gm --embed-key` 给每行追加
  `, key=Gm`（与 `--embed-bpm` 同一套开关）；`--key` 只给不给 `--embed-key` 时只做校验并提示，
  `--embed-key` 缺 `--key`、或调性写错都直接退出码 2。调性校验复用
  `mood.audio_features.validate_key`（脚本里补了 `sys.path` 引导，与 `auto_sections.py` 一致）。

### 变更

- **手动调性的数值口径**：`mode_strength` 是**生效值**——手动指定时抬到
  `MANUAL_KEY_STRENGTH`(0.75) 的下限（调性是用户给的，但"有没有调"仍是测出来的，
  所以与手动 BPM 的 `MANUAL_TEMPO_STRENGTH` 取同一档，不直接给满分）。
  调式是效价的主线索（权重 0.62），因此 **`--key` 会实打实改变效价与主导情绪**——这是有意的：
  `happy_fast.wav` 自动判 `C 大调`、效价 +0.32；写 `--key Am` 后变 `A 小调`、效价 -0.57。
- 终端报告、Markdown、描述层「和声 · 调性」与线索行都会标注「手动指定」并给出自动判定值。
- `--whole` 对账：段落里写了 `key=` 时新增一条提示（全曲参照用的是 `--key` 或自动判定，
  两侧的调性线索可能对不上），与既有 bpm 提示同口径。

### 验证

- 测试 374 → **402 项**：新增 28 项——`validate_key` 的写法与非法输入（3）、手动调性的
  覆盖/效价走向/明确度下限/报告标注（6）、CLI `--key` 的文本与 JSON、非法值退出码（4）、
  段内 key 的解析与优先级、逗号省略、带空格取值、`--whole` 提示（8）、描述层标注（1）、
  `sections_gen` 的 `--key` / `--embed-key`（6）。
- 自动路径（不带 `--key`、文本里不写 `key=`）的数值一个都没变：`key_source` 是
  `"detected"`、`key_detected` 为空，`mode_strength` 仍是检测值。
- `result3.json` 用 2.14.0 重跑（`python main.py test.mp3 --struct _test.sections.txt --out result3.json`，
  88 段 / 1873.6 秒）：逐字段对比 2.13.1 的旧文件，**数值零差异**（效价 +0.1093、唤醒 0.5567、
  主导「激昂 / 平静 / 紧张」完全一致），差异只有 `version`、三个新字段，以及顶层 `source`
  （跟着 mp3 所在目录变，与结论无关）。

## [2.13.1] - 2026-12-13

### 变更

- **清理原型表**：把 `恐惧` / `孤独` / `怀旧` 移出 `PROTOTYPES`。它们此前是死条目——
  纯音频路径被 `AUDIO_EXCLUDE` 排除，也没有任何文本路径产出，留在表里只会让"原型数"与
  "可用候选数"两个说法打架。现在原型表只保留 **7 个声学可证成的**：
  喜悦 / 激昂 / 温柔 / 平静 / 伤感 / 愤怒 / 紧张。
- `SEMANTIC_ONLY` 置空（保留 `exclude` 机制给未来新增的语义型原型）；`EMOTION_TAGS` 里
  对应的三条标签映射一并删除。三者作为**构念层**的例子记录在
  `待办事项/标签三层化（物理-感受-构念）.md`，不参与主导情绪、V/A 与标签权重。
- README 的原型说明、HANDOFF 的核心契约、三层化文档同步更新。

### 验证

- 测试 396 → **397 项**：新增原型表断言（恰好 7 个名字、`SEMANTIC_ONLY == ()`、
  `EMOTION_TAGS` 不含三者）；原先用"恐惧/怀旧/孤独"做 hint 与几何回落的用例改用
  "紧张/平静"。
- 对音频输出无行为变化（三者本来就被排除）；`compose()` 的 hint 路径在本项目里没有调用方，
  测试仍覆盖"先验压过几何"的行为。

## [2.13.0] - 2026-12-13

### 变更

- **动态拆成两个量、两套词、两套阈值**：
  - **整曲动态** = 1 秒窗 RMS 的 95−10（0.5 秒步进），标签「动态窄 / 动态中等 / 动态宽」；
  - **段内跨度** = 15.6 ms 帧的 95−10，标签「段内窄 / 段内中等 / 段内宽」；
  - 计算分位时忽略低于 **-60 dBFS** 的帧，避免淡入淡出/静音把一段判成"宽"。
- 新增 `frame_dynamic_db` 字段；`dynamic_db` 改为整曲宏观值。基准：
  - 整曲：313 首语料，p25 6.7 / p50 10.4 / p75 14.9 dB → 8/14 分档约 35% / 35% / 30%；
    S10 压缩流行中位 6.1 dB（动态窄）、S11 真管弦 19.8 dB（动态宽）；
  - 段内：50 首 × 10 秒窗口（1484 段），p25 7.4 / p50 9.8 / p75 14.2 dB → 8/14 分档约 30% / 45% / 25%。
- 报告措辞区分尺度：整曲行写「整曲动态 X dB」，分段行写「段内电平跨度 X dB」；线索行分别叫
  「整曲动态」「段内动态」。段内动态不再进整曲纹理签名，避免"段内窄"混进整曲质地。
- README 的特征表、输出示例与局限同步更新；`result3.json` / `test2.result.json` 重跑。

### 验证

- 测试 392 → **396 项**：
  - 安静前奏 + 高能主体：整曲判「动态中等/宽」，不判窄；
  - 同一段两种切分长度（10–20 s vs 9.5–20.5 s）标签一致；
  - 4 秒静音 + 6 秒稳态：静音被下限忽略，段内判「段内窄」；
  - 整曲/段内两套分档边界分别断言。
- 21 首修复样本与 `test2.mp3` 复跑无回归。

## [2.12.0] - 2026-12-13

### 变更

- **动态范围分档按语料校准**：`DYNAMIC_BANDS` 从 6 / 12 dB 改为 **10 / 20 dB**。
  - 依据：303 首语料里压缩流行中位 **13.4 dB**、真管弦中位 **25.1 dB**；旧分档把 84% 的歌
    判成最高档（和走向旧阈值一样失去区分力），新分档给出 窄 8% / 中等 65% / 宽 26%。
  - 档位词改成可测的 **动态窄 / 中等起伏 / 动态宽**：段级（5~20 秒）动态天然比整首小
    （波莱罗整首 26.8 dB，各段 8.6–18.7），继续叫"压缩感强"会被读成制作结论。
  - 线索行的「动态」也改成三档措辞（起伏明显 / 起伏中等 / 起伏平缓），与描述层用同一组边界，
    避免同一份报告里"线索说起伏明显、描述说中等起伏"。
- README 的输出示例与纹理签名按新分档同步更新。

### 验证

- 测试 391 → **392 项**：新增 8 / 15 / 25 dB 三个分档边界的断言（动态窄 / 中等起伏 / 动态宽）。
- 21 首修复样本（`E:\音乐下载\修复样本`）整首复跑：S11 真管弦动态 **13.7–29.3 dB**（中位 25.1），
  波莱罗 / 1812 / 查拉图斯特拉 / 芬兰颂均触发"≥6 dB 且 ≥8 秒"的上升——2.11.0 的走向门槛
  在公认长渐强作品上得到验证。
- `result3.json` 用 2.12.0 重新生成（88 段）。

## [2.11.0] - 2026-12-12

### 变更

- **动态走向按语料校准**：窗口门槛 `TREND_MIN_GAIN_DB` 从 3 dB 提到 **6 dB**，
  描述层判"响度持续上升"要求跨度 **≥8 秒且 ≥6 dB**（旧规则是 ≥4 秒且 ≥3 dB）。
  - 依据：303 首校准语料上，旧规则在 60 秒窗口命中 78%、整首命中 91%——几乎每首歌都能
    "找到一段在变响的 8 秒"，这个词等于没说；新规则降到 32%（60 秒）/ 41%（整首）。
  - **S7「爬升史诗」并没有比其他 stratum 更容易触发**（新旧规则都一样）。所以校准目标只能是
    "让描述词有选择性"，不能是"识别 build"——这与 2.2.1 定下的口径一致，别把它当段落角色检测器。
  - `rise_strength`（增益/12）与斜率权重不变；`fingerprint` 的"走向"维度会随新规则变化。

### 验证

- 测试 390 → **391 项**：新增"约 5 dB 的缓爬升不写成'响度持续上升'"；原有上升/淡出/稳态用例照旧通过。
- `result3.json` 用 2.11.0 重新生成（88 段，走向相关字段与文案按新门槛变化）。

## [2.10.0] - 2026-12-12

### 变更

- **库模式并簇门槛按语料校准**：默认从 `0.85` 改为**音色 `0.90` / 情绪 `0.93`**。
  依据是 303 首校准语料上的聚类结构：0.85 只切出 12 簇、最大一簇 114 首（37% 挤成一坨），
  0.90 得 34 簇、最大 59；情绪向量 0.90 仍只有 14 簇、最大 51，0.93 得 23 簇、最大 36。
  - `--threshold` 不传时按 `--by` 取对应默认值；`cluster()` 省略 threshold 时按向量维度取默认。
  - 门槛是这一批语料的结果，**换曲库规模或风格分布要重定**，README/HANDOFF 已写明。
- **能量分档维持 0.2/0.4/0.6/0.8**：真实语料落到 很低 7% / 偏低 21% / 中等 46% / 偏高 25% / 很高 0.3%，
  比测试曲目（全挤在中等）健康得多；"很高"稀有是能量公式上限（真实音乐最高约 0.82）导致的，
  不为填满区间去改公式或锚点。
- **走向阈值暂不动**：第一轮审计里 77.9% 的歌都触发"响度持续上升"，且"爬升史诗"组与其他组
  没有差异（71% vs 78%）——60 秒窗口截断了后段 build，S7 里还混有翻唱。已启动整首审计，
  等 `data/corpus/audit_full.json` 出来再定。

### 验证

- 测试 388 → **390 项**：默认门槛按空间区分、`cluster()` 按维度取默认、CLI 在两种空间下
  分别写出 0.90 / 0.93。
- 样例两首在 0.90 下仍是 2 簇；README 的库模式示例与局限同步更新。

## [2.9.0] - 2026-12-12

### 新增

- **语料审计**（`tools/corpus_audit.py`）：把"下载目录里的音频"对上"语料 CSV"，逐首分析，
  输出校准所需的分布表。它专门回答三个还没校准的数值问题：
  - **能量分档**：整体与各 stratum 的能量分布、0.1 宽度的直方图，0.2/0.4/0.6/0.8 是否还成立；
  - **走向速率**：多少比例能触发"响度持续上升"，斜率分布的 p50/p90 在哪；
  - **库模式门槛**：同 stratum 与跨 stratum 的相似度分布（音色与情绪两套向量各算一遍），
    以及 0.75/0.8/0.85/0.9 四个候选门槛的命中率。
  - 产物：终端分布表、`--out` JSON（逐首测量值 + 各 stratum 统计 + 配对相似度）、
    `--mapping` CSV（文件→语料匹配表，带匹配分）。
- **文件名匹配**：按"歌手 - 歌名"与"歌名 - 歌手"两种顺序做归一化模糊匹配
  （大小写、标点、下划线、空格、重音、韩文/日文归一化都已处理）；
  对"同一首曲子标题语言不同"的情况提供 `--aliases` 别名表兜底。
  匹配不上的文件、没下载到的语料行、歧义匹配都会列出，不静默丢样本。
- 新增 306 首校准语料的配套数据：`data/corpus/seed_queries_v2.csv`（25 个 stratum）、
  `seed_queries_supplement.csv`（10 首替补）、两份网易云导入文本。
- 采集侧工具 `tools/netease.py`（歌单搬运/解析/导出）已在仓库里，由另一会话提供，
  与语料审计的分工是：它负责「把歌弄到本地」，`corpus_audit` 负责「看这批歌够不够用」。

### 验证

- 测试 355 → **388 项**（语料审计 8 项；另 25 项来自采集侧 `tools/netease.py`，本版本不重复记账）：
  两种行序的匹配、别名表命中、未匹配/缺失/歧义报告、
  文档形状、直方图与配对统计、非法参数。
- 在 306 首下载语料上跑通：匹配 303 首，3 个文件与语料对不上、13 行语料没有文件，
  审计 JSON 落在 `data/corpus/audit.json`（详见 README「语料审计」一节）。

## [2.8.0] - 2026-12-12

### 新增

- **全曲参照与对账（`--whole`）**：`--struct` 时额外做一次整首单次分析，作为分段结论的参照系。
  - 文档多两个顶层键：`wholeReport`（整首完整报告，`scope=track`）与 `reconcile`（对账结果）。
  - **口径：`finalReport` 一个字段都不改**，标签不合并、不平均、不互相覆盖——冲突本身就是结论。
  - `reconcile` 含两侧的坐标/标签快照、坐标差、`agreement`（dominant / labels / coordinates）、
    `only_whole` / `only_sections`（各自多出来的标签）、`notes`（主导不一致、坐标差超 0.15、
    覆盖不足、分段有手动 bpm）以及口径原文 `policy`。
  - `--whole` 不配 `--struct` 会直接报错（退出码 2），不做静默忽略。
- **库模式支持情绪向量聚类（`--by mood`）**：`tools/library.py` 现在和 `--similar` 一样能在
  两套空间里聚类；索引新增 `by`，逐曲键统一为 `vector`，CSV 的向量列随维度变化。

### 变更

- **库索引改名（breaking）**：`tools/library.py` 的索引里，逐曲的 `fingerprint` 键改成通用的
  `vector`，并新增顶层 `by`；2.5.0–2.7.0 的消费方需要改键名。
- README 新增「全曲参照与对账」一节、库模式的 `--by` 说明，测试清单与局限同步更新。

### 验证

- 测试 344 → **355 项**：对账字段与差值、`finalReport` 不被 `--whole` 改动、标签不合并、
  整首报告是 track 作用域、`--whole` 必须配 `--struct`；库模式 `--by mood` 的索引/CSV/摘要，
  以及"响/轻两拨不混簇"。
- `result3.json` 用 2.8.0 重新生成（分析结果与 2.7.0 一致，只是版本号）；
  `viewer_smoke.js` 通过。

## [2.7.0] - 2026-12-12

### 新增

- **情绪向量**（`mood/emotion_vector.py`）：V/A 侧的第二套相似度，与音色指纹**刻意分开**。
  - 两维：`效价 = (valence + 1) / 2`（重标到 0~1，与唤醒同量纲）、`唤醒 = arousal`。
  - **不加"情绪构成"**：单段报告里它是 (效价, 唤醒) 的确定性函数（高斯核 + 前四截断），
    分段汇总里又依赖切段方式——两种情况下都不该当独立维度。
  - **不加 intensity**：它由速度/响度/起音算出，属于音色侧。
  - 两个空间的结论可以相反（内置样例：音色 0.72、情绪 0.51），这正是分开的理由。
- **`--similar --by timbre|mood`**：`--by` 默认 `timbre`（保持原有行为），`mood` 切到情绪向量；
  文本表头、JSON 文档的 `by` / `dimensions` / `vector` 都跟着变。

### 变更

- 相似度度量抽到 `mood/vectors.py`（`similarity` / `differences` / `rank`），
  音色指纹与情绪向量共用同一套口径，避免两边定义漂移。`mood.fingerprint` 的公开 API 不变。
- **相似度文档改名（breaking）**：`--similar --json` 里逐文件的 `fingerprint` 键改成通用的
  `vector`，并新增顶层 `by`。2.4.0–2.6.0 的消费方需要改键名。
- README 新增「情绪向量」小节与 `--by` 参数说明，局限里补了"两维等权也是拍出来的"。

### 验证

- 测试 328 → **344 项**：效价重标、两维顺序、自己跟自己 = 1.0、对称有界、
  与音色空间互相独立、`--by mood` 的文本与 JSON、默认仍是 timbre、未知 space 被拒绝。
- `result3.json` 用 2.7.0 重新生成（分析结果与 2.6.0 一致，只是版本号）；
  `viewer_smoke.js` 通过。

## [2.6.0] - 2026-12-12

### 新增

- **自动分段草稿**（`tools/auto_sections.py`）：给一个音频，猜"几段、边界在哪"，
  输出与 `main.py --struct` 完全兼容的文本；另有 `--json` 带置信度与备选边界。
  - 定位是**独立工具**：不进入分析主链路，不是 `--struct` 的隐藏分支，也不产生任何情绪结论；
    产出是草稿，供人工用配套的标记程序改完再分析。
  - 方法（纯标准库、确定性）：1.5 秒帧 / 0.5 秒步进取响度 dB、频谱质心、过零率；
    各维 z 标准化后，用"前 2 帧均值 vs 后 2 帧均值"的欧氏距离做新颖度；平滑后取超过
    "均值 + 1.0σ"的局部极大，按强度贪心挑选，彼此至少隔 8 秒。
  - 参数：`--min-seconds`（默认 8）、`--threshold`（默认 1.0σ）、`--window` / `--hop`。
  - 置信度 = "高出门槛几个 σ"（2σ 记满 1.0），**不是概率**；全曲只有一处突变时其余边界会被压低。
  - 静音/过短/目录/非法参数都有明确提示，不静默给假边界。
- README 新增「自动分段草稿」一节与对应局限（只找变化点、参数敏感、整首分析耗时、短曲拒绝）。

### 变更

- 工具清单与目录结构补上 `tools/auto_sections.py`。

### 验证

- 测试 316 → **328 项**：三段时间边界落在 10s / 20s（±2s）、输出能被 `parse_sections` 读回
  并直接跑通 `--struct`、`--min-seconds` 能粗化、静音给一整段并提示、过短/目录/非法参数报错、
  两次运行逐字节一致。
- 31 分钟的 `test.mp3`：默认参数切出 76 段（人工标注 88 段），耗时约 46 秒，
  置信度中位数 0.29。
- `result3.json` 用 2.6.0 重新生成（分析结果与 2.5.0 一致，只是版本号）；
  `viewer_smoke.js` 通过。

## [2.5.0] - 2026-12-12

### 新增

- **库模式**（`tools/library.py`）：`python tools/library.py 音乐目录/` 批量分析 → 按音色指纹聚类
  → 导出索引 / CSV / M3U。
  - 产物：索引 JSON（默认 `<目录名>.library.json`，含每首的路径/时长/主导情绪/能量/七维指纹/所属簇、
    各簇成员与质心、被跳过的文件）、`--csv` 表格（UTF-8 带 BOM，Excel 可直接打开）、
    `--m3u DIR` 每簇一个 `cluster-NN.m3u`。
  - 聚类用 **LEADER（领头者）** 而不是 k-means：按路径顺序跟已有簇质心比相似度，
    够像就并入最近簇、否则自成一簇。选它是为了确定与可解释——不用指定簇数、不用随机种子，
    同样输入永远同样分组；代价是对输入顺序敏感（因此扫描前按路径排序）。
  - `--threshold`（默认 0.85，七维平均差 ≤0.15）、`--seconds` / `--full` / `--bpm` 沿用单曲分析的窗口规则。
  - 索引不含时间戳：同样的输入重跑得到逐字节相同的 JSON。

### 变更

- README 新增「库模式」一节、目录结构加 `tools/library.py`；已知局限补了库模式的五条口径
  （门槛未校准、顺序敏感、簇数不拟合、无增量索引、M3U 绝对路径）。

### 验证

- 测试 303 → **316 项**：响/轻两拨素材被分进不同簇、阈值控制粗细、索引逐字节可复现、
  CSV 列与行数、每个簇一个 M3U、坏文件被跳过、重复路径去重、空目录与非法阈值报错。
- `result3.json` 用 2.5.0 重新生成（88 段，分析与 2.4.0 一致，只是版本号）；
  `viewer_smoke.js` 通过。

## [2.4.0] - 2026-12-12

### 新增

- **音色指纹**（`mood/fingerprint.py`）：七维固定顺序向量，全部 0~1 ——
  明亮度 / 谐波性 / 颗粒 / 起音 / 低频 / 能量（六条音色坐标）+ 走向（响度包络变化强度）。
  **不含效价/唤醒度**：只回答"音色像不像"。每份报告的 `fingerprint` 字段都带它；
  分段报告与 `finalReport` 的指纹按覆盖时长加权。
- **相似度**：`similarity()` 用归一化曼哈顿距离（`1 − 七维平均绝对差`），
  `differences()` 给出逐维差（解释"哪里不像"），`rank()` 给排序；
  只比较两边都有的维度，静音段/旧报告不会报错。
- **`--similar`**：`python main.py 歌单目录/ --similar` 输出每个文件的最近邻与差值最大的维度；
  配 `--json` 输出相似度文档（`kind: "similarity"`，含 `dimensions` / `fingerprint` / `nearest`）。
- 库 API：`from mood import fingerprint as fp`，`fp.fingerprint(features)`、`fp.of(report)`、
  `fp.similarity()`、`fp.differences()`、`fp.rank()`。

### 变更

- `descriptors._trend_strength` 改为公开的 `descriptors.trend_strength`（指纹要用它，
  行为不变）。
- `MoodReport` 新增 `fingerprint` 字段（另有 2.3.0 的 `energy`），JSON 随之多一个键。
- README 补了「音色指纹与相似度」一节、`--similar` 参数、库用法与局限说明。

### 验证

- 测试 282 → **303 项**：七维边界与顺序、静音无指纹、自己跟自己 = 1.0、缺维度只比公共维、
  排序稳定、分段整曲指纹落在各段之间、`--similar` 文本表与 JSON 文档，
  以及**算指纹前后 `scores(features)` 完全一致**。
- `result3.json` 用 2.4.0 重新生成（88 段，段条目多 `fingerprint` 字段）；
  `viewer_smoke.js` 通过。

## [2.3.0] - 2026-12-11

**破坏性变更：动态走向的序列化字段改名，`build_*` → `rise_*`。**

### 破坏性变更

- `AudioFeatures` 与 JSON 的 `audio` 块：`build_seconds` → `rise_seconds`、
  `build_gain_db` → `rise_gain_db`、`build_start` → `rise_start`、
  `build_strength` → `rise_strength`。判定逻辑、阈值、数值全部不变，只改名。
- 原因：2.2.1 已经把文案改成"响度持续上升"，但 `result3.json` 里仍有 352 处 `build`
  （4 个键 × 88 段）。下游读者（尤其语言模型）看到 `build_gain_db` 照样会推定
  "这首歌有 build 段落"，光改文案不够。
- 调用方迁移：读 `features.build_seconds` / `data["audio"]["build_gain_db"]` 的地方
  改成 `rise_*`；2.2.1 及更早的产物没有 `rise_*` 键，旧键也不再输出。
- 版本号说明：按项目约定这属于 major 级改动，但 3.0.0 已留给「库模式」，
  所以记 **2.3.0** 并在此明确标成 breaking。

### 验证

- 测试 281 → **282 项**，新增"整份序列化报告里不得出现 build 字样"（键名也算）；
- `result3.json` 用 2.3.0 重新生成（88 段，判定结果与 2.2.1 一致）；`viewer_smoke.js` 通过；
- 段条目里的 `features["走向"]`、`texture`、`descriptors` 的结构未变。

## [2.2.1] - 2026-12-11

### 变更

- **「动态 · 走向」换用只描述响度的措辞**：`渐强` → `响度持续上升`，`渐弱` → `响度持续下降`，
  `平稳` / `起伏` 不变；`detail` 从"最长渐强 12.0 秒 / +8.3 dB（起点 2.0s）"改成
  "响度最长连续上升 12.0 秒 / +8.3 dB（自 2.0 秒起）"，斜率的兜底文案也点明是响度。
  原因：把报告交给下游读者（尤其语言模型）时，"渐强"很容易被顺推成"这首歌有 build 段落、
  因此有 EDM 元素"，而纯音频只能证成响度包络的走向，证不成段落角色。
- 措辞变化会顺着描述项、质地标签（`texture.signature`）与报告文本一起更新；
  判定逻辑、阈值、字段名（`trend_slope` / `build_*`）与 V/A 计算**均未改动**。
- README 的「已知局限」补了两条：走向只说响度包络、不判段落角色；约 0.5 dB/s 以下的
  平缓爬升不会触发"响度持续上升"，会落到"起伏"。

### 验证

- 测试 279 → **281 项**，新增：报告文本不得出现"渐强 / 渐弱 / build / drop / riser"，
  以及走向取值必须落在"响度持续上升 / 持续下降 / 平稳 / 起伏"四词之内。
- `result3.json` 用 2.2.1 重新生成（88 段，判定结果与 2.2.0 一致，只有文案变了）；
  `viewer_smoke.js` 通过。

## [2.2.0] - 2026-12-11

### 新增

- **能量轴 `energy`（0~1）**：`0.40·响度 + 0.30·起音密度 + 0.30·低频占比`，
  锚点与 `audio_mood` 共用（响度 -32~-8 dBFS、起音 0.3~6 次/秒、低频 0~50%）。
  - 描述层新增描述项「能量 · 能量」，分档 很低 / 偏低 / 中等 / 偏高 / 很高，
    `detail` 写三路输入（响度 · 起音 · 低频）。
  - 加入 `TIMBRE_AXES` 成为**第六条**音色坐标，参与 `timbre_summary()` 的措辞
    （"能量高 / 能量低"）与 `texture()` 的限定语遴选；`TEXTURE_NEUTRAL` 补
    `("能量", "能量"): "中等"`，中间档不会跳出来当限定语。
  - `MoodReport.energy`：终端主表、Markdown、JSON 与 viewer 的 KPI 卡片都给；
    分段汇总时按时间轴覆盖加权（与坐标同一套权重）。
  - `audio_mood.normalized()` 增加 `low` 这条归一化线索（低频占比 0~50%）；
    它只被能量使用，唤醒度/效价的权重表一字未动。
- **每段多维数据**：`--segments` 与 `--struct` 的段条目新增 `energy` 与 `features`
  小字典（`明亮度` / `颗粒` / `起音` / `低频` / `走向`，都是 0~1；`走向` 只给强度，
  方向看该段描述层的「动态 · 走向」）。
- 文本报告：主表加"能量"行；分段表加"能量"列；`--struct` 终端输出加能量列，
  综合行也给整曲能量。
- viewer：音色块从五条轴变六条（含能量）、分段一览加能量列（带小条）、
  分段详情加"多维"条形组、`--segments` 的等分窗口列表改成小表
  （区间 / 效价 / 唤醒 / 能量 / 主导情绪）、KPI 加能量卡。

### 变更

- 能量在描述层里**单独成组**（分组名与项名都是"能量"），不再挂在「动态」下面：
  一行的取值是"起伏明显 · 偏轻 · 平稳"，塞进一个"中等"会读不出指哪一维。
- README 写明能量与唤醒度的分工：唤醒度是情绪激活度（含速度、明亮度、音色变化），
  能量是物理/感知强度（响度 + 密度 + 低频重量）。

### 验证

- 测试从 263 项增到 **279 项**；新增能量权重/分档/坐标/速写措辞、段条目字段、
  整曲能量落在段值之间，以及**算能量前后 `scores(features)` 完全一致**的断言。
- `result3.json` 用 2.2.0 重新生成（88 段）；`viewer.html` 冒烟测试通过。
- 能量不改 V/A：`test_descriptors.py` / `test_granular.py` 的只读断言全部照旧通过，
  内置示例的主导情绪与标签与 2.1.0 一致。

## [2.1.0] - 2026-12-11

### 新增

- **动态走向**：在平滑后的分贝包络上滑动取窗、拟合斜率，识别"持续渐强 / 渐弱 / 平稳"。
  新增特征 `trend_slope`、`build_seconds`、`build_gain_db`、`build_start`、`build_strength`，
  以及描述层「动态 · 走向」（参与质地标签遴选，不参与效价/唤醒度）。
- 测试：长渐强、淡出、稳态三种信号；趋势字段进入序列化。

### 变更

- **分段语义统一**：`--segments` 与 `--struct` 共用 `mood/aggregate.py`。
  每段都出完整报告，整曲结论由"各段标签的时长占比"决定（坐标加权平均、场景 ≥40% 时长、
  质地按时间加权）。
- `--segments` 的输出仍是单曲报告，但新增 `label_distribution`、`tag_scope`、
  `dominant_source="sections"`；`segments` 数组与分段文档的 `sections` 字段同构
  （带 `share`、`weight_seconds`、`label_state`）。主导情绪现在来自分段汇总。
- 重构：`blend` / `label_distribution` / `global_tags` / `texture` 从 `sections.py`
  移到 `aggregate.py`，两条路径共用同一份实现。

### 验证

- 测试 263 项全过；`result3.json` 用 2.1.0 重新生成；`viewer.html` 冒烟测试通过。
- 同一音频用 `--segments 2` 与相同区间的 `--struct`，得到相同的主导情绪、标签与标签分布。

## [2.0.0] - 2026-12-11

**破坏性变更：移除歌词与融合路径，项目收敛为纯音频分析。**

### 移除

- 歌词分析（`lexicon.py` / `tokenizer.py` / `zh_convert.py` / `analyzer.py` 的文本引擎）
  与歌词 + 音频融合（`fusion.py`）。
- `analyze_text` / `analyze_file` / `analyze_line` / `analyze_media` / `fuse` 不再导出；
  报告模型里相应去掉 `lines` / `evidence` / `components` 字段。
- CLI 去掉 `-t/--text`、`-e/--explain`、`--encoding`；输入只接受音频。
- 歌词样例与融合样例移到 `archive/lyrics/data/`，歌词与融合测试一并归档。
- 报告与 viewer 不再渲染逐句情绪、歌词证据、融合来源。

### 变更

- 报告模型拆到 `mood/model.py`（`MoodReport`），`source_kind` 只保留 `audio` / `sections`。
- 输入分派（`mood/media.py`）只扫描音频；目录里的 `.txt` 被忽略，显式传入歌词文件会报错。
- `--demo` 改为音频示例（`data/sample_audio` + `data/sample_sections`）。
- 歌词描述（人称/意象/繁简统计）随歌词路径移除。

### 迁移

- 需要歌词能力请使用归档版本：`backups/mood-snapshot-v1.1.0-20261211-2018/`
  或 `archive/lyrics/`（含恢复说明）。
- 既有调用方：`analyze_media(...)` → 改用 `analyze_audio(...)`；
  报告字段 `lines` / `evidence` / `components` 不再存在。

### 验证

- 测试从 333 项收敛到 **259 项**（移除歌词/融合相关测试，保留全部音频、描述、标签、分段、生成器测试）。
- `result3.json` 用 2.0.0 重新生成；`viewer.html` 冒烟测试通过。

## [1.1.0] - 2026-12-11

标签按**作用域**分层：段落只给"局部标签"，整曲才给"全局标签"。

### 变更

- **新增 `tag_scope`**：`section`（只对本段成立）与 `track`（对整首成立）。
  分段报告只输出情绪等局部标签；场景不再出现在段落层。
- **整曲标签改用全局证据**：情绪标签按各段标签的时长加权汇总；
  场景要求"**≥40% 时长**呈现该场景特征"才给（`SCENE_TRACK_SHARE`），
  不再用平均坐标沾边就给"通勤"。
- **单曲报告（音频/歌词/融合）**：`tag_scope = "track"`，标签仍是整曲结论。
- **`tags` 语义不变**（仍是对应层级的标签并集），新增字段只是把"这层结论管多大范围"写明。

### 新增

- 测试：分段报告无场景标签、`tag_scope` 取值、整曲场景的 40% 时长门槛、
  整曲情绪标签的时长加权、审计工具适配局部/全局两层。
- 审计工具输出段落标签覆盖率与整曲标签。

## [1.0.0] - 2026-12-11

首个记录在案的版本。本次处理集中在**场景标签**：让这一层真正可用、可分层展示、可审计。

### 变更

- **场景表重组**：删除 `聚会`（与 `派对` 几近重复）、`日光`（与 `散步/通勤` 重叠），
  `运动` 改名 `健身`（避免与激昂的情绪标签 `运动` 同名）。
  场景标签从 8 个收敛为 6 个：派对 / 健身 / 通勤 / 散步 / 专注 / 助眠。
- **场景名额独立**：情绪标签 3 个名额、场景标签 2 个名额，再加语种。
  场景隶属度再高也不会被情绪标签的近义词挤光（此前"聚会"隶属度 0.74 却从未进入标签）。
- **重新校准场景阈值**：通勤（0.28–0.58 唤醒、且效价靠近中性）、散步（0.18–0.46）、
  派对（0.55–0.80 唤醒）、健身（0.62–0.85）、专注/助眠（低唤醒低强度）。
  时段与天气（深夜、雨天、节日）不再假装能测。
- **标签选取**：主导情绪与混入情绪各取一个主标签，再按得分补齐，
  避免单一情绪的 3 个近义词占满名额。
- **标签分层字段** `tag_groups`：`{"emotion", "scene", "language"}`，
  终端、Markdown、`viewer.html` 分开显示"音乐标签"与"场景标签"。

### 新增

- `tools/tag_audit.py`：场景隶属度、触发率、覆盖率与标签组合审计（支持分段文档 / 单曲报告 / 报告数组）。
- 版本号 `1.0.0`：`mood/version.py`、CLI `--version`、单曲 JSON 与分段文档顶层的 `version` 字段。
- 测试：场景表与名额、阈值边界、`tag_groups`、审计工具、版本字段与 `--version`。

### 说明

- 版本号从本次开始计数；此前对标签、音色描述、分段生成器的改动属于内部迭代，不单独立项。
- 场景标签仍是启发式：它描述"适合什么使用场景"，不是流派或乐器识别。

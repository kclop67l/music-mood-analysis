# dev · 开发与测试基础设施

这里放的是**不进入分析主链路、也不面向最终用户**的东西。`lib/tools/` 留给日常外围工具
（`auto_sections` / `sections_gen` / `library` / `compact_json` / 分段编辑器 / 查看器），`lib/mood/` 是核心分析库；
开发与审计类工具（`synth` / `corpus_audit` / `tag_audit` / `make_demo_audio`）放在 `lib/tools/dev/`，
这个根 `dev/` 只留测试编排。根目录的 `gui.py` 是可选的 PyQt5 桌面入口，
不属于 `dev/`，也不影响 `lib/` 的纯标准库链路。

## 一条命令跑完所有测试

```bash
python dev/run_checks.py                  # 单元测试 → 37 条示例 → viewer 冒烟 → 编辑器冒烟 → 播放器冒烟 → GUI 冒烟
python dev/run_checks.py --jobs 4         # unittest/examples 模块级并行（默认最多 4）
python dev/run_checks.py --jobs 1         # 串行回退
python dev/run_checks.py --only viewer,editor,player,gui   # 只复跑某几层（逗号分隔）
```

逐层打印结果与耗时，失败时打印该层的输出尾部并返回退出码 1。默认对 `unittest` 按测试模块、对 `examples` 按无依赖示例并行（依赖链 10→23、17→27、14→32/33 自动保持顺序）；`--jobs 1` 可回退旧串行行为。没有 Node.js 时 viewer / editor / player 记 SKIP，没有 PyQt5 时 gui 层记 SKIP，都不算失败但会在汇总里写明。

| 测试层 | 跑什么 | 覆盖 |
| --- | --- | --- |
| `unittest` | `python dev/run_unittest_parallel.py --jobs 4` | 562 项：分析、解析、分段、CLI、库模式…… |
| `examples` | `python examples/run_examples.py --jobs 4` | 37 条真实命令 + 产物断言（含 1 条预期失败） |
| `viewer` | `node dev/viewer_smoke.js result3.json` | 查看器在最小 DOM 里渲染真实产物 |
| `editor` | `node dev/sections_editor_smoke.js` | 编辑器 `#core` 纯逻辑 + 静态检查，116 项 |
| `player` | `node dev/player_smoke.js result3.json` | 播放器 `#core` 纯逻辑 + 静态检查，78 项 |
| `gui` | `python dev/gui_smoke.py` | `gui.py`：拼参、流水线 5 步 + 工具箱 6 页、端到端分段/单曲/提纯/草稿回填与草稿补全（不落盘）、预览服务，144 项（offscreen Qt，无 PyQt5 跳过） |

## 这里有什么

| 文件 | 干什么 | 谁在用 |
| --- | --- | --- |
| `run_checks.py` | 上面那个总入口（支持 `--jobs` 并行） | 开发时手动跑 / 交付前自查 |
| `run_unittest_parallel.py` | 按 `tests/test_*.py` 模块并行运行 unittest，汇总测试数 | `run_checks.py` / 手动 |
| `viewer_smoke.js` | `lib/tools/viewer.html` 的冒烟测试（最小 DOM 环境，不启动浏览器） | `run_checks.py` / 手动 |
| `sections_editor_smoke.js` | 分段编辑器的冒烟测试（把 `#core` 纯逻辑取出来跑） | `run_checks.py` / 手动 |
| `player_smoke.js` | 跟播播放器的冒烟测试（`#core` 的区间/文档/当前段/空隙逻辑 + 静态检查） | `run_checks.py` / 手动 |
| `gui_smoke.py` | PyQt5 GUI 冒烟（offscreen）：纯拼参函数、窗口与控件、真跑一次分析/分段、本地预览服务 | `run_checks.py` / 手动 |

**`lib/tools/dev/`** 放的是"不属于日常外围工具"的 Python 模块：
`synth.py`（测试/示例共用的音频合成）、`corpus_audit.py`（语料审计，支持 `--jobs` / `--cache`）、
`audit_runner.py` / `audit_worker.py`（子进程分片与缓存执行器）、`netease.py`（网易云歌单搬运）、
`netease_playlist.py`（批量解析 song_id / 外链下载）、`mtg_jamendo.py`（MTG-Jamendo 标签均衡选集与下载）、
`mtg_jamendo_repair.py`（下载失败曲目的同标签补位）、`train_labels.py`（标签系统样本整理与顺序训练）、`mtg_audit.py`（MTG 主表治理与 60 秒分布审计）、`mtg_stage2.py`（MTG 向量 AUC 与库模式门槛复现）、`mtg_stage3.py`（MTG 小样本自动分段与 --whole 对账）、`mtg_stage4.py`（MTG 史诗感构念外部验证）、`mtg_baseline.py`（旧 313/303 语料同引擎重审）、`openmic_data.py`（OpenMIC 数据清单/分组）、`openmic_features.py`（OpenMIC 窗口特征缓存）、`train_instruments.py`（OpenMIC 器乐多标签训练）、`instrument_robustness.py`（器乐校准/拒识/描述轴审计）、`instrument_descriptor_seeds.py`（多随机种子描述轴对比）、`instrument_external_audit.py`（MTG 弱标签外部域与长音频一致性）、`instrument_gating_sweep.py`（置信度/窗口支持率扫描）、`instrument_external_subset.py`（FSD50K/Slakh 目标类清单生成）、`instrument_external_benchmark.py`（FSD50K/Slakh 外部 benchmark 评估）、`instrument_external_error_analysis.py`（外部错误分析）、`openmic_features_v2.py`（instrument-features-v2 缓存提取）、`instrument_training_experiments.py`（训练策略候选实验，含噪声/正样本权重选项）、`instrument_external_calibration.py`（dev 校准）、`instrument_external_calibration_eval.py`（冻结 benchmark 验收）、`instrument_external_download.py`（单文件分块多线程、顺序下载与进度）、`instruments/policy.py`（器乐黑白名单）、`tag_audit.py`（标签审计）、
`make_demo_audio.py`（生成 `data/` 下的示例 WAV）；导入分别是
`from tools.dev.synth import ...`、`from tools.dev import corpus_audit, tag_audit, make_demo_audio`。

## 约定

`dev/` 里的东西**不 import `mood`**（`synth.py` 只依赖标准库），这样测试基础设施不会
反过来依赖被测代码；需要合成的音频一律可复现（同样的参数永远同样的字节）。

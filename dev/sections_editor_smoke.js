#!/usr/bin/env node
/* 分段草稿编辑器的冒烟测试：不启动浏览器，只验证
   1) 单文件 HTML 的自包含与关键控件；
   2) `#core` 里那套纯逻辑（时间、调性、草稿解析与导出、重叠/空隙、合并）；
   3) 导出的草稿能被 Python 侧 `mood.sections.parse_sections` 原样读回（打印出来交给外部校验）。
   用法：node dev/sections_editor_smoke.js [--dump 导出样本路径] */
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const HTML_PATH = path.join(ROOT, 'lib', 'tools', 'sections_editor.html');
const html = fs.readFileSync(HTML_PATH, 'utf8');

let failures = 0;
let checks = 0;

function ok(label, condition, detail) {
  checks += 1;
  if (condition) return;
  failures += 1;
  console.log(`[FAIL] ${label}${detail ? '  ' + detail : ''}`);
}

function equal(label, actual, expected) {
  const same = JSON.stringify(actual) === JSON.stringify(expected);
  ok(label, same, same ? '' : `期望 ${JSON.stringify(expected)} 实际 ${JSON.stringify(actual)}`);
}

function throws(label, fn, needle) {
  checks += 1;
  try {
    fn();
    failures += 1;
    console.log(`[FAIL] ${label}  期望抛错但没有`);
  } catch (error) {
    if (needle && String(error.message).indexOf(needle) < 0) {
      failures += 1;
      console.log(`[FAIL] ${label}  报错里没有「${needle}」：${error.message}`);
    }
  }
}

function close(label, actual, expected, tolerance) {
  const delta = Math.abs(Number(actual) - Number(expected));
  ok(label, delta <= (tolerance === undefined ? 0.011 : tolerance),
    `期望 ${expected} 实际 ${actual}`);
}

// ---- 1. 静态检查 ----
ok('HTML 是单文件（无 <script src=）', !/<script[^>]+src=/i.test(html));
ok('HTML 不引用外部地址', !/https?:\/\//i.test(html));
for (const id of ['wave', 'audio-input', 'draft-input', 'export-btn', 'new-btn', 'f-title', 'f-start', 'f-end', 'f-bpm', 'f-key', 'rows', 'tap-pad', 'tap-bpm', 'tap-meta', 'undo-btn', 'redo-btn', 'opt-snap-playhead']) {
  ok(`有 #${id}`, new RegExp(`id="${id}"`).test(html));
}
ok('列表双击段落可跳转（dblclick）', /rowsBody\.addEventListener\('dblclick'/.test(html));
ok('列表单击选中原地更新不重建 rowsBody（保住 dblclick）',
  /function markSelectedRow/.test(html) && /selectIndex\(index, true\)/.test(html)
  && /if \(keepList\)/.test(html));
ok('Ctrl+点击段落定位列表行', /function locateSectionInList/.test(html) && /event\.ctrlKey/.test(html));
ok('点击播放区跳转仅在暂停时生效', /function movePlayhead/.test(html) && /if \(onlyPaused && !audio\.paused\)/.test(html));
ok('吸附到播放指针接入 snapContext', /opt-snap-playhead/.test(html) && /edges\.push\(playhead\)/.test(html));
ok('全局撤销/重做与 Ctrl+Z 快捷键', /function undoEdit/.test(html) && /function redoEdit/.test(html) && /undo-btn/.test(html));
ok('Shift 平移步长已调小', /viewSpan\(\) \* 0\.05/.test(html));
ok('当前时间可编辑（回车/失焦提交）', /id="time-current"[^>]*class="time-input"/.test(html) && /function commitTimeEdit/.test(html));
ok('时间网格线加粗提亮', /rgba\(255, 255, 255, \.16\)/.test(html) && /ctx2d\.lineWidth = 1\.5/.test(html));

const coreMatch = html.match(/<script id="core">([\s\S]*?)<\/script>/);
ok('能找到 #core 脚本块', Boolean(coreMatch));
const uiMatch = html.match(/<script id="ui">([\s\S]*?)<\/script>/);
ok('能找到 #ui 脚本块', Boolean(uiMatch));
if (uiMatch) {
  let uiSyntaxOk = true;
  try {
    new vm.Script(uiMatch[1], { filename: 'sections_editor.html#ui' });
  } catch (error) {
    uiSyntaxOk = false;
    console.log(`[FAIL] #ui 脚本语法错误：${error.message}`);
  }
  ok('#ui 脚本语法正确', uiSyntaxOk);

  const referenced = new Set();
  const pattern = /(?:getElementById|\$)\(\s*'([A-Za-z0-9_-]+)'\s*\)/g;
  let match;
  while ((match = pattern.exec(uiMatch[1])) !== null) referenced.add(match[1]);
  const missing = [...referenced].filter((id) => !new RegExp(`id="${id}"`).test(html));
  equal('UI 引用的 id 都存在', missing, []);
}
if (!coreMatch) {
  console.log('无法继续：缺少 #core 脚本');
  process.exit(1);
}

const sandbox = {};
vm.createContext(sandbox);
vm.runInContext(coreMatch[1], sandbox, { filename: 'sections_editor.html#core' });
const Core = sandbox.SectionsCore;
ok('导出了 SectionsCore', Boolean(Core));
if (!Core) {
  console.log('无法继续：没有 SectionsCore');
  process.exit(1);
}

// ---- 2. 时间 ----
equal('parseClock 秒', Core.parseClock('12.5'), 12.5);
equal('parseClock 分:秒', Core.parseClock('0:12.5'), 12.5);
equal('parseClock 分:秒两位', Core.parseClock('1:01.44'), 61.44);
equal('parseClock 时:分:秒', Core.parseClock('1:02:03'), 3723);
throws('parseClock 秒超过 59 报错', () => Core.parseClock('1:60'), '秒应在');
throws('parseClock 乱写报错', () => Core.parseClock('abc'), '无法解析时间');
throws('parseClock 负数报错', () => Core.parseClock('-2'), '不能为负数');

equal('formatClock 8.5', Core.formatClock(8.5), '0:08.50');
equal('formatClock 61.44', Core.formatClock(61.44), '1:01.44');
equal('formatClock 3723.45', Core.formatClock(3723.45), '1:02:03.45');
equal('formatClock 0', Core.formatClock(0), '0:00.00');
equal('formatClock 与 parseClock 往返', Core.parseClock(Core.formatClock(75.49)), 75.49);

// ---- 3. 调性 / bpm ----
equal('parseKey C', Core.parseKey('C'), { root: 'C', mode: 'major' });
equal('parseKey c 小写', Core.parseKey('c'), { root: 'C', mode: 'major' });
equal('parseKey Am', Core.parseKey('Am'), { root: 'A', mode: 'minor' });
equal('parseKey F#m', Core.parseKey('F#m'), { root: 'F#', mode: 'minor' });
equal('parseKey Bb', Core.parseKey('Bb'), { root: 'Bb', mode: 'major' });
equal('parseKey Db 大调', Core.parseKey('Db 大调'), { root: 'Db', mode: 'major' });
equal('parseKey G小调', Core.parseKey('G小调'), { root: 'G', mode: 'minor' });
equal('parseKey D♭m', Core.parseKey('D♭m'), { root: 'Db', mode: 'minor' });
equal('parseKey 空 -> null', Core.parseKey('   '), null);
throws('parseKey H 报错', () => Core.parseKey('H'), '调性写法');
throws('parseKey C dorian 报错', () => Core.parseKey('C dorian'), '调性写法');
equal('keyLabel 小调', Core.keyLabel({ root: 'G', mode: 'minor' }), 'G 小调');

equal('validateBpm 空 -> null', Core.validateBpm(''), null);
equal('validateBpm 数值', Core.validateBpm(' 128 '), 128);
throws('validateBpm 太小', () => Core.validateBpm('5'), '20~400');
throws('validateBpm 非数字', () => Core.validateBpm('快'), '必须是数字');

// ---- 3.1 敲击测速（tap BPM） ----
equal('tapBpm 空 -> null', Core.tapBpm([]).bpm, null);
equal('tapBpm 单次敲击 -> null', Core.tapBpm([1.0]).bpm, null);
close('tapBpm 每 0.5 秒 -> 120 BPM', Core.tapBpm([10, 10.5, 11, 11.5, 12]).bpm, 120, 0.05);
equal('tapBpm 计数', Core.tapBpm([10, 10.5, 11, 11.5, 12]).count, 5);
equal('tapBpm 两次敲击 (0.75 秒) -> 80 BPM', Core.tapBpm([0, 0.75]).bpm, 80);
equal('tapBpm 忽略离群间隔', Core.tapBpm([0, 0.5, 1.0, 1.5, 2.0, 2.95]).bpm, 120);
equal('tapBpm 间隔过慢 -> null', Core.tapBpm([0, 10]).bpm, null);
equal('tapBpm 间隔过快 -> null', Core.tapBpm([0, 0.05]).bpm, null);

// ---- 4. 草稿解析 ----
const SAMPLE = [
  '\ufeff# 注释行以 # 开头，空行忽略',
  '',
  'intro=0:00-0:12.1, bpm=120',
  '主歌=0:12.1-0:32.5 key=Gm',
  '副歌=0:32.5-1:01.44, bpm=125 key=G',
].join('\n');

const parsed = Core.parseDraft(SAMPLE);
equal('草稿行数', parsed.sections.length, 3);
equal('第 1 段', [parsed.sections[0].title, parsed.sections[0].start, parsed.sections[0].end, parsed.sections[0].bpm, parsed.sections[0].keyRaw],
  ['intro', 0, 12.1, 120, '']);
equal('第 2 段 key', [parsed.sections[1].key.root, parsed.sections[1].key.mode, parsed.sections[1].keyRaw],
  ['G', 'minor', 'Gm']);
equal('第 3 段省略逗号也能读', [parsed.sections[2].bpm, parsed.sections[2].keyRaw], [125, 'G']);
equal('解析不改顺序', parsed.sections.map((item) => item.title), ['intro', '主歌', '副歌']);
equal('解析无警告', parsed.warnings.length, 0);

throws('草稿缺 = 报错', () => Core.parseDraft('intro 0-10'), '缺少');
throws('草稿区间倒置报错', () => Core.parseDraft('a=0:10-0:05'), '起点必须早于终点');
throws('草稿未知参数报错', () => Core.parseDraft('a=0:00-0:10, tempo=120'), '不认识的参数');
throws('草稿 bpm 越界报错', () => Core.parseDraft('a=0:00-0:10, bpm=5'), '20~400');

const overlapping = Core.parseDraft('a=0:00-0:06\nb=0:04-0:10\n');
equal('重叠被识别', overlapping.warnings.length, 1);
equal('重叠对', [overlapping.warnings[0].indexOf('a') >= 0, overlapping.warnings[0].indexOf('b') >= 0], [true, true]);

// ---- 5. 导出与往返 ----
const sections = Core.parseDraft(SAMPLE).sections;
const text = Core.draftText(sections, { source: 'demo.wav', duration: 61.44 });
ok('导出带注释头', text.startsWith('# 分段草稿'));
ok('导出带来源', text.indexOf('# 来源：demo.wav') === 0 + text.indexOf('# 来源：'));
equal('导出行格式', text.split('\n').filter((line) => line && line[0] !== '#'),
  ['intro=0:00.00-0:12.10, bpm=120', '主歌=0:12.10-0:32.50, key=Gm', '副歌=0:32.50-1:01.44, bpm=125, key=G']);

const again = Core.parseDraft(text);
equal('往返后段数', again.sections.length, 3);
equal('往返后内容一致', again.sections.map((item) => [item.title, item.start, item.end, item.bpm, item.keyRaw]),
  sections.map((item) => [item.title, item.start, item.end, item.bpm, item.keyRaw]));

// ---- 6. 统计与合并 ----
equal('覆盖时长（有重叠时不重复计）', Core.coveredSeconds(Core.parseDraft('a=0:00-0:06\nb=0:04-0:10\n').sections), 10);
equal('空隙', Core.findGaps(Core.parseDraft('a=0:00-0:06\nb=0:08-0:10\n').sections).map((gap) => [gap.start, gap.end]), [[6, 8]]);
// 最大终点不能取"起点最靠后那段"的终点：嵌套/重叠时会算小，状态栏的「超出音频」就会停在旧值
equal('maxEnd 基本', Core.maxEnd(Core.parseDraft('a=0:00-0:06\nb=0:06-0:10\n').sections), 10);
equal('maxEnd 起点靠后的段更短', Core.maxEnd(Core.parseDraft('a=0:00-0:30\nb=0:05-0:10\n').sections), 30);
equal('maxEnd 重叠', Core.maxEnd(Core.parseDraft('a=0:00-0:20\nb=0:10-0:40\nc=0:15-0:25\n').sections), 40);
equal('maxEnd 空列表', Core.maxEnd([]), 0);
const merged = Core.mergeWithNext(Core.parseDraft('a=0:00-0:06\nb=0:06-0:10\nc=0:10-0:14\n').sections, 0);
equal('合并后剩两段', merged.length, 2);
equal('合并区间', [merged[0].start, merged[0].end], [0, 10]);
throws('末段没有下一段', () => Core.mergeWithNext(Core.parseDraft('a=0:00-0:06\n').sections, 0), '没有下一段');

// ---- 6.5 视野缩放 ----
const FULL = { start: 0, end: 1873.6 };
equal('全曲窗口不变', Core.clampWindow(FULL, 1873.6), { start: 0, end: 1873.6 });
const zoomed = Core.zoomWindow(FULL, 600, 2, 1873.6);
close('缩放后宽度减半', zoomed.end - zoomed.start, 936.8, 0.2);
ok('缩放锚点留在视野里', zoomed.start <= 600 && 600 <= zoomed.end, JSON.stringify(zoomed));
const narrow = Core.zoomWindow({ start: 10, end: 10.2 }, 10.1, 100, 100);
close('缩放停在最小宽度 0.5 秒', narrow.end - narrow.start, 0.5, 1e-6);
equal('缩小不会超出全曲', Core.zoomWindow({ start: 0, end: 10 }, 5, 0.01, 100),
  { start: 0, end: 100 });
equal('平移到左边界止住', Core.panWindow({ start: 10, end: 20 }, -100, 100), { start: 0, end: 10 });
equal('平移到右边界止住', Core.panWindow({ start: 90, end: 100 }, 100, 100), { start: 90, end: 100 });
equal('视野比全曲宽时收成全曲', Core.clampWindow({ start: -5, end: 500 }, 100), { start: 0, end: 100 });

// ---- 6.6 网格与吸附 ----
equal('niceStep 31 分钟整曲', Core.niceStep(1873.6, 40), 60);
equal('niceStep 4 分钟视野', Core.niceStep(237.3, 40), 10);
equal('niceStep 很短视野', Core.niceStep(3, 40), 0.1);

equal('snapTime 网格在阈值内才吸', Core.snapTime(29.2, { gridStep: 30, threshold: 2 }), 30);
equal('snapTime 网格超出阈值不吸（可在格间自由落点）',
  Core.snapTime(25, { gridStep: 30, threshold: 2 }), 25);
equal('snapTime 无吸附原样返回', Core.snapTime(12.345, {}), 12.345);
equal('snapTime 边界磁吸', Core.snapTime(25.6, { edges: [25.5], threshold: 0.5 }), 25.5);
equal('snapTime 超出阈值不吸', Core.snapTime(27, { edges: [25.5], threshold: 0.5 }), 27);
equal('snapTime 网格与边界取更近的', Core.snapTime(29, { gridStep: 30, edges: [28.9], threshold: 2 }), 28.9);

const moved = Core.snapMove(28.4, 38.4, { gridStep: 30, threshold: 2 });
equal('snapMove 靠近网格才吸（起点 28.4→30）', [moved.start, moved.end], [30, 40]);
const movedFree = Core.snapMove(12.4, 22.4, { gridStep: 30, threshold: 2 });
equal('snapMove 离网格远时不动', [movedFree.start, movedFree.end], [12.4, 22.4]);
const movedEdge = Core.snapMove(10.2, 19.8, { edges: [20], threshold: 0.5 });
equal('snapMove 吸到边界且段长不变', [movedEdge.start, movedEdge.end,
  Math.round((movedEdge.end - movedEdge.start) * 100) / 100], [10.4, 20, 9.6]);
const freeMove = Core.snapMove(10.2, 20.2, {});
equal('snapMove 不吸附时不动', [freeMove.start, freeMove.end], [10.2, 20.2]);

// ---- 7. 输出样本给外部校验 ----
const dumpIndex = process.argv.indexOf('--dump');
if (dumpIndex > 0 && process.argv[dumpIndex + 1]) {
  fs.writeFileSync(process.argv[dumpIndex + 1], text, 'utf8');
  console.log(`导出样本已写入 ${process.argv[dumpIndex + 1]}`);
}

console.log(`\n${checks - failures}/${checks} 项通过`);
if (failures) {
  console.log('存在失败用例');
  process.exit(1);
}
console.log('全部通过');

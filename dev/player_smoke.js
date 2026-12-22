#!/usr/bin/env node
/* player.html 的冒烟测试：不启动浏览器，验证
   1) 单文件 HTML 自包含、两个文件入口与关键控件存在；
   2) `#core` 的纯逻辑（时间格式、区间解析、文档解析、当前段落查找、空隙检测）；
   3) 传入真实 JSON 产物时（如 result3.json）也能解析出有序段落。
   用法：node dev/player_smoke.js [分段文档.json ...] */
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const HTML_PATH = path.join(ROOT, 'lib', 'tools', 'player.html');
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

// ---- 1. 静态检查 ----
ok('HTML 是单文件（无 <script src=）', !/<script[^>]+src=/i.test(html));
ok('HTML 不引用外部地址', !/https?:\/\//i.test(html));
ok('有 <audio> 元素', /<audio[^>]+id="audio"/.test(html));
for (const id of ['audio', 'audio-file', 'json-file', 'play-btn', 'seek', 'now-time',
                  'total-time', 'track-map', 'playhead', 'segment-panel', 'meta',
                  'theme-btn', 'player-hint']) {
  ok(`有 #${id}`, new RegExp(`id="${id}"`).test(html));
}

const coreMatch = html.match(/<script id="core">([\s\S]*?)<\/script>/);
ok('能找到 #core 脚本块', Boolean(coreMatch));
const uiMatch = html.match(/<script id="ui">([\s\S]*?)<\/script>/);
ok('能找到 #ui 脚本块', Boolean(uiMatch));
if (uiMatch) {
  let syntaxOk = true;
  try {
    new vm.Script(uiMatch[1], { filename: 'player.html#ui' });
  } catch (error) {
    syntaxOk = false;
    console.log(`[FAIL] #ui 脚本语法错误：${error.message}`);
  }
  ok('#ui 脚本语法正确', syntaxOk);
  ok('#ui 与 #core 的连接存在（PlayerCore）', /PlayerCore/.test(uiMatch[1]));
  const referenced = new Set();
  const pattern = /\$\(\s*'#([A-Za-z0-9_-]+)'\s*\)/g;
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
vm.runInContext(coreMatch[1], sandbox, { filename: 'player.html#core' });
const Core = sandbox.PlayerCore;
ok('导出了 PlayerCore', Boolean(Core));
if (!Core) {
  console.log('无法继续：没有 PlayerCore');
  process.exit(1);
}

// ---- 2. 时间与区间 ----
equal('formatClock 0', Core.formatClock(0), '0:00');
equal('formatClock 5.9', Core.formatClock(5.9), '0:05');
equal('formatClock 65.5', Core.formatClock(65.5), '1:05');
equal('formatClock 3723', Core.formatClock(3723), '62:03');
equal('formatClock 负数', Core.formatClock(-2), '0:00');
equal('formatClock 空值', Core.formatClock(null), '—');

equal('parseRange 基本', Core.parseRange('0-12'), { start: 0, end: 12 });
equal('parseRange 带空格与小数', Core.parseRange(' 0 - 14.77 '), { start: 0, end: 14.77 });
equal('parseRange 短横线变体', Core.parseRange('12–32'), { start: 12, end: 32 });
equal('parseRange 长横线', Core.parseRange('32—48'), { start: 32, end: 48 });
equal('parseRange 波浪线', Core.parseRange('3~4.5'), { start: 3, end: 4.5 });
equal('parseRange 对象', Core.parseRange({ start: 1, end: 2 }), { start: 1, end: 2 });
equal('parseRange 坏输入',
  ['', 'abc', '5', '10-5', '-1-5', null, undefined].map((value) => Core.parseRange(value)),
  [null, null, null, null, null, null, null]);

// ---- 3. 文档解析 ----
function report(title, dominant) {
  return { title, dominant: dominant || '平静', valence: 0.1, arousal: 0.4, energy: 0.5, intensity: 0.3, confidence: 0.7 };
}

const doc = {
  source: 'demo.wav',
  version: 'test',
  section_count: 3,
  analysis: {
    '0': { title: '引子', range: '0-12', report: report('引子') },
    '1': { title: '主歌', range: '12-32', report: report('主歌', '激昂') },
    '2': { title: '尾声', range: '32-48', report: report('尾声', '伤感') }
  },
  finalReport: { total_duration: 48 }
};

const parsed = Core.parseDocument(doc);
equal('分段文档 mode', parsed.mode, 'sections');
equal('分段文档段数', parsed.sections.length, 3);
equal('分段标题/顺序', parsed.sections.map((s) => s.title), ['引子', '主歌', '尾声']);
equal('分段区间', parsed.sections.map((s) => [s.start, s.end]), [[0, 12], [12, 32], [32, 48]]);
equal('分段编号', parsed.sections.map((s) => s.index), [1, 2, 3]);
ok('report 引用原对象', parsed.sections[0].report === doc.analysis['0'].report);

const shuffled = {
  analysis: {
    '0': { title: '尾声', range: '32-48', report: report('尾声') },
    '1': { title: '引子', range: '0-12', report: report('引子') },
    '2': { title: '主歌', range: '12-32', report: report('主歌') }
  }
};
equal('乱序 analysis 会按时间重排', Core.parseDocument(shuffled).sections.map((s) => s.start), [0, 12, 32]);

const fallback = Core.parseDocument({
  analysis: {
    '0': { title: '无 range', report: { title: 'x', audio: { segment_start: 5, segment_end: 9 } } },
    '1': { title: '坏 range', range: 'oops', report: { title: 'y', audio: { segment_start: 9, segment_end: 12 } } },
    '2': { title: '缺区间', report: { title: 'z' } }
  }
});
equal('range 缺失时回退 report.audio', fallback.sections.map((s) => [s.start, s.end]), [[5, 9], [9, 12]]);
equal('缺区间的段落被跳过并计数', fallback.skipped, 1);

const single = Core.parseDocument({
  title: '整曲', dominant: '平静', valence: 0.2,
  audio: { segment_start: 0, segment_end: 30, duration: 30 }
});
equal('单曲报告 mode', single.mode, 'single');
equal('单曲报告一段', single.sections.map((s) => [s.start, s.end]), [[0, 30]]);
equal('单曲标题', single.sections[0].title, '整曲');

const compactSingle = Core.parseDocument({ title: '精简', dominant: '平静', valence: 0.1 });
equal('精简单曲报告没有 audio 时区间为 0（由播放器时长补）', compactSingle.sections[0].end, 0);

throws('parseDocument 拒绝 null', () => Core.parseDocument(null), '需要 JSON 对象');
throws('parseDocument 拒绝数组', () => Core.parseDocument([doc]), '需要 JSON 对象');
throws('parseDocument 拒绝无法识别的对象', () => Core.parseDocument({ hello: 1 }), '无法识别');
throws('parseDocument 拒绝空 analysis', () => Core.parseDocument({ analysis: {} }), '没有带时间区间');
throws('parseDocument 拒绝没有区间的 analysis', () => Core.parseDocument({
  analysis: { '0': { title: 'x', report: { title: 'x' } } }
}), '没有带时间区间');

// ---- 4. 当前段落 / 下一段 / 空隙 ----
const sections = parsed.sections;
equal('sectionAt 0', Core.sectionAt(sections, 0).title, '引子');
equal('sectionAt 11.99', Core.sectionAt(sections, 11.99).title, '引子');
equal('sectionAt 边界 12 进入下一段', Core.sectionAt(sections, 12).title, '主歌');
equal('sectionAt 31.99', Core.sectionAt(sections, 31.99).title, '主歌');
equal('sectionAt 32', Core.sectionAt(sections, 32).title, '尾声');
equal('sectionAt 47.99', Core.sectionAt(sections, 47.99).title, '尾声');
equal('sectionAt 结尾外为 null', Core.sectionAt(sections, 48), null);
equal('sectionAt 负数', Core.sectionAt(sections, -1), null);

const gapped = [
  { index: 1, title: 'A', start: 0, end: 10 },
  { index: 2, title: 'B', start: 20, end: 30 }
];
equal('空隙内没有当前段', Core.sectionAt(gapped, 15), null);
equal('空隙边界：10 不在 A', Core.sectionAt(gapped, 10), null);
equal('空隙后 20 进入 B', Core.sectionAt(gapped, 20).title, 'B');
equal('下一段：5 → B', Core.nextSection(gapped, 5).title, 'B');
equal('下一段：25 → 无', Core.nextSection(gapped, 25), null);
equal('空隙检测', Core.findGaps(gapped), [{ start: 10, end: 20 }]);
equal('连续分段没有空隙', Core.findGaps(sections), []);
equal('重叠分段不算空隙', Core.findGaps([
  { start: 0, end: 20 }, { start: 10, end: 30 }
]), []);

const overlapped = [
  { index: 1, title: '长', start: 0, end: 20 },
  { index: 2, title: '新', start: 10, end: 30 }
];
equal('重叠时较早的段先命中', Core.sectionAt(overlapped, 5).title, '长');
equal('重叠时取较晚开始的段', Core.sectionAt(overlapped, 10).title, '新');
equal('重叠区末段', Core.sectionAt(overlapped, 25).title, '新');
equal('重叠范围外', Core.sectionAt(overlapped, 31), null);

// ---- 5. 真实产物 ----
for (const arg of process.argv.slice(2)) {
  const file = path.resolve(process.cwd(), arg);
  if (!fs.existsSync(file)) {
    ok(`真实文件存在：${arg}`, false, '文件不存在');
    continue;
  }
  const data = JSON.parse(fs.readFileSync(file, 'utf8'));
  const real = Core.parseDocument(data);
  ok(`真实文件可解析：${arg}`, real.sections.length > 0);
  const ascending = real.sections.every((s, i) => i === 0 || s.start >= real.sections[i - 1].start);
  ok(`真实文件段落按时间升序：${arg}`, ascending);
  const sane = real.sections.every((s) => s.end > s.start && typeof s.report === 'object' && s.report !== null);
  ok(`真实文件每段都有区间与报告：${arg}`, sane);
  const sample = real.sections[0];
  const at = Core.sectionAt(real.sections, (sample.start + sample.end) / 2);
  ok(`真实文件中点落在段落内：${arg}`, Boolean(at));
  ok(`真实文件共有段：${arg}`, real.sections.length === Object.keys(data.analysis || {}).length,
     `解析 ${real.sections.length}`);
}

if (failures) {
  console.log(`\n播放器冒烟失败：${failures} 项不通过（共 ${checks} 项）`);
  process.exit(1);
}
console.log(`播放器冒烟全部通过：${checks} 项`);

#!/usr/bin/env node
/*
 * viewer.html 的冒烟测试：用最小 DOM 环境跑一遍渲染逻辑，检查三种输入都能出结构。
 * 需要 Node.js（仅开发用；运行时零依赖）。
 *
 *   node dev/viewer_smoke.js                    # 用内置的最小样例
 *   node dev/viewer_smoke.js 报告.json [更多.json]  # 用真实产物验证
 */
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const html = fs.readFileSync(path.join(ROOT, 'lib', 'tools', 'viewer.html'), 'utf8');
const script = html.match(/<script>([\s\S]*)<\/script>/)[1];

// 歌曲地图的时间标尺：5 个标签必须按时间比例（0/25/50/75/100%）绝对定位，
// 不能用五等分的 grid 左对齐，否则「7:37 / 15:14 / 22:51」会挤在 20/40/60% 处。
const rulerCss = /\.ticks\{position:relative/.test(html) && /\.ticks span\{position:absolute/.test(html);
const rulerJs = /left: \(i \* 25\) \+ '%'/.test(html);
if (!rulerCss || !rulerJs) {
  console.log('[FAIL] 歌曲地图时间标尺应按 0/25/50/75/100% 绝对定位');
  process.exitCode = 1;
} else {
  console.log('[ok] 歌曲地图时间标尺按 0/25/50/75/100% 等距定位');
}

const VOID = new Set(['meta', 'br', 'hr', 'img', 'input', 'link', 'area', 'base', 'col', 'embed', 'source', 'track', 'wbr']);

function createDocument() {
  const byId = new Map();

  class Node {
    constructor(tag, nodeType) {
      this.tagName = tag;
      this.nodeType = nodeType || 1;
      this.children = [];
      this.attributes = {};
      this.style = {};
      this.className = '';
      this._text = '';
      this.listeners = {};
      this.classList = {
        add: (name) => { this.className = (this.className + ' ' + name).trim(); },
        remove: (name) => { this.className = this.className.replace(name, '').trim(); },
      };
    }
    setAttribute(key, value) {
      this.attributes[key] = String(value);
      if (key === 'id') byId.set(String(value), this);
    }
    getAttribute(key) { return this.attributes[key]; }
    appendChild(child) {
      if (child.nodeType === 11) {
        child.children.forEach((item) => this.appendChild(item));
        child.children = [];
        return child;
      }
      this.children.push(child);
      return child;
    }
    removeChild(child) { this.children = this.children.filter((item) => item !== child); }
    addEventListener(name, fn) { (this.listeners[name] = this.listeners[name] || []).push(fn); }
    get textContent() {
      if (this.nodeType === 3) return this._text;
      return this.children.map((item) => item.textContent).join('');
    }
    set textContent(value) {
      this.children = [];
      this._text = String(value);
      if (this._text !== '') {
        const text = new Node('#text', 3);
        text._text = this._text;
        this.children.push(text);
      }
    }
    querySelector(selector) {
      return selector.startsWith('#') ? byId.get(selector.slice(1)) || null : null;
    }
    closest(selector) {
      return selector.startsWith('#') && this.attributes.id === selector.slice(1) ? this : null;
    }
    select() {}
    scrollIntoView() {}
  }

  const document = {
    readyState: 'complete',
    documentElement: new Node('html'),
    body: new Node('body'),
    createElement: (tag) => new Node(tag, 1),
    createElementNS: (ns, tag) => new Node(tag, 1),
    createTextNode: (text) => { const node = new Node('#text', 3); node._text = String(text); return node; },
    createDocumentFragment: () => new Node('#fragment', 11),
    addEventListener: () => {},
    querySelector: (selector) => (selector.startsWith('#') ? byId.get(selector.slice(1)) || null : null),
    execCommand: () => true,
  };

  ['app', 'meta', 'search', 'file', 'theme'].forEach((id) => {
    const node = new Node('div', 1);
    node.attributes.id = id;
    byId.set(id, node);
    document.body.appendChild(node);
  });

  return { document, byId };
}

function run(doc, data) {
  const { document, byId } = createDocument();
  const storage = new Map();
  const window = {
    __MOOD_DATA__: data,
    document,
    location: { search: '' },
    matchMedia: () => ({ matches: false }),
    scrollTo: () => {},
    addEventListener: () => {},
    navigator: { clipboard: null },
    localStorage: { getItem: (k) => (storage.has(k) ? storage.get(k) : null), setItem: (k, v) => storage.set(k, v) },
  };
  const sandbox = {
    window, document, navigator: window.navigator, localStorage: window.localStorage,
    URL: { createObjectURL: () => 'blob:test' }, Blob: function Blob() {}, FileReader: function FileReader() {},
    URLSearchParams, setTimeout, console, JSON, Math, Object, Array, String, Number, isNaN, Boolean,
    fetch: () => Promise.reject(new Error('no fetch')),
  };
  vm.createContext(sandbox);
  try {
    vm.runInContext(script, sandbox, { filename: 'viewer.html#script', timeout: 15000 });
  } catch (error) {
    return { error: error.message };
  }
  const app = byId.get('app');
  const stats = { tr: 0, seg: 0, svg: 0, details: 0 };
  (function walk(node) {
    if (String(node.className || '').split(' ').indexOf('seg') >= 0) stats.seg++;
    if (node.tagName === 'tr') stats.tr++;
    if (node.tagName === 'svg') stats.svg++;
    if (node.tagName === 'details') stats.details++;
    node.children.forEach(walk);
  })(app);
  return { text: app.textContent, stats };
}

function tinyReport(title, valence, arousal, dominant) {
  return {
    title, source: 'builtin', source_kind: 'audio',
    valence, arousal, intensity: 0.5, confidence: 0.7, energy: 0.46,
    dominant, description: dominant, mixture: [[dominant, 0.7], ['平静', 0.3]],
    tags: [dominant], tag_weights: [{ tag: dominant, weight: 1 }],
    polarities: { positive: 0.6, negative: 0.3, neutral: 0.1 },
    label_state: 'decided', label_margin: 0.4, label_confidence: 1,
    dimension_confidence: { valence: 0.7, arousal: 0.6 },
    segments: [],
    descriptors: [{ source: 'audio', group: '音色', name: '亮度', value: '均衡', detail: '质心 900 Hz' }],
    texture: {
      signature: '均衡 · 律动较弱', qualifiers: ['均衡'], share: 0.5,
      axes: { 明亮度: 0.5, 谐波性: 0.6, 颗粒: 0.4, 起音: 0.5, 低频: 0.4, 能量: 0.46 },
      summary: '音色均衡。',
    },
    audio: {
      tempo_bpm: 120, tempo_strength: 0.6, onset_rate: 2, rms_db: -14, dynamic_db: 10,
      centroid_hz: 900, high_ratio: 0.1, low_ratio: 0.3, zcr: 800, key: 'C 大调',
      mode_strength: 0.6, container: 'WAV', codec: 'PCM 16 bit', sample_rate: 44100,
      analysis_rate: 5512, segment_start: 0, segment_end: 5, cues: [],
    },
    summary: '内置样例',
  };
}

function tinySectionDoc() {
  const a = tinyReport('主歌', -0.6, 0.2, '伤感');
  const b = tinyReport('副歌', 0.5, 0.7, '激昂');
  const section = (index, title, start, end, report) => ({
    index, title, start, end, share: 0.5, valence: report.valence,
    arousal: report.arousal, energy: report.energy, dominant: report.dominant, confidence: 0.7,
    features: { 明亮度: 0.4, 颗粒: 0.5, 起音: 0.6, 低频: 0.4, 走向: 0.3 },
  });
  return {
    source: 'builtin.wav', section_count: 2,
    analysis: { 0: { title: '主歌', range: '0-5', report: a }, 1: { title: '副歌', range: '5-10', report: b } },
    finalReport: Object.assign(tinyReport('builtin', 0.1, 0.45, '伤感'), {
      source_kind: 'sections', total_duration: 10,
      sections: [section(1, '主歌', 0, 5, a), section(2, '副歌', 5, 10, b)],
      contrast: { valence_range: 1.1, arousal_range: 0.5, consistent: false },
      highlights: {
        most_intense: { title: '副歌', range: '5-10', valence: 0.5, arousal: 0.7 },
        most_positive: { title: '副歌', range: '5-10', valence: 0.5, arousal: 0.7 },
        most_negative: { title: '主歌', range: '0-5', valence: -0.6, arousal: 0.2 },
        largest_shift: { from: '主歌', to: '副歌', delta_valence: 1.1, delta_arousal: 0.5 },
      },
      coverage: {
        audio_duration: 10, span_duration: 10, covered_duration: 10, sum_duration: 10,
        coverage_ratio: 1, audio_coverage: 1, overlaps: [], gaps: [], out_of_order: false,
      },
    }),
  };
}

function expect(name, data, checks) {
  const result = run(null, data);
  if (result.error) {
    console.log('[FAIL] ' + name + ': ' + result.error);
    process.exitCode = 1;
    return;
  }
  const problems = [];
  (checks.text || []).forEach((needle) => {
    if (result.text.indexOf(needle) < 0) problems.push('缺少文本 ' + needle);
  });
  Object.keys(checks.stats || {}).forEach((key) => {
    const want = checks.stats[key];
    const got = result.stats[key];
    const ok = typeof want === 'function' ? want(got) : got === want;
    if (!ok) problems.push(key + ' 期望 ' + want + ' 实际 ' + got);
  });
  console.log('[' + (problems.length ? 'FAIL' : 'ok') + '] ' + name +
    '  tr=' + result.stats.tr + ' seg=' + result.stats.seg +
    ' svg=' + result.stats.svg + ' details=' + result.stats.details);
  problems.forEach((item) => console.log('        ' + item));
  if (problems.length) process.exitCode = 1;
}

const files = process.argv.slice(2);
if (files.length) {
  files.forEach((file) => {
    const data = JSON.parse(fs.readFileSync(file, 'utf8'));
    const isSections = Boolean(data.analysis && data.finalReport);
    expect(path.basename(file) + (isSections ? '（分段文档）' : '（报告）'), data, {
      text: isSections ? ['歌曲地图', '分段一览', '原始 JSON'] : ['原始 JSON'],
      stats: { details: (n) => n > 0 },
    });
  });
} else {
  expect('分段文档', tinySectionDoc(), {
    text: ['歌曲地图', '分段一览', '整体结论', '覆盖口径', '情绪曲线', '能量', '多维', '原始 JSON'],
    stats: { tr: 3, seg: 2, svg: (n) => n >= 2 },
  });
  expect('单曲报告', tinyReport('样例', 0.4, 0.6, '激昂'), {
    text: ['效价', '唤醒度', '能量', '音频特征', '描述特征', '原始 JSON'],
    // 单曲报告页现在是一整块面板 + 原始 JSON（details），不再是一摞可折叠块；
    // 这里只要求"报告字段与原始 JSON 都在"，不再按旧的 details 数量断言。
    stats: { details: (n) => n >= 2 },
  });
  expect('报告数组', [tinyReport('A', 0.4, 0.6, '激昂'), tinyReport('B', -0.4, 0.3, '伤感')], {
    text: ['报告列表', '点击一行查看完整报告'],
    stats: { tr: 3 },
  });
}

console.log(process.exitCode ? '存在失败用例' : '全部通过');

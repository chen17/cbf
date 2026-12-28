import { detectCBFExecutable, SCGRunner, CGBRunner } from './x86-cbf-vm.js';
import {
  STYLES,
  decodeSCGStrokes,
  decodeCGBStrokes,
  drawGuideGrid,
  renderStrokesToCanvas,
  renderBitmapToCanvas,
  hexToSCGBitmap24,
  exportStrokesToSVG,
} from './cbf-renderer.js';

// ---------------------------------------------------------------------------
// Cangjie 24-Key Radical Map & Keyboard Layout
// ---------------------------------------------------------------------------
const CJ_KEYS = {
  a: { zh: '日', g: 'phil', col: '#0284c7' },
  b: { zh: '月', g: 'phil', col: '#0284c7' },
  c: { zh: '金', g: 'phil', col: '#0284c7' },
  d: { zh: '木', g: 'phil', col: '#0284c7' },
  e: { zh: '水', g: 'phil', col: '#0284c7' },
  f: { zh: '火', g: 'phil', col: '#0284c7' },
  g: { zh: '土', g: 'phil', col: '#0284c7' },
  h: { zh: '竹', g: 'stroke', col: '#7c3aed' },
  i: { zh: '戈', g: 'stroke', col: '#7c3aed' },
  j: { zh: '十', g: 'stroke', col: '#7c3aed' },
  k: { zh: '大', g: 'stroke', col: '#7c3aed' },
  l: { zh: '中', g: 'stroke', col: '#7c3aed' },
  m: { zh: '一', g: 'stroke', col: '#7c3aed' },
  n: { zh: '弓', g: 'stroke', col: '#7c3aed' },
  o: { zh: '人', g: 'body', col: '#059669' },
  p: { zh: '心', g: 'body', col: '#059669' },
  q: { zh: '手', g: 'body', col: '#059669' },
  r: { zh: '口', g: 'body', col: '#059669' },
  s: { zh: '尸', g: 'shape', col: '#d97706' },
  t: { zh: '廿', g: 'shape', col: '#d97706' },
  u: { zh: '山', g: 'shape', col: '#d97706' },
  v: { zh: '女', g: 'shape', col: '#d97706' },
  w: { zh: '田', g: 'shape', col: '#d97706' },
  y: { zh: '卜', g: 'shape', col: '#d97706' },
  x: { zh: '難', g: 'spec', col: '#475569' },
  z: { zh: '重', g: 'spec', col: '#475569' },
};

const KB_ROWS = [
  ['q', 'w', 'e', 'r', 't', 'y', 'u', 'i', 'o', 'p'],
  ['a', 's', 'd', 'f', 'g', 'h', 'j', 'k', 'l'],
  ['z', 'x', 'c', 'v', 'b', 'n', 'm'],
];

const STUDIO_PRESETS = ['明', '國', '龍', '永', '道', '心', '驚', '倉', '頡', '福', '圓', '電'];

const PASSAGE_PRESETS = {
  manifesto: '倉頡造字，以二十四字根衍生萬字。\n朱邦復中文字形產生器：明黑圓楷隸五體同源，\n龍國永道，網路運算，不靠系統字型即時重現！',
  poem: '床前明月光，疑是地上霜。\n舉頭望明月，低頭思故鄉。\n　　　　　　——李白《靜夜思》',
  lanting: '永和九年，歲在癸丑，暮春之初，\n會于會稽山陰之蘭亭，修禊事也。\n群賢畢至，少長咸集。',
  test: '龍國圓團心永驚道福壽康寧\n運算網路通訊軟體設計\n床底店度陌陽陸頂通程舉頭路跑跳',
};

const DOJO_STAGES = [
  // Stage 0: 24 single-key radicals
  ['日', '月', '金', '木', '水', '火', '土', '竹', '戈', '十', '大', '中', '一', '弓', '人', '心', '手', '口', '尸', '廿', '山', '女', '田', '卜'],
  // Stage 1: Common 2-key chars
  ['明', '好', '林', '炎', '從', '品', '晶', '昌', '旦', '早', '古', '休', '休', '尖', '男', '安', '字', '忙', '思', '忠', '忍', '吉', '如', '出'],
  // Stage 2: Classic words & idioms
  ['倉', '頡', '永', '和', '中', '華', '文', '化', '天', '地', '風', '雨', '春', '夏', '秋', '冬', '山', '川', '星', '辰', '君', '子', '仁', '義'],
  // Stage 3: Complex Traditional characters
  ['龍', '國', '圓', '電', '腦', '網', '路', '運', '算', '體', '驚', '壽', '福', '德', '慧', '道', '靈', '鳳', '麟', '龜'],
];

// ---------------------------------------------------------------------------
// Global Application State
// ---------------------------------------------------------------------------
const state = {
  activeTab: 'studio',
  engine: 'cgb2000', // 'cgb2000' | 'scg1992'
  dbs: { cgb2000: null, scg1992: null }, // Loaded gzipped JSON stroke DBs
  vms: { cgb2000: null, scg1992: null }, // Live 16-bit x86 Runners (when user drops EXEs)

  // Studio state
  query: '明',
  currentCode: 'ab',
  currentChar: '明',
  styleKey: 'ming', // 'ming' | 'hei' | 'yuan' | 'kai' | 'li' | 'bitmap'
  hollow: false,
  italic: false,
  weightScale: 1.0,
  showNumbers: false,
  scgMode: 3,       // 0..3
  cgbSize: 64,      // 24..120
  cgbCl: 0,         // 0 or 2
  highlightIdx: -1,

  // Active render payload
  strokes: [],
  vmResult: null,   // Last live VM result if VM active
  anim: {
    playing: false,
    visibleCount: 0,
    partialT: 1.0,
    speed: 1.2,
    rafId: 0,
    lastTs: 0,
  },

  // Passage state
  passageStyle: 'ming',
  passageSize: 56,
  passageTheme: 'dark',
  passageHollow: false,
  passageItalic: false,

  // Dojo state
  dojo: {
    stage: 0,
    targetChar: '明',
    targetCode: 'ab',
    typed: '',
    streak: 0,
    score: 0,
    total: 0,
    solved: false,
  },
};

// ---------------------------------------------------------------------------
// Gzipped Stroke DB Loader (Native DecompressionStream)
// ---------------------------------------------------------------------------
async function fetchGzipJson(url) {
  const resp = await fetch(url);
  if (!resp.ok) throw new Error(`HTTP ${resp.status} loading ${url}`);
  if (typeof DecompressionStream !== 'undefined' && resp.body) {
    const ds = new DecompressionStream('gzip');
    const decompressed = resp.body.pipeThrough(ds);
    const text = await new Response(decompressed).text();
    return JSON.parse(text);
  }
  // Fallback if server auto-decompressed
  return await resp.json();
}

function indexDatabase(raw) {
  const charToCode = new Map();
  const codeToChars = new Map();
  for (const [code, charsStr] of Object.entries(raw.chars || {})) {
    const arr = Array.from(charsStr);
    codeToChars.set(code, arr);
    for (const ch of arr) {
      if (!charToCode.has(ch)) charToCode.set(ch, code);
    }
  }
  return {
    engine: raw.engine,
    grid: raw.grid || 24,
    charToCode,
    codeToChars,
    strokes: raw.s || {},
    asciiBmps: raw.a || {},
    charCount: charToCode.size,
    codeCount: Object.keys(raw.s || {}).length,
  };
}

async function ensureDbLoaded(engineKey) {
  if (state.dbs[engineKey]) return state.dbs[engineKey];
  const url = engineKey === 'cgb2000' ? 'data/cgb_web.json.gz' : 'data/scg_web.json.gz';
  setStatus(`正在載入 ${engineKey === 'cgb2000' ? '2000 CGB (128×128)' : '1992 SCG (24×24)'} 筆畫資料庫…`);
  const raw = await fetchGzipJson(url);
  const db = indexDatabase(raw);
  state.dbs[engineKey] = db;
  updateStatusBanner();
  return db;
}

// ---------------------------------------------------------------------------
// Core Glyph Synthesis (Unified Built-In DB + Real 16-bit x86 VM!)
// ---------------------------------------------------------------------------
function resolveQueryToCodeAndChar(queryStr, engineKey = state.engine) {
  const db = state.dbs[engineKey] || state.dbs.cgb2000 || state.dbs.scg1992;
  const q = (queryStr || '').trim();
  if (!q) return { code: '', char: '', candidates: [] };

  // Pure ASCII letters/digits -> Cangjie code lookup
  if (/^[a-zA-Z1-5]+$/.test(q)) {
    const lc = q.toLowerCase();
    const exactChars = db ? (db.codeToChars.get(lc) || []) : [];
    const candidates = exactChars.map(ch => ({ char: ch, code: lc }));
    // Also add up to 8 prefix matches if exact has few results
    if (db && candidates.length < 8) {
      for (const [code, chars] of db.codeToChars.entries()) {
        if (code !== lc && code.startsWith(lc)) {
          candidates.push({ char: chars[0], code });
          if (candidates.length >= 10) break;
        }
      }
    }
    return {
      code: lc,
      char: exactChars[0] || (candidates[0]?.char ?? ''),
      candidates,
      exactMatch: exactChars.length > 0 || !!(db && db.strokes[lc]),
    };
  }

  // Chinese character (take first codepoint)
  const ch = Array.from(q)[0];
  let code = db ? db.charToCode.get(ch) : null;
  // Cross-check other DB if missing in active DB
  if (!code) {
    const other = state.dbs[engineKey === 'cgb2000' ? 'scg1992' : 'cgb2000'];
    if (other) code = other.charToCode.get(ch);
  }
  const exactChars = (db && code) ? (db.codeToChars.get(code) || [ch]) : [ch];
  return {
    code: code || '',
    char: ch,
    candidates: code ? exactChars.map(c => ({ char: c, code })) : [],
    exactMatch: !!code,
  };
}

function synthesizeGlyph(code, engineKey = state.engine, opts = {}) {
  const vm = state.vms[engineKey];
  const db = state.dbs[engineKey];
  const t0 = performance.now();

  // 1) Real 16-bit x86 DOS CPU VM Path!
  if (vm && code) {
    if (engineKey === 'scg1992') {
      const mode = opts.scgMode ?? state.scgMode;
      const res = vm.render(code, mode, { captureSnapshots: opts.captureSnapshots ?? true });
      if (res.ok) {
        // Also get mode-3 CHANGA strokes if mode < 2 so vector styles stay full-res
        let vecRaw = res.rawStrokes;
        if (mode < 2 && vecRaw.length === 0) {
          const r3 = vm.render(code, 3, { captureSnapshots: false });
          if (r3.ok) vecRaw = r3.rawStrokes;
        }
        return {
          ok: true,
          source: 'vm',
          engine: 'scg1992',
          code,
          strokes: decodeSCGStrokes(vecRaw),
          rawStrokes: vecRaw,
          vmResult: res,
          elapsedMs: res.elapsedMs,
        };
      }
      return { ok: false, source: 'vm', error: res.error, vmResult: res };
    } else {
      const sizePx = opts.cgbSize ?? state.cgbSize;
      const styleCl = opts.cgbCl ?? state.cgbCl;
      const needBitmap = opts.needBitmap ?? (state.styleKey === 'bitmap');
      const res = vm.render(code, {
        sizePx: needBitmap ? sizePx : 120,
        styleCl: needBitmap ? styleCl : 0,
        skipRaster: !needBitmap,
        captureSnapshots: needBitmap && (opts.captureSnapshots ?? true),
      });
      if (res.ok) {
        // If we rasterized at sizePx != 120, vector coords are scaled to sizePx; normalize via 120 if needed
        let vecRaw = res.rawVecs;
        if (needBitmap && sizePx !== 120) {
          const r120 = vm.render(code, { sizePx: 120, styleCl: 0, skipRaster: true });
          if (r120.ok) vecRaw = r120.rawVecs;
        }
        return {
          ok: true,
          source: 'vm',
          engine: 'cgb2000',
          code,
          strokes: decodeCGBStrokes(vecRaw),
          rawStrokes: vecRaw,
          vmResult: res,
          elapsedMs: res.elapsedMs,
        };
      }
      return { ok: false, source: 'vm', error: res.error, vmResult: res };
    }
  }

  // 2) Built-In Stroke Database Path (Zero Setup!)
  if (db && code && db.strokes[code]) {
    const raw = db.strokes[code];
    const strokes = engineKey === 'cgb2000' ? decodeCGBStrokes(raw) : decodeSCGStrokes(raw);
    return {
      ok: true,
      source: 'db',
      engine: engineKey,
      code,
      strokes,
      rawStrokes: raw,
      vmResult: null,
      elapsedMs: performance.now() - t0,
    };
  }
  return { ok: false, source: 'db', error: '查無此字或倉頡碼', strokes: [] };
}

// ---------------------------------------------------------------------------
// UI Helpers
// ---------------------------------------------------------------------------
const $ = (id) => document.getElementById(id);

function setStatus(msg) {
  $('status-text').innerHTML = msg;
}

function updateStatusBanner() {
  const vmActive = !!state.vms[state.engine];
  const db = state.dbs[state.engine];
  const engName = state.engine === 'cgb2000' ? '2000 CGB.EXE (128×128)' : '1992 SCG.EXE (24×24)';

  $('dot-cgb').className = 'engine-dot' + (state.vms.cgb2000 ? ' vm' : '');
  $('dot-scg').className = 'engine-dot' + (state.vms.scg1992 ? ' vm' : '');

  const pill = $('mode-pill');
  if (vmActive) {
    pill.textContent = `⚡ 16-bit x86 實機執行中 (${state.engine === 'cgb2000' ? 'CGB.EXE' : 'SCG.EXE'})`;
    pill.className = 'status-pill vm';
    setStatus(`<strong>${engName}</strong> 正在瀏覽器純 JS 8086/80186 虛擬機中即時執行原版 DOS 機器碼！`);
  } else if (db) {
    pill.textContent = '內建筆畫基因庫模式';
    pill.className = 'status-pill';
    setStatus(`已載入 <strong>${engName}</strong> 筆畫庫（${db.charCount.toLocaleString()} 字・${db.codeCount.toLocaleString()} 組倉頡碼）。可隨時拖放原版 EXE 啟用實機 16-bit x86 執行！`);
  }

  const anyVm = !!(state.vms.cgb2000 || state.vms.scg1992);
  const exeBtn = $('btn-open-exe');
  exeBtn.classList.toggle('loaded', anyVm);
  if (anyVm) {
    const names = [state.vms.scg1992 ? 'SCG' : '', state.vms.cgb2000 ? 'CGB' : ''].filter(Boolean).join('+');
    exeBtn.textContent = `✓ 已載入 ${names}.EXE`;
  }

  $('stage-engine-label').textContent = state.engine === 'cgb2000'
    ? (state.vms.cgb2000 ? '⚡ 2000 CGB.EXE 實機 x86 128×128' : '2000 CGB 128×128 ALLCON')
    : (state.vms.scg1992 ? '⚡ 1992 SCG.EXE 實機 x86 24×24' : '1992 SCG 24×24 CHANGA');

  $('scg-mode-select').style.display = state.engine === 'scg1992' ? 'inline-block' : 'none';
  $('cgb-size-select').style.display = state.engine === 'cgb2000' ? 'inline-block' : 'none';
  $('cgb-cl-select').style.display = (state.engine === 'cgb2000' && state.vms.cgb2000) ? 'inline-block' : 'none';
  $('bitmap-cl-lbl').textContent = vmActive ? '原版 x86 點陣' : '像素模擬';
}

function renderCodePills(container, code) {
  container.innerHTML = '';
  for (const ch of (code || '').toLowerCase()) {
    const info = CJ_KEYS[ch] || { zh: ch.toUpperCase(), col: '#475569' };
    const span = document.createElement('span');
    span.className = 'cj-pill';
    span.style.background = info.col;
    span.innerHTML = `${info.zh}<small>${ch.toUpperCase()}</small>`;
    container.appendChild(span);
  }
}

function buildKeyboard(container, onKey, onAction) {
  container.innerHTML = '';
  KB_ROWS.forEach((row, rIdx) => {
    const rowEl = document.createElement('div');
    rowEl.className = 'kb-row';
    for (const k of row) {
      const info = CJ_KEYS[k];
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = `cj-key g-${info.g}`;
      btn.dataset.key = k;
      btn.innerHTML = `<span class="k-zh">${info.zh}</span><span class="k-en">${k.toUpperCase()}</span>`;
      btn.addEventListener('click', () => onKey(k));
      rowEl.appendChild(btn);
    }
    if (rIdx === 2) {
      const bk = document.createElement('button');
      bk.type = 'button';
      bk.className = 'cj-key g-spec wide';
      bk.textContent = '⌫ 退格';
      bk.addEventListener('click', () => onAction('backspace'));
      rowEl.appendChild(bk);

      const clr = document.createElement('button');
      clr.type = 'button';
      clr.className = 'cj-key g-spec wide';
      clr.textContent = '清除';
      clr.addEventListener('click', () => onAction('clear'));
      rowEl.appendChild(clr);
    }
    container.appendChild(rowEl);
  });
}

// ---------------------------------------------------------------------------
// Tab 1: Studio Rendering & Animation
// ---------------------------------------------------------------------------
function drawStudioCanvas() {
  const canvas = $('studio-canvas');
  const ctx = canvas.getContext('2d');
  const W = canvas.width, H = canvas.height;
  ctx.clearRect(0, 0, W, H);

  drawGuideGrid(ctx, 20, 20, W - 40);

  const isBitmap = state.styleKey === 'bitmap';
  const vmRes = state.vmResult;

  if (isBitmap && vmRes && vmRes.ok && vmRes.bitmap) {
    // Authentic 16-bit x86 DOS bitmap raster!
    const snaps = vmRes.snapshots || [];
    let bmp = vmRes.bitmap;
    let prevBmp = null;
    if (snaps.length > 0 && state.anim.visibleCount < snaps.length) {
      const idx = Math.max(0, state.anim.visibleCount - 1);
      bmp = state.anim.visibleCount === 0 ? null : snaps[idx];
      prevBmp = idx > 0 ? snaps[idx - 1] : null;
    }
    if (bmp) {
      renderBitmapToCanvas(ctx, bmp, vmRes.width, vmRes.height, vmRes.strideBytes, {
        ox: 20, oy: 20, size: W - 40,
        fgColor: '#f8fafc',
        newPixelColor: '#38bdf8',
        prevBitmap: prevBmp,
        hollow: state.hollow,
        italic: state.italic,
        showPixelGrid: vmRes.width <= 48,
      });
    }
    const totalSteps = snaps.length || state.strokes.length || 1;
    const shown = Math.min(totalSteps, state.anim.visibleCount);
    $('canvas-step-badge').textContent = `${shown} / ${totalSteps} 畫`;
    $('canvas-badge').textContent = `${vmRes.engine === 'scg1992' ? 'SCG.EXE' : 'CGB.EXE'} ${vmRes.width}×${vmRes.height}`;
    return;
  }

  // Vector 5-style or Simulated Retro Pixel Grid
  const gridRes = isBitmap ? (state.engine === 'scg1992' ? [15, 16, 24, 24][state.scgMode] : state.cgbSize) : 0;
  const styleForDraw = isBitmap ? 'ming' : state.styleKey;
  renderStrokesToCanvas(ctx, state.strokes, {
    ox: 20, oy: 20, size: W - 40,
    styleKey: styleForDraw,
    weightScale: state.weightScale,
    hollow: state.hollow,
    italic: state.italic,
    highlightIndex: state.highlightIdx,
    visibleCount: state.anim.visibleCount,
    partialT: state.anim.partialT,
    showNumbers: state.showNumbers && !isBitmap,
    gridRes,
  });

  const total = state.strokes.length;
  $('canvas-step-badge').textContent = `${Math.min(total, state.anim.visibleCount)} / ${total} 畫`;
  if (isBitmap) {
    $('canvas-badge').textContent = `像素模擬 ${gridRes}×${gridRes}`;
  } else {
    const st = STYLES[state.styleKey] || STYLES.ming;
    $('canvas-badge').textContent = `${st.nameZh} CL=${st.clHex}`;
  }
}

function stopStudioAnim() {
  state.anim.playing = false;
  if (state.anim.rafId) {
    cancelAnimationFrame(state.anim.rafId);
    state.anim.rafId = 0;
  }
  $('btn-play').textContent = '▶ 播放筆畫動畫';
}

function startStudioAnim() {
  const total = (state.styleKey === 'bitmap' && state.vmResult?.snapshots?.length)
    ? state.vmResult.snapshots.length
    : state.strokes.length;
  if (total === 0) return;

  stopStudioAnim();
  state.anim.playing = true;
  state.anim.visibleCount = 1;
  state.anim.partialT = 0.05;
  state.anim.lastTs = performance.now();
  $('btn-play').textContent = '⏸ 暫停動畫';

  const tick = (now) => {
    if (!state.anim.playing) return;
    const dt = Math.min(0.1, (now - state.anim.lastTs) / 1000);
    state.anim.lastTs = now;

    // Speed = strokes per second (base 2.4 * speed)
    state.anim.partialT += dt * 2.4 * state.anim.speed;
    if (state.anim.partialT >= 1.0) {
      if (state.anim.visibleCount >= total) {
        state.anim.visibleCount = total;
        state.anim.partialT = 1.0;
        drawStudioCanvas();
        stopStudioAnim();
        return;
      }
      state.anim.visibleCount++;
      state.anim.partialT = 0.05;
    }
    drawStudioCanvas();
    state.anim.rafId = requestAnimationFrame(tick);
  };
  state.anim.rafId = requestAnimationFrame(tick);
}

function renderStrokeInspector(synth) {
  const listEl = $('stroke-list');
  listEl.innerHTML = '';
  $('dna-count-label').textContent = `${state.strokes.length} 條筆畫向量`;

  if (synth.source === 'vm' && synth.vmResult?.telemetry) {
    const tel = synth.vmResult.telemetry;
    $('t-core').textContent = synth.engine === 'scg1992' ? '8086 SCG.EXE' : '80186 CGB.EXE';
    $('t-steps').textContent = tel.steps.toLocaleString();
    $('t-ms').textContent = `${synth.elapsedMs.toFixed(2)} ms`;
  } else {
    $('t-core').textContent = state.engine === 'scg1992' ? 'SCG 筆畫庫' : 'CGB 筆畫庫';
    $('t-steps').textContent = '原生向量直讀';
    $('t-ms').textContent = `${(synth.elapsedMs || 0).toFixed(2)} ms`;
  }

  // Show SCG NBUFDAT DNA hex if live SCG VM produced it
  const hexEl = $('dna-hex-row');
  if (synth.source === 'vm' && synth.vmResult?.dnaBytes) {
    const bytes = Array.from(synth.vmResult.dnaBytes.slice(0, 24))
      .map(b => b.toString(16).padStart(2, '0').toUpperCase())
      .join(' ');
    hexEl.style.display = 'block';
    hexEl.textContent = `NBUFDAT[0..23]: ${bytes}`;
  } else {
    hexEl.style.display = 'none';
  }

  state.strokes.forEach((s, idx) => {
    const item = document.createElement('div');
    item.className = 'stroke-item';
    const raw = s.raw || [];
    const coords = raw.length >= 5 ? `(${raw[1]},${raw[2]})→(${raw[3]},${raw[4]})` : '';
    item.innerHTML = `
      <span class="stroke-idx">#${idx + 1}</span>
      <span class="stroke-lbl">${s.label}</span>
      <span class="stroke-coords">${coords}</span>
    `;
    item.addEventListener('mouseenter', () => {
      state.highlightIdx = idx;
      item.classList.add('active');
      drawStudioCanvas();
    });
    item.addEventListener('mouseleave', () => {
      state.highlightIdx = -1;
      item.classList.remove('active');
      drawStudioCanvas();
    });
    item.addEventListener('click', () => {
      stopStudioAnim();
      state.anim.visibleCount = idx + 1;
      state.anim.partialT = 1.0;
      state.highlightIdx = idx;
      drawStudioCanvas();
    });
    listEl.appendChild(item);
  });
}

function updateStudioGlyph(queryStr, { autoAnimate = false, explicitCode = null, explicitChar = null } = {}) {
  stopStudioAnim();
  let code = explicitCode;
  let ch = explicitChar;
  let candidates = [];

  if (!code) {
    const resolved = resolveQueryToCodeAndChar(queryStr, state.engine);
    code = resolved.code;
    ch = resolved.char;
    candidates = resolved.candidates;
  } else {
    const db = state.dbs[state.engine];
    const chars = db ? (db.codeToChars.get(code) || []) : [];
    candidates = chars.map(c => ({ char: c, code }));
    if (!ch) ch = chars[0] || '';
  }

  state.currentCode = code;
  state.currentChar = ch;

  // Render candidate strip
  const candBar = $('candidate-bar');
  candBar.innerHTML = '';
  candidates.slice(0, 10).forEach(cand => {
    const btn = document.createElement('button');
    btn.className = 'cand-btn' + (cand.code === code && cand.char === ch ? ' active' : '');
    btn.innerHTML = `<span>${cand.char}</span><span class="code">${cand.code}</span>`;
    btn.addEventListener('click', () => {
      $('studio-input').value = cand.char;
      updateStudioGlyph(cand.char, { explicitCode: cand.code, explicitChar: cand.char });
    });
    candBar.appendChild(btn);
  });

  // Update glyph title & metadata
  $('glyph-char-title').textContent = ch || (code ? code.toUpperCase() : '—');
  renderCodePills($('glyph-code-pills'), code);
  const cpHex = ch ? `U+${ch.codePointAt(0).toString(16).toUpperCase().padStart(4, '0')}` : '—';
  $('glyph-subinfo').textContent = code
    ? `Unicode ${cpHex} ・ 倉頡碼 ${code.toUpperCase()}`
    : '請輸入有效漢字或倉頡碼';

  // Synthesize
  const synth = synthesizeGlyph(code, state.engine, { captureSnapshots: true });
  state.strokes = synth.strokes || [];
  state.vmResult = synth.vmResult || null;
  state.highlightIdx = -1;

  const total = (state.styleKey === 'bitmap' && state.vmResult?.snapshots?.length)
    ? state.vmResult.snapshots.length
    : state.strokes.length;
  state.anim.visibleCount = total;
  state.anim.partialT = 1.0;

  renderStrokeInspector(synth);
  if (autoAnimate && total > 0) {
    startStudioAnim();
  } else {
    drawStudioCanvas();
  }
}

// ---------------------------------------------------------------------------
// Tab 2: Passage Typesetter (Zero System Chinese Fonts!)
// ---------------------------------------------------------------------------
function renderPassage() {
  const text = $('passage-input').value || '';
  const canvas = $('passage-canvas');
  const ctx = canvas.getContext('2d');
  const size = state.passageSize;
  const padX = 28, padY = 28;
  const gapX = Math.round(size * 0.14);
  const lineH = Math.round(size * 1.38);
  const maxWidth = 760;
  const colsPerLine = Math.max(4, Math.floor((maxWidth - padX * 2 + gapX) / (size + gapX)));

  // Wrap lines
  const lines = [];
  for (const para of text.split('\n')) {
    const chars = Array.from(para);
    if (chars.length === 0) { lines.push([]); continue; }
    for (let i = 0; i < chars.length; i += colsPerLine) {
      lines.push(chars.slice(i, i + colsPerLine));
    }
  }

  const totalH = Math.max(360, padY * 2 + lines.length * lineH);
  canvas.width = maxWidth;
  canvas.height = totalH;

  // Theme colors
  const themes = {
    dark: { bg: '#050a14', fg: '#f1f5f9', punct: '#94a3b8' },
    paper: { bg: '#f6f1e3', fg: '#181410', punct: '#57534e' },
    amber: { bg: '#031208', fg: '#4ade80', punct: '#22c55e' },
  };
  const th = themes[state.passageTheme] || themes.dark;
  ctx.fillStyle = th.bg;
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  const t0 = performance.now();
  let cjkCount = 0;
  const scgDb = state.dbs.scg1992;

  lines.forEach((line, rowIdx) => {
    const y = padY + rowIdx * lineH;
    line.forEach((ch, colIdx) => {
      const x = padX + colIdx * (size + gapX);
      if (ch === ' ' || ch === '　') return;

      const cp = ch.codePointAt(0);
      // ASCII printable via SCG 24x24 bitmap if available
      if (cp >= 33 && cp <= 126) {
        if (state.vms.scg1992) {
          const r = state.vms.scg1992.render(`=${cp}`, 3, { captureSnapshots: false });
          if (r.ok && r.bitmap) {
            renderBitmapToCanvas(ctx, r.bitmap, r.width, r.height, r.strideBytes, {
              ox: x, oy: y, size, fgColor: th.fg, hollow: state.passageHollow, italic: state.passageItalic, showPixelGrid: false,
            });
            return;
          }
        } else if (scgDb && scgDb.asciiBmps[String(cp)]) {
          const bmp = hexToSCGBitmap24(scgDb.asciiBmps[String(cp)]);
          if (bmp) {
            renderBitmapToCanvas(ctx, bmp, 24, 24, 4, {
              ox: x, oy: y, size, fgColor: th.fg, hollow: state.passageHollow, italic: state.passageItalic, showPixelGrid: false,
            });
            return;
          }
        }
      }

      // Resolve CJK character to Cangjie code
      const resolved = resolveQueryToCodeAndChar(ch, state.engine);
      if (resolved.code) {
        const synth = synthesizeGlyph(resolved.code, state.engine, {
          needBitmap: state.passageStyle === 'bitmap',
          captureSnapshots: false,
          cgbSize: Math.min(120, Math.max(24, size)),
        });
        if (synth.ok) {
          cjkCount++;
          if (state.passageStyle === 'bitmap' && synth.vmResult?.bitmap) {
            renderBitmapToCanvas(ctx, synth.vmResult.bitmap, synth.vmResult.width, synth.vmResult.height, synth.vmResult.strideBytes, {
              ox: x, oy: y, size, fgColor: th.fg, hollow: state.passageHollow, italic: state.passageItalic, showPixelGrid: false,
            });
          } else {
            renderStrokesToCanvas(ctx, synth.strokes, {
              ox: x, oy: y, size,
              styleKey: state.passageStyle === 'bitmap' ? 'ming' : state.passageStyle,
              hollow: state.passageHollow,
              italic: state.passageItalic,
              fgColor: th.fg,
              gridRes: state.passageStyle === 'bitmap' ? (state.engine === 'scg1992' ? 24 : Math.min(64, size)) : 0,
            });
          }
          return;
        }
      }

      // CJK Punctuation (clean programmatic drawing — zero system Chinese font!)
      drawPunctuation(ctx, ch, x, y, size, th.punct);
    });
  });

  const ms = performance.now() - t0;
  $('passage-stats').textContent = `合成 ${cjkCount} 字 ・ ${ms.toFixed(1)} ms`;
}

function drawPunctuation(ctx, ch, x, y, size, color) {
  ctx.save();
  ctx.fillStyle = color;
  ctx.strokeStyle = color;
  ctx.lineWidth = Math.max(1.8, size * 0.06);
  const cx = x + size * 0.5, cy = y + size * 0.5;
  if (ch === '，' || ch === ',') {
    ctx.beginPath(); ctx.arc(x + size * 0.34, y + size * 0.72, size * 0.085, 0, Math.PI * 2); ctx.fill();
    ctx.beginPath(); ctx.moveTo(x + size * 0.4, y + size * 0.74); ctx.quadraticCurveTo(x + size * 0.38, y + size * 0.88, x + size * 0.22, y + size * 0.92); ctx.stroke();
  } else if (ch === '。' || ch === '.') {
    ctx.beginPath(); ctx.arc(x + size * 0.34, y + size * 0.74, size * 0.11, 0, Math.PI * 2); ctx.stroke();
  } else if (ch === '、') {
    ctx.beginPath(); ctx.moveTo(x + size * 0.25, y + size * 0.65); ctx.lineTo(x + size * 0.42, y + size * 0.82); ctx.stroke();
  } else if (ch === '：' || ch === ':') {
    ctx.beginPath(); ctx.arc(x + size * 0.34, y + size * 0.40, size * 0.075, 0, Math.PI * 2); ctx.fill();
    ctx.beginPath(); ctx.arc(x + size * 0.34, y + size * 0.72, size * 0.075, 0, Math.PI * 2); ctx.fill();
  } else if (ch === '！' || ch === '!') {
    ctx.beginPath(); ctx.moveTo(cx, y + size * 0.16); ctx.lineTo(cx, y + size * 0.62); ctx.stroke();
    ctx.beginPath(); ctx.arc(cx, y + size * 0.78, size * 0.07, 0, Math.PI * 2); ctx.fill();
  } else if (ch === '—' || ch === '-') {
    ctx.beginPath(); ctx.moveTo(x + size * 0.05, cy); ctx.lineTo(x + size * 0.95, cy); ctx.stroke();
  } else if (ch === '《') {
    ctx.beginPath(); ctx.moveTo(x + size * 0.72, y + size * 0.22); ctx.lineTo(x + size * 0.38, cy); ctx.lineTo(x + size * 0.72, y + size * 0.78); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(x + size * 0.90, y + size * 0.22); ctx.lineTo(x + size * 0.56, cy); ctx.lineTo(x + size * 0.90, y + size * 0.78); ctx.stroke();
  } else if (ch === '》') {
    ctx.beginPath(); ctx.moveTo(x + size * 0.28, y + size * 0.22); ctx.lineTo(x + size * 0.62, cy); ctx.lineTo(x + size * 0.28, y + size * 0.78); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(x + size * 0.10, y + size * 0.22); ctx.lineTo(x + size * 0.44, cy); ctx.lineTo(x + size * 0.10, y + size * 0.78); ctx.stroke();
  }
  ctx.restore();
}

// ---------------------------------------------------------------------------
// Tab 3: Cangjie Dojo Practice
// ---------------------------------------------------------------------------
function pickDojoQuestion() {
  const pool = DOJO_STAGES[state.dojo.stage] || DOJO_STAGES[0];
  const ch = pool[Math.floor(Math.random() * pool.length)];
  const resolved = resolveQueryToCodeAndChar(ch, state.engine);
  state.dojo.targetChar = ch;
  state.dojo.targetCode = resolved.code || 'a';
  state.dojo.typed = '';
  state.dojo.solved = false;

  $('dojo-target-box').classList.remove('correct');
  $('dojo-user-box').classList.remove('correct');
  $('dojo-feedback').textContent = '';
  $('dojo-feedback').className = 'dojo-feedback';
  $('dojo-prompt-label').textContent = `請用鍵盤或下方字根鍵拼出此字（共 ${state.dojo.targetCode.length} 碼）`;

  drawDojoCanvases();
}

function drawDojoCanvases() {
  // 1) Target canvas
  const tc = $('dojo-target-canvas');
  const tctx = tc.getContext('2d');
  tctx.clearRect(0, 0, tc.width, tc.height);
  drawGuideGrid(tctx, 16, 16, tc.width - 32);
  const tSynth = synthesizeGlyph(state.dojo.targetCode, state.engine, { captureSnapshots: false });
  if (tSynth.ok) {
    renderStrokesToCanvas(tctx, tSynth.strokes, {
      ox: 16, oy: 16, size: tc.width - 32, styleKey: 'kai', fgColor: '#f8fafc',
    });
  }

  // 2) User typed preview canvas
  const uc = $('dojo-user-canvas');
  const uctx = uc.getContext('2d');
  uctx.clearRect(0, 0, uc.width, uc.height);
  drawGuideGrid(uctx, 16, 16, uc.width - 32);
  renderCodePills($('dojo-typed-pills'), state.dojo.typed);

  if (state.dojo.typed) {
    const uSynth = synthesizeGlyph(state.dojo.typed, state.engine, { captureSnapshots: false });
    if (uSynth.ok) {
      renderStrokesToCanvas(uctx, uSynth.strokes, {
        ox: 16, oy: 16, size: uc.width - 32, styleKey: 'kai',
        fgColor: state.dojo.solved ? '#4ade80' : '#38bdf8',
      });
    }
  }
}

function submitDojoAnswer() {
  if (!state.dojo.typed) return;
  if (state.dojo.solved) { pickDojoQuestion(); return; }
  state.dojo.total++;
  const fb = $('dojo-feedback');
  if (state.dojo.typed === state.dojo.targetCode) {
    state.dojo.score++;
    state.dojo.streak++;
    state.dojo.solved = true;
    fb.className = 'dojo-feedback ok';
    fb.textContent = `✓ 正確！「${state.dojo.targetChar}」= ${state.dojo.targetCode.toUpperCase()}（按 Enter 或空白鍵進入下一題）`;
    $('dojo-target-box').classList.add('correct');
    $('dojo-user-box').classList.add('correct');
    drawDojoCanvases();
  } else {
    state.dojo.streak = 0;
    fb.className = 'dojo-feedback err';
    fb.textContent = `✕ 尚未符合，目前輸入為 ${state.dojo.typed.toUpperCase()}，再試試看或按提示！`;
  }
  $('dojo-streak').textContent = String(state.dojo.streak);
  $('dojo-score').textContent = String(state.dojo.score);
  $('dojo-total').textContent = String(state.dojo.total);
}

// ---------------------------------------------------------------------------
// Real 16-bit x86 EXE File Loading (Drag-and-Drop or File Input)
// ---------------------------------------------------------------------------
async function handleExeFiles(fileList) {
  const statusEl = $('exe-load-status');
  const msgs = [];
  for (const file of Array.from(fileList)) {
    try {
      const buf = await file.arrayBuffer();
      const det = detectCBFExecutable(buf);
      if (det.kind === 'scg1992') {
        state.vms.scg1992 = new SCGRunner(buf);
        msgs.push(`✓ 已載入 1992 SCG.EXE (${(det.imgLen / 1024).toFixed(1)} KB) — 8086 實機 VM 就緒！`);
        await switchEngine('scg1992');
      } else if (det.kind === 'cgb2000') {
        state.vms.cgb2000 = new CGBRunner(buf);
        msgs.push(`✓ 已載入 2000 CGB.EXE (${(det.imgLen / 1024).toFixed(1)} KB) — 80186 128×128 實機 VM 就緒！`);
        await switchEngine('cgb2000');
      } else {
        msgs.push(`⚠ ${file.name}：${det.reason}`);
      }
    } catch (err) {
      msgs.push(`✕ ${file.name} 載入失敗：${err.message}`);
    }
  }
  statusEl.innerHTML = msgs.join('<br>');
  updateStatusBanner();
  updateStudioGlyph(state.currentChar || state.currentCode, { autoAnimate: true });
  if (state.activeTab === 'passage') renderPassage();
}

async function switchEngine(eng) {
  state.engine = eng;
  document.querySelectorAll('.engine-btn').forEach(b => b.classList.toggle('active', b.dataset.engine === eng));
  await ensureDbLoaded(eng);
  updateStatusBanner();
  updateStudioGlyph(state.currentChar || state.currentCode || '明');
  if (state.activeTab === 'passage') renderPassage();
  if (state.activeTab === 'dojo') pickDojoQuestion();
}

// ---------------------------------------------------------------------------
// Event Wiring & Bootstrap
// ---------------------------------------------------------------------------
function setupEvents() {
  // Navigation tabs
  document.querySelectorAll('.nav-tab').forEach(btn => {
    btn.addEventListener('click', () => {
      state.activeTab = btn.dataset.tab;
      document.querySelectorAll('.nav-tab').forEach(b => b.classList.toggle('active', b === btn));
      document.querySelectorAll('.tab-panel').forEach(p => p.classList.toggle('active', p.id === `tab-${state.activeTab}`));
      if (state.activeTab === 'passage') renderPassage();
      if (state.activeTab === 'dojo') drawDojoCanvases();
    });
  });

  // Engine switch
  document.querySelectorAll('.engine-btn').forEach(btn => {
    btn.addEventListener('click', () => switchEngine(btn.dataset.engine));
  });

  // Presets
  const presetStrip = $('preset-strip');
  STUDIO_PRESETS.forEach(ch => {
    const b = document.createElement('button');
    b.className = 'preset-chip';
    b.textContent = ch;
    b.addEventListener('click', () => {
      $('studio-input').value = ch;
      updateStudioGlyph(ch, { autoAnimate: true });
    });
    presetStrip.appendChild(b);
  });

  // Search box
  $('btn-lookup').addEventListener('click', () => updateStudioGlyph($('studio-input').value, { autoAnimate: true }));
  $('studio-input').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') updateStudioGlyph($('studio-input').value, { autoAnimate: true });
  });
  $('studio-input').addEventListener('input', () => {
    const v = $('studio-input').value.trim();
    if (v) updateStudioGlyph(v);
  });
  $('btn-random').addEventListener('click', () => {
    const db = state.dbs[state.engine];
    if (!db) return;
    const keys = Array.from(db.charToCode.keys());
    const pick = keys[Math.floor(Math.random() * keys.length)];
    $('studio-input').value = pick;
    updateStudioGlyph(pick, { autoAnimate: true });
  });

  // Playback buttons
  $('btn-play').addEventListener('click', () => {
    if (state.anim.playing) stopStudioAnim();
    else startStudioAnim();
  });
  $('btn-step').addEventListener('click', () => {
    stopStudioAnim();
    const total = (state.styleKey === 'bitmap' && state.vmResult?.snapshots?.length)
      ? state.vmResult.snapshots.length
      : state.strokes.length;
    if (total === 0) return;
    state.anim.visibleCount = state.anim.visibleCount >= total ? 1 : state.anim.visibleCount + 1;
    state.anim.partialT = 1.0;
    drawStudioCanvas();
  });
  $('btn-reset').addEventListener('click', () => {
    stopStudioAnim();
    const total = (state.styleKey === 'bitmap' && state.vmResult?.snapshots?.length)
      ? state.vmResult.snapshots.length
      : state.strokes.length;
    state.anim.visibleCount = total;
    state.anim.partialT = 1.0;
    state.highlightIdx = -1;
    drawStudioCanvas();
  });
  $('anim-speed').addEventListener('input', (e) => {
    state.anim.speed = parseFloat(e.target.value);
    $('anim-speed-val').textContent = `${state.anim.speed.toFixed(1)}×`;
  });
  $('toggle-numbers').addEventListener('click', () => {
    state.showNumbers = !state.showNumbers;
    $('toggle-numbers').classList.toggle('active', state.showNumbers);
    drawStudioCanvas();
  });

  // Style buttons
  document.querySelectorAll('.style-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      state.styleKey = btn.dataset.style;
      document.querySelectorAll('.style-btn').forEach(b => b.classList.toggle('active', b === btn));
      const st = STYLES[state.styleKey];
      $('style-desc-label').textContent = st ? st.desc : '原版 DOS 點陣字形輸出';
      // Re-run VM if switching to bitmap on CGB so we get native raster
      if (state.styleKey === 'bitmap' && state.vms[state.engine]) {
        updateStudioGlyph(state.currentChar || state.currentCode, { explicitCode: state.currentCode, explicitChar: state.currentChar });
      } else {
        drawStudioCanvas();
      }
    });
  });

  $('toggle-hollow').addEventListener('click', () => {
    state.hollow = !state.hollow;
    $('toggle-hollow').classList.toggle('active', state.hollow);
    drawStudioCanvas();
  });
  $('toggle-italic').addEventListener('click', () => {
    state.italic = !state.italic;
    $('toggle-italic').classList.toggle('active', state.italic);
    drawStudioCanvas();
  });
  $('weight-slider').addEventListener('input', (e) => {
    state.weightScale = parseFloat(e.target.value);
    $('weight-val').textContent = `${Math.round(state.weightScale * 100)}%`;
    drawStudioCanvas();
  });

  $('scg-mode-select').addEventListener('change', (e) => {
    state.scgMode = parseInt(e.target.value, 10);
    updateStudioGlyph(state.currentChar || state.currentCode, { explicitCode: state.currentCode, explicitChar: state.currentChar });
  });
  $('cgb-size-select').addEventListener('change', (e) => {
    state.cgbSize = parseInt(e.target.value, 10);
    updateStudioGlyph(state.currentChar || state.currentCode, { explicitCode: state.currentCode, explicitChar: state.currentChar });
  });
  $('cgb-cl-select').addEventListener('change', (e) => {
    state.cgbCl = parseInt(e.target.value, 10);
    updateStudioGlyph(state.currentChar || state.currentCode, { explicitCode: state.currentCode, explicitChar: state.currentChar });
  });

  // Exports
  $('btn-export-png').addEventListener('click', () => {
    const a = document.createElement('a');
    a.download = `cbf_${state.engine}_${state.styleKey}_${state.currentCode || 'glyph'}.png`;
    a.href = $('studio-canvas').toDataURL('image/png');
    a.click();
  });
  $('btn-export-svg').addEventListener('click', () => {
    const svg = exportStrokesToSVG(state.strokes, {
      styleKey: state.styleKey === 'bitmap' ? 'ming' : state.styleKey,
      weightScale: state.weightScale,
      hollow: state.hollow,
      italic: state.italic,
      fgColor: '#0f172a',
    });
    const blob = new Blob([svg], { type: 'image/svg+xml' });
    const a = document.createElement('a');
    a.download = `cbf_${state.engine}_${state.styleKey}_${state.currentCode || 'glyph'}.svg`;
    a.href = URL.createObjectURL(blob);
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  });

  // Studio Cangjie keyboard
  buildKeyboard($('studio-keyboard'), (k) => {
    const cur = /^[a-z]+$/i.test($('studio-input').value.trim()) ? $('studio-input').value.trim().toLowerCase() : '';
    const next = (cur + k).slice(0, 5);
    $('studio-input').value = next;
    updateStudioGlyph(next);
  }, (act) => {
    const cur = /^[a-z]+$/i.test($('studio-input').value.trim()) ? $('studio-input').value.trim().toLowerCase() : '';
    const next = act === 'backspace' ? cur.slice(0, -1) : '';
    $('studio-input').value = next;
    if (next) updateStudioGlyph(next);
  });

  // Passage events
  document.querySelectorAll('[data-passage]').forEach(btn => {
    btn.addEventListener('click', () => {
      $('passage-input').value = PASSAGE_PRESETS[btn.dataset.passage] || '';
      renderPassage();
    });
  });
  $('passage-style').addEventListener('change', (e) => { state.passageStyle = e.target.value; renderPassage(); });
  $('passage-size').addEventListener('change', (e) => { state.passageSize = parseInt(e.target.value, 10); renderPassage(); });
  $('passage-theme').addEventListener('change', (e) => { state.passageTheme = e.target.value; renderPassage(); });
  $('p-toggle-hollow').addEventListener('click', () => { state.passageHollow = !state.passageHollow; $('p-toggle-hollow').classList.toggle('active', state.passageHollow); renderPassage(); });
  $('p-toggle-italic').addEventListener('click', () => { state.passageItalic = !state.passageItalic; $('p-toggle-italic').classList.toggle('active', state.passageItalic); renderPassage(); });
  $('btn-passage-render').addEventListener('click', renderPassage);
  $('passage-input').addEventListener('input', () => { clearTimeout(window._pTimer); window._pTimer = setTimeout(renderPassage, 180); });
  $('btn-passage-png').addEventListener('click', () => {
    const a = document.createElement('a');
    a.download = `cbf_passage_${state.engine}_${state.passageStyle}.png`;
    a.href = $('passage-canvas').toDataURL('image/png');
    a.click();
  });

  // Dojo events
  document.querySelectorAll('#dojo-stages button').forEach(btn => {
    btn.addEventListener('click', () => {
      state.dojo.stage = parseInt(btn.dataset.stage, 10);
      document.querySelectorAll('#dojo-stages button').forEach(b => b.classList.toggle('active', b === btn));
      pickDojoQuestion();
    });
  });
  buildKeyboard($('dojo-keyboard'), (k) => {
    if (state.dojo.solved) return;
    state.dojo.typed = (state.dojo.typed + k).slice(0, 5);
    drawDojoCanvases();
  }, (act) => {
    if (state.dojo.solved) return;
    state.dojo.typed = act === 'backspace' ? state.dojo.typed.slice(0, -1) : '';
    drawDojoCanvases();
  });
  $('dojo-submit').addEventListener('click', submitDojoAnswer);
  $('dojo-next').addEventListener('click', pickDojoQuestion);
  $('dojo-hint').addEventListener('click', () => {
    const tc = state.dojo.targetCode;
    const first = CJ_KEYS[tc[0]]?.zh || tc[0];
    const last = CJ_KEYS[tc[tc.length - 1]]?.zh || tc[tc.length - 1];
    const fb = $('dojo-feedback');
    fb.className = 'dojo-feedback hint';
    fb.textContent = tc.length === 1
      ? `💡 提示：單碼字，字根為「${first}」`
      : `💡 提示：共 ${tc.length} 碼，首碼「${first}」，尾碼「${last}」`;
  });
  $('dojo-reveal').addEventListener('click', () => {
    const tc = state.dojo.targetCode;
    const rads = Array.from(tc).map(c => `${CJ_KEYS[c]?.zh || c}(${c.toUpperCase()})`).join(' + ');
    const fb = $('dojo-feedback');
    fb.className = 'dojo-feedback hint';
    fb.textContent = `👁 正解：「${state.dojo.targetChar}」= ${rads}`;
    state.dojo.typed = tc;
    drawDojoCanvases();
  });

  // Physical keyboard support in Dojo tab
  window.addEventListener('keydown', (e) => {
    if (state.activeTab !== 'dojo') return;
    if (document.activeElement && ['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName)) return;
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    const k = e.key.toLowerCase();
    if (/^[a-z]$/.test(k) && CJ_KEYS[k]) {
      e.preventDefault();
      if (state.dojo.solved) return;
      state.dojo.typed = (state.dojo.typed + k).slice(0, 5);
      drawDojoCanvases();
    } else if (e.key === 'Backspace') {
      e.preventDefault();
      if (state.dojo.solved) return;
      state.dojo.typed = state.dojo.typed.slice(0, -1);
      drawDojoCanvases();
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      submitDojoAnswer();
    }
  });

  // EXE Modal & Global Drag-and-Drop
  const modal = $('exe-modal');
  $('btn-open-exe').addEventListener('click', () => modal.classList.add('open'));
  $('btn-close-exe').addEventListener('click', () => modal.classList.remove('open'));
  modal.addEventListener('click', (e) => { if (e.target === modal) modal.classList.remove('open'); });

  const dz = $('exe-dropzone');
  const fi = $('exe-file-input');
  dz.addEventListener('click', () => fi.click());
  fi.addEventListener('change', (e) => { if (e.target.files?.length) handleExeFiles(e.target.files); });
  dz.addEventListener('dragover', (e) => { e.preventDefault(); dz.classList.add('dragover'); });
  dz.addEventListener('dragleave', () => dz.classList.remove('dragover'));
  dz.addEventListener('drop', (e) => {
    e.preventDefault(); dz.classList.remove('dragover');
    if (e.dataTransfer?.files?.length) handleExeFiles(e.dataTransfer.files);
  });

  let dragCounter = 0;
  window.addEventListener('dragenter', (e) => {
    e.preventDefault();
    dragCounter++;
    $('global-drop').classList.add('show');
  });
  window.addEventListener('dragover', (e) => e.preventDefault());
  window.addEventListener('dragleave', () => {
    dragCounter = Math.max(0, dragCounter - 1);
    if (dragCounter === 0) $('global-drop').classList.remove('show');
  });
  window.addEventListener('drop', (e) => {
    e.preventDefault();
    dragCounter = 0;
    $('global-drop').classList.remove('show');
    if (e.dataTransfer?.files?.length) {
      modal.classList.add('open');
      handleExeFiles(e.dataTransfer.files);
    }
  });
}

async function boot() {
  setupEvents();
  try {
    await ensureDbLoaded('cgb2000');
    updateStudioGlyph('明', { autoAnimate: true });
    pickDojoQuestion();
    // Preload 1992 SCG DB quietly in background for instant switching + ASCII bitmaps
    ensureDbLoaded('scg1992').catch(() => {});
  } catch (err) {
    setStatus(`⚠ 載入筆畫庫失敗：${err.message}（若以 file:// 直接開啟，請改用本機 HTTP 伺服器或 GitHub Pages）`);
    console.error(err);
  }
}

boot();

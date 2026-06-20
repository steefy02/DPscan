// ── State ──────────────────────────────────────────────────────────────────
let sessionResults = [];
let scanning = false;
let finalAnalysing = false;

// ── Elements ───────────────────────────────────────────────────────────────
const modelSelect = document.getElementById('modelSelect');
const autoToggle = document.getElementById('autoToggle');
const scanBtn = document.getElementById('scanBtn');
const resultsEl = document.getElementById('results');
const badge = document.getElementById('badge');
const finalBtn = document.getElementById('finalBtn');

// ── Init: restore persisted settings & session ─────────────────────────────
chrome.storage.local.get(['selectedModel', 'autoScan', 'sessionResults'], (data) => {
  if (data.selectedModel) modelSelect.value = data.selectedModel;
  autoToggle.checked = !!data.autoScan;
  if (data.sessionResults?.length) {
    sessionResults = data.sessionResults;
    renderAll();
  }
});

// ── Settings persistence ───────────────────────────────────────────────────
modelSelect.addEventListener('change', () => {
  chrome.storage.local.set({ selectedModel: modelSelect.value });
});

autoToggle.addEventListener('change', () => {
  chrome.storage.local.set({ autoScan: autoToggle.checked });
});

// ── Manual scan ────────────────────────────────────────────────────────────
scanBtn.addEventListener('click', () => {
  if (scanning) return;
  chrome.runtime.sendMessage({ type: 'MANUAL_SCAN' });
});

// ── Messages from background ───────────────────────────────────────────────
chrome.runtime.onMessage.addListener((msg) => {
  if (msg.type === 'SCAN_START') {
    setScanningState(true);
    clearCurrentBadge();
  }

  if (msg.type === 'SCAN_DONE') {
    setScanningState(false);
    sessionResults = [...sessionResults, { url: msg.url, timestamp: Date.now(), ...msg.result }];
    chrome.storage.local.set({ sessionResults });
    renderAll();
    updateBadge(msg.result);
  }

  if (msg.type === 'SCAN_ERROR') {
    setScanningState(false);
    clearCurrentBadge();
    const errEl = document.createElement('div');
    errEl.style.cssText = 'font-size:11px;color:#ff4444;padding:6px 0;';
    errEl.textContent = `✗ error: ${msg.error.substring(0, 80)}`;
    resultsEl.prepend(errEl);
  }
});

// ── Render ─────────────────────────────────────────────────────────────────
function renderAll() {
  resultsEl.innerHTML = '';

  if (sessionResults.length === 0) {
    resultsEl.appendChild(makeEmptyMsg());
    return;
  }

  const reversed = [...sessionResults].reverse();

  reversed.forEach((scan, i) => {
    if (i === 1) {
      const sep = document.createElement('div');
      sep.style.cssText = 'font-size:11px;color:#aaa;letter-spacing:1px;text-transform:uppercase;padding:8px 0 4px;border-top:1px solid #333;margin-top:4px;';
      sep.textContent = 'History';
      resultsEl.appendChild(sep);
    }

    if (!scan.dark_patterns_found || !scan.detections?.length) {
      const clean = document.createElement('div');
      clean.style.cssText = 'font-size:11px;color:#00ff88;padding:6px 0;';
      clean.textContent = '✓ no dark patterns detected';
      resultsEl.appendChild(clean);
      return;
    }

    scan.detections.forEach(det => {
      resultsEl.appendChild(makeCard(det));
    });
  });
}

function makeCard(det) {
  const conf = det.confidence || 'low';
  const card = document.createElement('div');
  card.className = `detection-card ${conf}`;

  card.innerHTML = `
    <div class="dp-name">${escHtml(det.DP_name)}</div>
    <div class="dp-conf">${conf} confidence</div>
    <div class="dp-reasoning">${escHtml(det.reasoning)}</div>
  `;
  return card;
}

function makeFinalCard(det) {
  const conf = det.confidence || 'low';
  const card = document.createElement('div');
  card.className = `detection-card ${conf}`;

  card.innerHTML = `
    <div class="dp-name">${escHtml(det.DP_name)}</div>
    <div class="dp-conf">${conf} confidence · ${escHtml(det.type)} · step: ${escHtml(det.step)}</div>
    <div class="dp-reasoning">${escHtml(det.reasoning)}</div>
  `;
  return card;
}

function makeEmptyMsg() {
  const div = document.createElement('div');
  div.className = 'empty';
  div.textContent = 'no scan yet\nclick scan page to start';
  return div;
}

// ── Badge ──────────────────────────────────────────────────────────────────
function updateBadge(result) {
  const count = result.detections?.length || 0;
  if (!result.dark_patterns_found || count === 0) {
    badge.className = 'badge clean';
    badge.textContent = '✓ clean';
  } else {
    badge.className = 'badge found';
    badge.textContent = `⚠ ${count} found`;
  }
}

function clearCurrentBadge() {
  badge.className = 'badge';
  badge.textContent = '';
}

// ── Scanning state ─────────────────────────────────────────────────────────
function setScanningState(active) {
  scanning = active;
  scanBtn.disabled = active;
  scanBtn.textContent = active ? '⟳ scanning...' : '▶ SCAN PAGE';
  scanBtn.classList.toggle('scanning', active);
}

// ── Final analysis ─────────────────────────────────────────────────────────
finalBtn.addEventListener('click', async () => {
  if (finalAnalysing) return;

  finalAnalysing = true;
  finalBtn.disabled = true;
  finalBtn.textContent = '⟳ analysing...';

  try {
    const { selectedModel } = await chrome.storage.local.get('selectedModel');
    const model = selectedModel || 'claude-haiku-4-5-20251001';

    const res = await fetch('http://localhost:3000/api/final', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ model }),
    });

    const data = await res.json();
    if (data.error) throw new Error(data.error);

    renderFinalResult(data);
  } catch (err) {
    const errEl = document.createElement('div');
    errEl.style.cssText = 'font-size:11px;color:#ff4444;padding:6px 0;';
    errEl.textContent = `✗ final analysis error: ${err.message.substring(0, 80)}`;
    resultsEl.prepend(errEl);
  } finally {
    finalAnalysing = false;
    finalBtn.disabled = false;
    finalBtn.textContent = '⬡ FINAL ANALYSIS';
  }
});

function renderFinalResult(data) {
  const section = document.createElement('div');

  const header = document.createElement('div');
  header.style.cssText = 'font-size:11px;color:#aaa;letter-spacing:1px;text-transform:uppercase;padding:8px 0 4px;border-top:1px solid #333;margin-top:4px;';
  header.textContent = `Final Analysis · ${escHtml(data.platform_type || 'unknown platform')}`;
  section.appendChild(header);

  if (!data.dark_patterns?.length) {
    const clean = document.createElement('div');
    clean.style.cssText = 'font-size:11px;color:#00ff88;padding:6px 0;';
    clean.textContent = '✓ no cross-step dark patterns detected';
    section.appendChild(clean);
  } else {
    data.dark_patterns.forEach(det => {
      section.appendChild(makeFinalCard(det));
    });
  }

  resultsEl.prepend(section);
}

// ── Helpers ────────────────────────────────────────────────────────────────
function escHtml(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}
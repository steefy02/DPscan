let SYSTEM_PROMPT = null;

async function loadPrompt() {
  try {
    const resp = await fetch('./Prompts/AidUI/overfit_web_prompt.txt');
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    SYSTEM_PROMPT = await resp.text();
    const filename = resp.url.split('/').pop();
    addLog(`Prompt loaded from ${filename}.`, 'info');
  } catch (err) {
    addLog(`Failed to load default prompt: ${err.message}`, 'err');
  }
}

function onPromptUploaded(input) {
  const file = input.files[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {
    SYSTEM_PROMPT = reader.result;
    document.getElementById('promptStatus').textContent = file.name;
    document.getElementById('promptStatus').className = 'prompt-loaded';
    addLog(`Prompt loaded from ${file.name}.`, 'info');
  };
  reader.onerror = () => addLog(`Failed to read prompt file.`, 'err');
  reader.readAsText(file);
}

// ── STATE ─────────────────────────────────────────────────────────────────────
let loadedFiles = {};
let results = [];
let running = false;
let paused = false;
let startTime = null;
let doneCount = 0;
let errorCount = 0;
let queue = [];
let activeCount = 0;

// ── FILE INPUT ────────────────────────────────────────────────────────────────
const dropzone = document.getElementById('dropzone');
const fileInput = document.getElementById('fileInput');

fileInput.addEventListener('change', e => onFilesAdded(e.target.files));
dropzone.addEventListener('dragover', e => { e.preventDefault(); dropzone.classList.add('drag-over'); });
dropzone.addEventListener('dragleave', () => dropzone.classList.remove('drag-over'));
dropzone.addEventListener('drop', e => {
  e.preventDefault();
  dropzone.classList.remove('drag-over');
  onFilesAdded(e.dataTransfer.files);
});

function onFilesAdded(fileList) {
  let added = 0;
  for (const f of fileList) {
    if (f.type.startsWith('image/') || f.name.match(/\.(png|jpe?g|webp|gif)$/i)) {
      loadedFiles[f.name] = f;
      added++;
    }
  }
  const total = Object.keys(loadedFiles).length;
  document.getElementById('dzCount').textContent = total > 0 ? `${total} image${total !== 1 ? 's' : ''} loaded` : '';
  document.getElementById('runBtn').disabled = total === 0 || running;
  if (added > 0) addLog(`Added ${added} image(s). Total: ${total}.`, 'info');
}

function clearFiles() {
  if (running) return;
  loadedFiles = {};
  results = [];
  doneCount = 0;
  errorCount = 0;
  document.getElementById('dzCount').textContent = '';
  document.getElementById('runBtn').disabled = true;
  document.getElementById('runBtn').textContent = '▶ RUN';
  document.getElementById('runBtn').classList.remove('paused');
  document.getElementById('resetBtn').style.display = 'none';
  document.getElementById('exportBtn').disabled = true;
  document.getElementById('log').innerHTML = '';
  document.getElementById('progressFill').style.width = '0%';
  document.getElementById('currentImg').style.display = 'none';
  document.getElementById('imgPlaceholder').style.display = 'block';
  document.getElementById('currentName').textContent = '—';
  document.getElementById('currentDp').textContent = '—';
  document.getElementById('currentReasoning').textContent = '—';
  document.getElementById('previewArea').value = '';
  updateStats();
  addLog('Reset.', 'info');
}

// ── LOGGING ───────────────────────────────────────────────────────────────────
function addLog(msg, type = '') {
  const log = document.getElementById('log');
  const div = document.createElement('div');
  div.className = 'log-entry ' + type;
  div.textContent = new Date().toLocaleTimeString() + '  ' + msg;
  log.appendChild(div);
  log.scrollTop = log.scrollHeight;
}

function updateStats() {
  const total = results.length;
  document.getElementById('statTotal').textContent = total;
  document.getElementById('statDone').textContent = doneCount;
  document.getElementById('statErrors').textContent = errorCount;
  document.getElementById('statRemaining').textContent = Math.max(0, total - doneCount - errorCount);
  const pct = total > 0 ? ((doneCount + errorCount) / total * 100) : 0;
  document.getElementById('progressFill').style.width = pct.toFixed(1) + '%';
  if (startTime && doneCount > 0) {
    const elapsed = (Date.now() - startTime) / 1000;
    document.getElementById('statRate').textContent = (doneCount / elapsed * 60).toFixed(1) + '/min';
  }
  document.getElementById('previewArea').value =
    results.length > 0
      ? JSON.stringify(results, null, 2).substring(0, 6000) + '\n\n... (truncated — use export for full output)'
      : '';
}

// ── FILE → BASE64 ─────────────────────────────────────────────────────────────
function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const base64 = reader.result.split(',')[1];
      const bytes = atob(base64.substring(0, 16));
      let mimeType = 'image/jpeg';
      if (bytes.charCodeAt(0) === 0x89 && bytes.substring(1, 4) === 'PNG') mimeType = 'image/png';
      else if (bytes.substring(0, 3) === 'GIF') mimeType = 'image/gif';
      else if (bytes.substring(0, 4) === 'RIFF') mimeType = 'image/webp';
      resolve({ base64, mimeType });
    };
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
}

// ── API CALL ──────────────────────────────────────────────────────────────────
async function analyzeFile(file) {
  const { base64, mimeType } = await fileToBase64(file);

  document.getElementById('currentImg').src = `data:${mimeType};base64,${base64}`;
  document.getElementById('currentImg').style.display = 'block';
  document.getElementById('imgPlaceholder').style.display = 'none';
  document.getElementById('currentName').textContent = file.name;
  document.getElementById('currentDp').textContent = 'Analyzing...';
  document.getElementById('currentReasoning').textContent = '';

  const model = document.getElementById('modelSelect').value;

  const response = await fetch('/api/analyze', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      model,
      max_tokens: 4096,
      system: SYSTEM_PROMPT,
      messages: [{
        role: 'user',
        content: [
          { type: 'image', source: { type: 'base64', media_type: mimeType, data: base64 } },
          { type: 'text', text: 'Analyze this screenshot for dark patterns according to the taxonomy provided.' }
        ]
      }]
    })
  });

  if (response.status === 429) {
    const retryAfter = parseInt(response.headers.get('retry-after') || '60');
    const waitSec = Math.max(retryAfter, 15);
    addLog(`Token rate limit hit — retrying in ${waitSec}s...`, 'warn');
    await new Promise(r => setTimeout(r, waitSec * 1000));
    return analyzeFile(file);
  }

  if (!response.ok) {
    const errText = await response.text();
    if (errText.includes('Overloaded')) {
      addLog(`Overloaded — retrying in 30s...`, 'warn');
      await new Promise(r => setTimeout(r, 30000));
      return analyzeFile(file);
    }
    throw new Error(`API ${response.status}: ${errText.substring(0, 300)}`);
  }

  const parsed = await response.json();
  if (parsed.error) throw new Error(parsed.error);

  const dps = parsed.detections?.map(d => d.DP_name).join(' · ') || 'none';
  const reasoning = parsed.detections?.map(d => `${d.DP_name} (${d.confidence}): ${d.reasoning}`).join('\n\n') || '';
  document.getElementById('currentDp').textContent = parsed.dark_patterns_found ? `⚠ ${dps}` : '✓ no dark patterns';
  document.getElementById('currentReasoning').textContent = reasoning || '—';

  return parsed;
}

// ── RATE LIMITER ──────────────────────────────────────────────────────────────
const RATE_LIMIT = 49;
const RATE_WINDOW_MS = 60000;
let requestTimestamps = [];

async function waitForRateLimit() {
  const now = Date.now();
  requestTimestamps = requestTimestamps.filter(t => now - t < RATE_WINDOW_MS);
  if (requestTimestamps.length >= RATE_LIMIT) {
    const oldest = requestTimestamps[0];
    const waitMs = RATE_WINDOW_MS - (now - oldest) + 100;
    addLog(`Rate limit reached — waiting ${(waitMs / 1000).toFixed(1)}s...`, 'info');
    await new Promise(r => setTimeout(r, waitMs));
    return waitForRateLimit();
  }
  requestTimestamps.push(Date.now());
  await new Promise(r => setTimeout(r, parseInt(document.getElementById('delayInput').value) || 3000));
}

// ── QUEUE ─────────────────────────────────────────────────────────────────────
async function processEntry(entry) {
  const file = loadedFiles[entry.image_name];
  const MAX_RETRIES = 5;
  const RETRY_DELAY_MS = 20000;

  for (let attempt = 1; attempt <= MAX_RETRIES; attempt++) {
    try {
      await waitForRateLimit();
      entry.model_response = await analyzeFile(file);
      doneCount++;
      const count = entry.model_response.detections?.length || 0;
      addLog(`✓ ${entry.image_name} — found: ${entry.model_response.dark_patterns_found}, detections: ${count}`, 'ok');
      updateStats();
      return;
    } catch (err) {
      const isRetryable = !err.message.includes('401') && !err.message.includes('400');
      if (isRetryable && attempt < MAX_RETRIES) {
        addLog(`↻ ${entry.image_name} — attempt ${attempt}/${MAX_RETRIES} failed, retrying in ${RETRY_DELAY_MS / 1000}s... (${err.message.substring(0, 80)})`, 'warn');
        await new Promise(r => setTimeout(r, RETRY_DELAY_MS));
      } else {
        entry.model_response = { error: err.message };
        errorCount++;
        addLog(`✗ ${entry.image_name} — gave up after ${attempt} attempt(s): ${err.message}`, 'err');
        break;
      }
    }
  }
  updateStats();
}

async function runQueue() {
  const concurrency = Math.max(1, parseInt(document.getElementById('concInput').value) || 1);
  const inFlight = [];

  while (queue.length > 0 && running) {
    if (paused) { await new Promise(r => setTimeout(r, 300)); continue; }
    if (activeCount >= concurrency) { await new Promise(r => setTimeout(r, 100)); continue; }
    const entry = queue.shift();
    activeCount++;
    inFlight.push(processEntry(entry).finally(() => activeCount--));
  }

  await Promise.allSettled(inFlight);
  while (activeCount > 0) await new Promise(r => setTimeout(r, 200));
}

// ── CONTROLS ──────────────────────────────────────────────────────────────────
function handleRun() {
  if (!running) {
    startAnalysis();
  } else {
    togglePause();
  }
}

async function startAnalysis() {
  if (!SYSTEM_PROMPT) { alert('No prompt loaded — check the log.'); return; }
  const files = Object.values(loadedFiles);
  if (files.length === 0) { alert('Select at least one image first.'); return; }

  running = true;
  paused = false;
  startTime = Date.now();
  doneCount = 0;
  errorCount = 0;
  requestTimestamps = [];

  results = files.map(f => ({ image_name: f.name, model_response: null }));

  const btn = document.getElementById('runBtn');
  btn.textContent = '⏸ PAUSE';
  btn.classList.add('paused');
  document.getElementById('resetBtn').style.display = 'inline-block';
  document.getElementById('exportBtn').disabled = false;

  queue = [...results];
  addLog(`Starting — ${queue.length} image(s) to process.`, 'info');
  updateStats();

  await runQueue();

  running = false;
  btn.textContent = '▶ RUN';
  btn.classList.remove('paused');
  btn.disabled = false;
  addLog(`Done! ${doneCount} succeeded, ${errorCount} errors.`, 'ok');
  updateStats();
}

function togglePause() {
  paused = !paused;
  const btn = document.getElementById('runBtn');
  btn.textContent = paused ? '▶ RUN' : '⏸ PAUSE';
  btn.classList.toggle('paused', paused);
  addLog(paused ? 'Paused.' : 'Resumed.', 'info');
}

// ── EXPORT ────────────────────────────────────────────────────────────────────
function downloadResults() {
  const model = document.getElementById('modelSelect').value;
  const format = document.getElementById('formatSelect').value;

  let content, mimeType, ext;

  if (format === 'json') {
    content = JSON.stringify(results, null, 2);
    mimeType = 'application/json';
    ext = 'json';

  } else if (format === 'csv') {
    const rows = [['image_name', 'dark_patterns_found', 'dp_name', 'confidence', 'reasoning']];
    for (const r of results) {
      const resp = r.model_response;
      if (!resp || resp.error) {
        rows.push([r.image_name, 'error', '', '', resp?.error || '']);
        continue;
      }
      if (!resp.dark_patterns_found || !resp.detections?.length) {
        rows.push([r.image_name, 'false', '', '', '']);
        continue;
      }
      for (const d of resp.detections) {
        rows.push([
          r.image_name,
          'true',
          d.DP_name,
          d.confidence,
          `"${(d.reasoning || '').replace(/"/g, '""')}"`,
        ]);
      }
    }
    content = rows.map(r => r.join(',')).join('\n');
    mimeType = 'text/csv';
    ext = 'csv';

  } else {
    const lines = [];
    for (const r of results) {
      const resp = r.model_response;
      lines.push(`Image name: ${r.image_name}`);
      if (!resp || resp.error) {
        lines.push(`Error: ${resp?.error || 'unknown error'}`);
      } else if (!resp.dark_patterns_found || !resp.detections?.length) {
        lines.push(`Dark patterns found: false`);
      } else {
        lines.push(`Dark patterns found: true`);
        for (const d of resp.detections) {
          lines.push(`  DP name: ${d.DP_name}`);
          lines.push(`  Confidence: ${d.confidence}`);
          lines.push(`  Reasoning: ${d.reasoning}`);
        }
      }
      lines.push('');
    }
    content = lines.join('\n');
    mimeType = 'text/plain';
    ext = 'txt';
  }

  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `${model}_output.${ext}`;
  a.click();
  URL.revokeObjectURL(url);
}

loadPrompt().then(() => {
  addLog('Ready. Drop images or select a folder, then click RUN.', 'info');
});
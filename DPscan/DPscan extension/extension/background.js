import { SYSTEM_PROMPT } from './prompt.js';

const API_URL = 'http://localhost:3000/api/analyze';

// ── Per-tab trigger store ──────────────────────────────────────────────────
const lastTrigger = {};

// ── Open side panel when extension icon is clicked ─────────────────────────
chrome.action.onClicked.addListener((tab) => {
  chrome.sidePanel.open({ tabId: tab.id });
});

// ── Auto-scan listener: fires when a tab finishes loading ──────────────────
chrome.tabs.onUpdated.addListener(async (tabId, changeInfo, tab) => {
  if (changeInfo.status !== 'complete') return;
  if (!tab.url || tab.url.startsWith('chrome://')) return;

  const { autoScan } = await chrome.storage.local.get('autoScan');
  if (!autoScan) return;

  triggerScan(tabId, tab.url);
});

// ── Keyboard shortcut ──────────────────────────────────────────────────────
chrome.commands.onCommand.addListener((command) => {
  if (command !== 'trigger-scan') return;
  chrome.tabs.query({ active: true, currentWindow: true }, ([tab]) => {
    if (tab) triggerScan(tab.id, tab.url);
  });
});

// ── Message router ─────────────────────────────────────────────────────────
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg.type === 'MANUAL_SCAN') {
    chrome.tabs.query({ active: true, currentWindow: true }, ([tab]) => {
      if (tab) triggerScan(tab.id, tab.url);
    });
    return;
  }
  if (msg.type === 'CLICK_TRIGGER') {
    lastTrigger[sender.tab.id] = msg.trigger;
    return;
  }
});

// ── Capture screenshot and kick off analysis ───────────────────────────────
async function triggerScan(tabId, url) {
  console.log('[DPscan] triggerScan called for', url);
  chrome.runtime.sendMessage({ type: 'SCAN_START', url }).catch(() => {});

  let dataUrl;
  try {
    dataUrl = await chrome.tabs.captureVisibleTab(null, { format: 'png' });
    console.log('[DPscan] screenshot captured, length:', dataUrl.length);
  } catch (err) {
    console.error('[DPscan] screenshot failed:', err.message);
    chrome.runtime.sendMessage({ type: 'SCAN_ERROR', error: err.message }).catch(() => {});
    return;
  }

  const base64   = dataUrl.split(',')[1];
  const mimeType = 'image/png';

  const { selectedModel } = await chrome.storage.local.get('selectedModel');
  const model = selectedModel || 'gemini 2.5 flash';

  const trigger = lastTrigger[tabId] || null;
  delete lastTrigger[tabId];

  try {
    console.log('[DPscan] calling API with model:', model, '| trigger:', trigger);
    const result = await runAnalysis(base64, mimeType, url, model, trigger);
    console.log('[DPscan] API result:', JSON.stringify(result, null, 2));

    const { sessionResults = [] } = await chrome.storage.local.get('sessionResults');
    sessionResults.push({ url, timestamp: Date.now(), trigger, ...result });
    await chrome.storage.local.set({ sessionResults });

    chrome.runtime.sendMessage({ type: 'SCAN_DONE', url, result }).catch(() => {});
  } catch (err) {
    console.error('[DPscan] analysis error:', err.message);
    chrome.runtime.sendMessage({ type: 'SCAN_ERROR', error: err.message }).catch(() => {});
  }
}

// ── Call the local server ──────────────────────────────────────────────────
async function runAnalysis(base64, mimeType, url, model, trigger) {
  const userText = trigger
    ? `The user arrived at this page by clicking "${trigger.text}". Analyze this screenshot for dark patterns according to the taxonomy provided.`
    : 'Analyze this screenshot for dark patterns according to the taxonomy provided.';

  const body = {
    model,
    max_tokens: 4096,
    system: SYSTEM_PROMPT,
    save: true,
    url,
    trigger,
    messages: [{
      role: 'user',
      content: [
        { type: 'image', source: { type: 'base64', media_type: mimeType, data: base64 } },
        { type: 'text',  text: userText }
      ]
    }]
  };

  const res = await fetch(API_URL, {
    method:  'POST',
    headers: { 'Content-Type': 'application/json' },
    body:    JSON.stringify(body)
  });

  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`API ${res.status}: ${txt.substring(0, 200)}`);
  }

  const data = await res.json();
  if (data.error) throw new Error(data.error);

  return data;
}
import express from 'express';
import { config } from 'dotenv';
import { fileURLToPath } from 'url';
import { dirname, join } from 'path';
import { GoogleAuth } from 'google-auth-library';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'fs';
import { SYSTEM_PROMPT } from './prompt.js';

config();
const __dirname = dirname(fileURLToPath(import.meta.url));
const app = express();
app.use(express.json({ limit: '50mb' }));
app.use((req, res, next) => {
  res.set('Cache-Control', 'no-store');
  next();
});

app.use(express.static(__dirname));

// ── Token tracking ─────────────────────────────────────────────────────────
const tokenTotals = { input: 0, output: 0, cache_read: 0 };

function logUsage(usage) {
  tokenTotals.input      += usage.input_tokens            ?? 0;
  tokenTotals.output     += usage.output_tokens           ?? 0;
  tokenTotals.cache_read += usage.cache_read_input_tokens ?? 0;
  console.log(`Tokens — in: ${tokenTotals.input} | out: ${tokenTotals.output} | cache_read: ${tokenTotals.cache_read}`);
}

// ── Base adapter ───────────────────────────────────────────────────────────
class LLMAdapter {
  async call(req) { throw new Error('not implemented'); }
}

// ── Anthropic ──────────────────────────────────────────────────────────────
class AnthropicAdapter extends LLMAdapter {
  async call(req) {
    const apiKey = process.env.ANTHROPIC_API_KEY;
    if (!apiKey) throw new Error('ANTHROPIC_API_KEY not set');

    const body = {
      model: req.model,
      max_tokens: req.maxTokens,
      ...(req.systemPrompt ? {
        system: [
          {
            type: 'text',
            text: req.systemPrompt,
            cache_control: { type: 'ephemeral' },
          }
        ]
      } : {}),
      messages: req.messages.map(msg => ({
        role: msg.role,
        content: msg.content.map(block => {
          if (block.type === 'text')  return { type: 'text', text: block.text };
          if (block.type === 'image') return { type: 'image', source: { type: 'base64', media_type: block.image.mimeType, data: block.image.base64 } };
        }),
      })),
    };

    const res = await fetch('https://api.anthropic.com/v1/messages', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'x-api-key': apiKey,
        'anthropic-version': '2023-06-01',
        'anthropic-beta': 'prompt-caching-2024-07-31',
      },
      body: JSON.stringify(body),
    });

    const data = await res.json();
    if (!res.ok) throw new Error(data.error?.message || JSON.stringify(data));

    logUsage(data.usage);

    return { text: data.content[0].text };
  }
}

// ── Gemini ─────────────────────────────────────────────────────────────────
class GeminiAdapter extends LLMAdapter {
  async call(req) {
    const projectId = process.env.GCP_PROJECT_ID;
    const location = 'global';

    const auth = new GoogleAuth({
      scopes: ['https://www.googleapis.com/auth/cloud-platform'],
    });

    const client = await auth.getClient();
    const token = await client.getAccessToken();

    const parts = req.messages[0].content.map(block => {
      if (block.type === 'text') return { text: block.text };
      if (block.type === 'image') {
        return {
          inlineData: {
            mimeType: block.image.mimeType,
            data: block.image.base64,
          },
        };
      }
    });

    if (req.systemPrompt) {
      parts.unshift({ text: req.systemPrompt });
    }

    const host = location === 'global'
      ? 'aiplatform.googleapis.com'
      : `${location}-aiplatform.googleapis.com`;

    const url =
      `https://${host}/v1/projects/${projectId}` +
      `/locations/${location}/publishers/google/models/${req.model}:generateContent`;

    const res = await fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token.token}`,
      },
      body: JSON.stringify({
        contents: [{ role: 'user', parts }],
        generationConfig: {
          maxOutputTokens: req.maxTokens,
          responseMimeType: 'application/json',
        },
      }),
    });

    const data = await res.json();
    if (!res.ok) throw new Error(JSON.stringify(data));

    logUsage({
      input_tokens: data?.usageMetadata?.promptTokenCount ?? 0,
      output_tokens: data?.usageMetadata?.candidatesTokenCount ?? 0,
      cache_read_input_tokens: 0,
    });

    return {
      text: data?.candidates?.[0]?.content?.parts?.[0]?.text ?? '',
    };
  }
}

// ── Registry ───────────────────────────────────────────────────────────────
const ADAPTERS = {
  'claude': new AnthropicAdapter(),
  'gemini': new GeminiAdapter(),
};

function getAdapter(model) {
  const prefix = Object.keys(ADAPTERS).find(p => model.startsWith(p));
  if (!prefix) throw new Error(`No adapter registered for model: ${model}`);
  return ADAPTERS[prefix];
}

// ── Normalize incoming frontend request → internal format ──────────────────
function toInternalRequest(body) {
  return {
    model: body.model,
    systemPrompt: body.system ?? '',
    maxTokens: body.max_tokens ?? 1000,
    save: body.save ?? false,
    url: body.url ?? '',
    trigger: body.trigger ?? null,
    messages: body.messages.map(msg => ({
      role: msg.role,
      content: msg.content.map(block => {
        if (block.type === 'text')  return { type: 'text', text: block.text };
        if (block.type === 'image') return { type: 'image', image: { mimeType: block.source.media_type, base64: block.source.data } };
      }),
    })),
  };
}

// ── JSON repair ────────────────────────────────────────────────────────────
function forceValidJson(text) {
  const start = text.indexOf('{');
  const end   = text.lastIndexOf('}');
  if (start !== -1 && end !== -1) text = text.substring(start, end + 1);

  try { return JSON.parse(text); } catch {}

  const suffixes = ['"}', '"]}', '"}]}', '}}', '"]}}'];
  for (const s of suffixes) {
    try { return JSON.parse(text + s); } catch {}
  }
  for (let i = 0; i < 8; i++) {
    text += '"}]}'[i % 4];
    try { return JSON.parse(text); } catch {}
  }

  throw new Error(`Could not repair JSON: ${text.substring(0, 120)}`);
}

// ── Dataset paths ──────────────────────────────────────────────────────────
const DATASET_DIR     = join(__dirname, 'dataset');
const SCREENSHOTS_DIR = join(DATASET_DIR, 'screenshots');
const DATASET_JSON    = join(DATASET_DIR, 'dataset.json');
const FINAL_JSON      = join(DATASET_DIR, 'final_analysis.json');

function ensureDirs() {
  if (!existsSync(DATASET_DIR))     mkdirSync(DATASET_DIR,     { recursive: true });
  if (!existsSync(SCREENSHOTS_DIR)) mkdirSync(SCREENSHOTS_DIR, { recursive: true });
}

function loadDataset() {
  if (!existsSync(DATASET_JSON)) return [];
  try { return JSON.parse(readFileSync(DATASET_JSON, 'utf8')); }
  catch { return []; }
}

function nextId(dataset) {
  if (dataset.length === 0) return 1;
  return Math.max(...dataset.map(e => e.image_id)) + 1;
}

function saveToDataset(internalReq, modelResponse) {
  try {
    ensureDirs();

    const imageBlock = internalReq.messages[0].content.find(b => b.type === 'image');
    if (!imageBlock) return;

    const dataset  = loadDataset();
    const id       = nextId(dataset);
    const ext      = imageBlock.image.mimeType === 'image/png' ? 'png' : 'jpg';
    const filename = `${id}.${ext}`;

    writeFileSync(join(SCREENSHOTS_DIR, filename), Buffer.from(imageBlock.image.base64, 'base64'));

    dataset.push({
      image_name:     filename,
      image_id:       id,
      url:            internalReq.url,
      trigger:        internalReq.trigger,
      ground_truth:   [],
      model_response: modelResponse,
    });

    writeFileSync(DATASET_JSON, JSON.stringify(dataset, null, 2));
    console.log(`Saved screenshot ${filename} (id ${id})`);
  } catch (err) {
    console.error('Save error:', err.message);
  }
}

// ── /api/analyze ───────────────────────────────────────────────────────────
app.post('/api/analyze', async (req, res) => {
  try {
    const internalReq = toInternalRequest(req.body);
    const adapter = getAdapter(internalReq.model);
    const internalRes = await adapter.call(internalReq);

    let text = internalRes.text.trim()
      .replace(/^```[a-z]*\n?/i, '')
      .replace(/\n?```$/, '')
      .trim();

    const parsed = forceValidJson(text);

    if (internalReq.save) {
      saveToDataset(internalReq, parsed);
    }

    res.json(parsed);
  } catch (err) {
    const status = err.message.includes('429') ? 429 : 500;
    res.status(status).json({ error: err.message });
  }
});

// ── /api/final ─────────────────────────────────────────────────────────────
app.post('/api/final', async (req, res) => {
  try {
    const { model } = req.body;
    if (!model) throw new Error('model is required');

    const dataset = loadDataset();
    if (dataset.length === 0) throw new Error('dataset is empty');

    const stripped = dataset.map(({ image_name, image_id, url, trigger, ground_truth, model_response }) => ({
      image_name, image_id, url, trigger, ground_truth, model_response,
    }));

    const userText = `You are performing a final session-level analysis of a browsing session recorded by DPscan.

Below is the full session dataset as JSON. Each entry represents one captured state during the session, including the URL, the action that triggered the navigation (trigger), and the per-screen dark pattern detections (model_response).

Your task is to reason across the full session flow and identify dark patterns that span multiple steps or only become apparent when considering the sequence of states together. Focus especially on dynamic patterns such as drip pricing, roach motel flows, sneak into basket, labyrinthine navigation, and forced grace periods, which cannot be detected from a single screenshot alone.

Session dataset:
${JSON.stringify(stripped, null, 2)}

Respond ONLY with a valid JSON object in this exact format, with no preamble or markdown:
{
  "platform_type": "<type of platform observed across the session>",
  "dark_patterns": [
    {
      "step": "<image_name or url of the step where the pattern is observed>",
      "DP_name": "<name of the dark pattern>",
      "type": "<S | D | H>",
      "confidence": "<high | moderate | low>",
      "reasoning": "<concise description of the specific evidence across steps that indicates this pattern>"
    }
  ]
}`;

    const adapter = getAdapter(model);
    const internalRes = await adapter.call({
      model,
      systemPrompt: SYSTEM_PROMPT,
      maxTokens: 4096,
      save: false,
      url: '',
      trigger: null,
      messages: [{
        role: 'user',
        content: [{ type: 'text', text: userText }],
      }],
    });

    let text = internalRes.text.trim()
      .replace(/^```[a-z]*\n?/i, '')
      .replace(/\n?```$/, '')
      .trim();

    const parsed = forceValidJson(text);
    ensureDirs();
    writeFileSync(FINAL_JSON, JSON.stringify({ timestamp: Date.now(), ...parsed }, null, 2));
    console.log('Saved final_analysis.json');
    res.json(parsed);
  } catch (err) {
    const status = err.message.includes('429') ? 429 : 500;
    res.status(status).json({ error: err.message });
  }
});

app.listen(3000, () => console.log('  DPscan → http://localhost:3000'));
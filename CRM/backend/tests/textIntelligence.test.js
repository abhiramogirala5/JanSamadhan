'use strict';

const { test, beforeEach, afterEach } = require('node:test');
const assert = require('node:assert/strict');
const service = require('../src/services/textIntelligenceService');
const nlp = require('../src/services/nlpService');

// Keep the merged orchestrator tests independent of Supabase credentials and CLIP startup.
const clipPath = require.resolve('../src/services/clipImageService');
const dbPath = require.resolve('../src/config/supabase');
const clip = { isAvailable: false };
const supabase = {};
require.cache[clipPath] = { loaded: true, exports: clip };
require.cache[dbPath] = { loaded: true, exports: { supabase } };
const duplicates = require('../src/services/duplicateDetectionService');

const originalFetch = global.fetch;
const prediction = {
  category: 'water_supply', category_confidence: 0.94,
  priority: 'high', priority_confidence: 0.91
};

beforeEach(() => {
  process.env.TEXT_INTELLIGENCE_URL = 'http://127.0.0.1:8001';
  process.env.TEXT_SIMILARITY_THRESHOLD = '0.93';
  global.fetch = async () => Response.json(prediction);
});

afterEach(() => { global.fetch = originalFetch; });

test('uses model when rules miss a multilingual issue and updates department and SLA', async () => {
  const text = 'మా కాలనీలో తాగునీరు రావడం లేదు';
  const result = await service.classify(text);
  assert.equal(result.category, 'water_supply');
  assert.equal(result.deptCode, 'HMWSSB');
  assert.equal(result.priority, 'high');
  assert.equal(result.slaHours, nlp.calculateSLA('water_supply', 'high', text));
  assert.equal(result.confidence, 0.94);
});

test('conflicting model cannot demote a critical issue', async () => {
  const result = await service.classify('A live wire is sparking next to the transformer');
  assert.equal(result.priority, 'critical');
  assert.equal(result.requiresReview, true);
});

test('street lamp previews and filings agree with the local model', async () => {
  process.env.ENABLE_GEMINI_LAYER = 'false';
  process.env.HF_API_KEY = '';
  process.env.GEMINI_API_KEY = '';
  const enhanced = require('../src/services/enhancedClassificationOrchestrator');
  global.fetch = async () => Response.json({ ...prediction, category: 'street_lights', priority: 'medium' });
  const description = 'The street lamp is broken';
  const result = await enhanced.classifyComplaint({ title: '', description });
  assert.equal(result.final_category, 'street_lights');
  assert.equal(result.sla_hours, nlp.calculateSLA('street_lights', 'medium', description));
  assert.equal(nlp._scores('A live wire is sparking').parks, 0);
});

test('low confidence is flagged and does not replace the rule category', async () => {
  global.fetch = async () => Response.json({ ...prediction, category_confidence: 0.25 });
  const result = await service.classify('There are potholes in the road');
  assert.equal(result.category, 'roads');
  assert.equal(result.requiresReview, true);
});

test('disabled, unavailable and invalid classifier responses preserve the old result', async () => {
  const text = 'Our taps are dry';
  const rules = nlp.classify(text);
  global.fetch = async () => { throw new Error('offline'); };
  assert.deepEqual(await service.classify(text), rules);
  global.fetch = async () => Response.json({ ...prediction, category: '__proto__' });
  assert.deepEqual(await service.classify(text), rules);
  delete process.env.TEXT_INTELLIGENCE_URL;
  global.fetch = async () => Response.json(prediction);
  assert.deepEqual(await service.classify(text), rules);
});

const base = { id: 0, latitude: 17.45, longitude: 78.47, category: 'roads', description: 'Road has a pothole' };

function mockCandidates(data, error = null) {
  const query = { data, error };
  for (const method of ['select', 'eq', 'neq', 'gte', 'lte']) query[method] = () => query;
  supabase.from = () => query;
}

test('fusion uses E5 plus CLIP and GPS, including when the strongest image differs from the text match', async () => {
  const embedding = Array(512).fill(0.1);
  mockCandidates([1, 2].map(id => ({ ...base, id, clip_embedding: embedding })));
  global.fetch = async () => Response.json({ scores: [0.99, 0.95] });
  clip.batchSimilarity = async () => [{ id: 2, similarity: 0.9 }, { id: 1, similarity: 0.2 }];
  const result = await duplicates.check(base, embedding);
  assert.equal(result.parentId, 2);
  assert.deepEqual(result.breakdown, { text: 0.95, image: 0.9, location: 1 });
  assert.equal(result.combinedScore, 0.9425);
});

test('fusion distinguishes a negative E5 result from an unavailable service', async () => {
  mockCandidates([{ ...base, id: 1 }]);
  global.fetch = async () => Response.json({ scores: [0.8] });
  assert.equal((await duplicates.check(base)).isDuplicate, false);
  global.fetch = async () => Response.json({ scores: [0.95] });
  assert.equal((await duplicates.check(base)).combinedScore, 0.97);
  global.fetch = async () => { throw new Error('offline'); };
  assert.equal((await duplicates.check(base)).breakdown.text, 1);
});

test('missing CLIP columns trigger the controller fallback', async () => {
  mockCandidates(null, { code: '42703', message: 'clip_embedding missing' });
  await assert.rejects(duplicates.checkAndPersist(base), { code: '42703' });
});

test('ranks across batches and excludes distant or unrelated complaints', async () => {
  const candidates = Array.from({ length: 33 }, (_, i) => ({ ...base, id: i + 1, description: String(i) }));
  candidates.push({ ...base, id: 34, latitude: 18 }, { ...base, id: 35, category: 'health' });
  const sizes = [];
  global.fetch = async (url, opts) => {
    assert.ok(url.endsWith('/similarity'));
    const { candidates: texts } = JSON.parse(opts.body);
    sizes.push(texts.length);
    return Response.json({ scores: texts.map(t => t === '32' ? 0.99 : 0.94) });
  };
  assert.equal((await service.duplicateCandidate(base, candidates)).id, 33);
  assert.deepEqual(sizes, [32, 1]);
});

test('low cosine means no match, while an outage permits lexical fallback', async () => {
  const candidates = [{ ...base, id: 1 }];
  global.fetch = async () => Response.json({ scores: [0.85] });
  assert.equal(await service.duplicateCandidate(base, candidates), undefined);
  global.fetch = async () => new Response(null, { status: 503 });
  assert.equal((await service.duplicateCandidate(base, candidates)).id, 1);
});

test('enhanced mode passes the text prediction to the hybrid classifier once', async () => {
  process.env.ENABLE_GEMINI_LAYER = 'false';
  process.env.HF_API_KEY = '';
  process.env.GEMINI_API_KEY = '';
  const enhanced = require('../src/services/enhancedClassificationOrchestrator');
  const text = 'మా కాలనీలో తాగునీరు రావడం లేదు';
  let received;
  global.fetch = async (_, opts) => {
    received = JSON.parse(opts.body).text;
    return Response.json(prediction);
  };
  const result = await enhanced.classifyComplaint({ title: text, description: text });
  assert.equal(received, text);
  assert.equal(result.final_category, 'water_supply');
  assert.equal(result.department_code, 'HMWSSB');
  assert.equal(result.priority, 'high');
  assert.equal(result.enhancements_applied.ml, true);
  assert.equal(result.enhancements_applied.semantic, true);
});

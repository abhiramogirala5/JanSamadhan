'use strict';

const nlp = require('./nlpService');

const priorities = ['low', 'medium', 'high', 'critical'];
const validScore = score => Number.isFinite(score) && score >= 0 && score <= 1;
const enabled = () => Boolean(process.env.TEXT_INTELLIGENCE_URL);

async function post(path, body) {
  const base = process.env.TEXT_INTELLIGENCE_URL.replace(/\/+$/, '');
  const response = await fetch(base + path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(5000),
    redirect: 'error'
  });
  if (!response.ok) throw new Error('HTTP ' + response.status);
  return response.json();
}

async function predict(text) {
  if (!enabled()) return null;
  try {
    const data = await post('/classify', { text });
    if (!nlp.hasCategory(data.category) || !priorities.includes(data.priority) ||
        !validScore(data.category_confidence) || !validScore(data.priority_confidence)) {
      throw new Error('Invalid prediction');
    }
    return {
      category: data.category, labels: [data.category], confidence: data.category_confidence,
      scores: { [data.category]: data.category_confidence },
      priority: data.priority, priorityConfidence: data.priority_confidence
    };
  } catch (error) {
    console.warn('[Text Intelligence] Using existing classifier:', error.message);
    return null;
  }
}

// Weakly labelled training data should never demote a rule-detected emergency.
function choosePriority(original, model) {
  if (!model || model.priorityConfidence < 0.65) return original;
  return priorities.indexOf(model.priority) > priorities.indexOf(original) ? model.priority : original;
}

function needsReview(rules, model) {
  return !!model && (model.confidence < 0.6 || model.priorityConfidence < 0.65 ||
    (rules.category !== 'other' && rules.category !== model.category) ||
    (model.priority !== rules.priority && [rules.priority, model.priority].includes('critical')));
}

async function classify(text) {
  const rules = nlp.classify(text);
  const model = await predict(text);
  if (!model) return rules;
  const useModel = model.confidence >= 0.6 &&
    (rules.category === 'other' || model.category === rules.category || model.confidence >= rules.confidence);
  const category = useModel ? model.category : rules.category;
  const priority = choosePriority(rules.priority, model);
  return {
    ...rules, ...nlp.routing(category, priority, text),
    category, priority, confidence: useModel ? model.confidence : rules.confidence,
    requiresReview: needsReview(rules, model), model
  };
}

function complaintText(c) {
  return (c.description || c.audio_transcript || c.title || '').trim();
}

// null means the model is unavailable. An empty map means E5 found no matches.
async function semanticMatches(complaint, candidates) {
  const text = complaintText(complaint);
  if (!enabled() || !text) return null;
  const nearby = candidates.filter(c =>
    c.id !== complaint.id && c.parent_complaint_id !== complaint.id &&
    c.category === complaint.category && c.latitude && c.longitude &&
    nlp.geoDistance(+complaint.latitude, +complaint.longitude, +c.latitude, +c.longitude) <= 500 &&
    complaintText(c)
  );
  const threshold = Number(process.env.TEXT_SIMILARITY_THRESHOLD || '0.93');
  const matches = new Map();
  try {
    if (!validScore(threshold) || threshold === 0) throw new Error('Invalid threshold');
    for (let i = 0; i < nearby.length; i += 32) {
      const batch = nearby.slice(i, i + 32);
      const { scores } = await post('/similarity', { text, candidates: batch.map(complaintText) });
      if (!Array.isArray(scores) || scores.length !== batch.length ||
          scores.some(s => !Number.isFinite(s) || Math.abs(s) > 1)) {
        throw new Error('Invalid cosine scores');
      }
      scores.forEach((score, j) => {
        if (score >= threshold) matches.set(batch[j].id, score);
      });
    }
    return matches;
  } catch (error) {
    console.warn('[Text Intelligence] Using existing duplicate check:', error.message);
    return null;
  }
}

async function duplicateCandidate(complaint, candidates) {
  const matches = await semanticMatches(complaint, candidates);
  if (!matches) return candidates.find(c => nlp.isDuplicate(complaint, c, 500, 0.2));
  let best;
  for (const c of candidates) {
    if (matches.has(c.id) && (!best || matches.get(c.id) > matches.get(best.id))) best = c;
  }
  return best;
}

module.exports = { enabled, predict, classify, choosePriority, needsReview, semanticMatches, duplicateCandidate };

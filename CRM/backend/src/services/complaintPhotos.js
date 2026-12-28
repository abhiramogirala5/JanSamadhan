'use strict';
const sharp = require('sharp');
const vision = require('./geminiValidationService');
const clip = require('./clipImageService');
const { createHash } = require('node:crypto');
const NodeCache = require('node-cache');

const verdicts = new NodeCache({ stdTTL: 600, maxKeys: 500, checkperiod: 60 });
const maxBytes = 5 * 1024 * 1024;

async function decode(input, mime) {
  let buffer = input;
  if (!Buffer.isBuffer(input)) {
    const url = typeof input === 'string' ? input : input?.buffer;
    if (typeof url !== 'string' || url.length > 7 * 1024 * 1024) return null;
    const match = /^data:(image\/(?:jpeg|png|webp));base64,([a-zA-Z0-9+/]+={0,2})$/.exec(url);
    if (!match || match[2].length % 4) return null;
    mime = match[1];
    buffer = Buffer.from(match[2], 'base64');
  }
  if (!buffer.length || buffer.length > maxBytes || !['image/jpeg','image/png','image/webp'].includes(mime)) return null;
  try {
    const image = sharp(buffer, { limitInputPixels: 40000000, failOn: 'warning' });
    const meta = await image.metadata();
    if ('image/' + meta.format !== mime || meta.pages > 1) return null;
    // Fully decode before accepting. Strip metadata and bound the vision payload.
    const preview = await image.rotate().resize(1280, 1280, { fit: 'inside', withoutEnlargement: true })
      .jpeg({ quality: 85 }).toBuffer();
    return { buffer, preview, url: 'data:' + mime + ';base64,' + buffer.toString('base64') };
  } catch {
    return null;
  }
}

async function decodeAll(inputs) {
  if (!Array.isArray(inputs) || inputs.length > 5) return null;
  const photos = [];
  for (const input of inputs) {
    const photo = await decode(input);
    if (!photo) return null;
    photos.push(photo);
  }
  return photos;
}

async function analyze(photo, category, description) {
  const key = createHash('sha256').update(JSON.stringify([category, description])).update(photo.preview).digest('hex');
  const cached = verdicts.get(key);
  if (cached) return cached;
  const result = await vision.validateComplaintWithImage(description, category, photo.preview.toString('base64'));
  const verdict = result.consolidated;
  // A category-only model can flag strong contradictions, but cannot verify details.
  if (!result.gemini && process.env.ENABLE_IMAGE_LAYER !== 'false') {
    const relevance = await clip.imageTextRelevance(photo.preview);
    if (relevance) {
      result.local = { confidence: relevance.scores[category] || 0, features: [], labels: [relevance.topCategory] };
      verdict.reasoning = 'Photo requires officer review';
    }
    const contradiction = relevance?.topCategory === 'unrelated' ||
      (category !== 'other' && relevance?.topCategory !== 'other' && relevance?.topCategory !== category);
    if (contradiction && relevance?.topScore >= 0.85 && relevance.scores[category] < 0.05) {
      verdict.status = 'MISMATCH';
      verdict.textImageMatch = 'mismatch';
      verdict.reasoning = 'The photo appears to show a different type of issue.';
    }
  }
  if (['VERIFIED', 'MISMATCH'].includes(verdict.status) && verdicts.keys().length < 500) verdicts.set(key, result);
  return result;
}

module.exports = { decode, decodeAll, analyze, maxBytes,
  invalid: 'Upload up to five valid JPEG, PNG or WebP photos, each no larger than 5 MB.' };

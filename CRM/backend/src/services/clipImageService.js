'use strict';
const axios = require('axios');
const { supabase } = require('../config/supabase');

/**
 * CLIP Image Service
 * ------------------
 * Node.js wrapper around the Python CLIP microservice (clip_service.py).
 *
 * Responsibilities:
 *   1. Send image buffers to the Python service and receive 512-dim embeddings.
 *   2. Check image-text relevance (zero-shot category matching via CLIP).
 *   3. Store/retrieve CLIP embeddings in Supabase (complaints.clip_embedding column).
 *   4. Expose a cosine similarity helper used by duplicateDetectionService.
 *
 * The Python service runs on CLIP_SERVICE_URL (default: http://localhost:5001).
 * If the service is unavailable, every method degrades gracefully with a null/
 * fallback return — the complaint filing pipeline is never blocked.
 */
class CLIPImageService {
  constructor () {
    this.baseUrl = process.env.CLIP_SERVICE_URL || 'http://localhost:5001';
    this.timeout = parseInt(process.env.CLIP_SERVICE_TIMEOUT_MS || '8000', 10);
    this.isAvailable = false; // updated on first successful health check

    // Ping the Python service once at startup (non-blocking)
    this._checkHealth().catch(() => {});
  }

  // ── Health check ────────────────────────────────────────────────────────────

  async _checkHealth () {
    try {
      const res = await axios.get(`${this.baseUrl}/health`, { timeout: 5000 });
      this.isAvailable = res.data?.status === 'ok' && !!res.data.model;
      if (this.isAvailable) {
        console.log(
          `[CLIPService] ✅ Connected — model: ${res.data.model}` +
          ` | device: ${res.data.device}` +
          ` | categories pre-computed: ${res.data.categories_precomputed}`
        );
      }
    } catch {
      console.warn('[CLIPService] ⚠️  Python CLIP service unreachable — image embeddings disabled');
      this.isAvailable = false;
    }
  }

  async healthCheck () {
    await this._checkHealth();
    return {
      available: this.isAvailable,
      serviceUrl: this.baseUrl,
    };
  }

  // ── Core: generate image embedding ─────────────────────────────────────────

  /**
   * Generate a 512-dim CLIP embedding for a raw image buffer.
   *
   * @param {Buffer} imageBuffer
   * @returns {Promise<number[]|null>}  512-element float array, or null on failure
   */
  async embedImage (imageBuffer) {
    if (!imageBuffer || !Buffer.isBuffer(imageBuffer)) return null;

    try {
      const b64 = imageBuffer.toString('base64');
      const res = await axios.post(
        `${this.baseUrl}/embed`,
        { image: b64 },
        { timeout: this.timeout }
      );

      if (res.data?.embedding && Array.isArray(res.data.embedding)) {
        this.isAvailable = true;
        return res.data.embedding; // 512-dim float array
      }
      return null;
    } catch (err) {
      this.isAvailable = false;
      console.warn('[CLIPService] embedImage failed:', err.message);
      return null;
    }
  }

  // ── Core: image-text relevance (zero-shot category classification) ──────────

  /**
   * Compare an image against the 14 built-in civic complaint category prompts.
   * Returns per-category cosine similarity scores.
   *
   * @param {Buffer} imageBuffer
   * @param {string[]} [customLabels]  - override built-in category prompts
   * @returns {Promise<{
   *   scores: Record<string,number>,
   *   topCategory: string,
   *   topScore: number,
   *   imageEmbedding: number[]
   * }|null>}
   */
  async imageTextRelevance (imageBuffer, customLabels = []) {
    if (!imageBuffer || !Buffer.isBuffer(imageBuffer)) return null;

    try {
      const b64 = imageBuffer.toString('base64');
      const payload = {
        image: b64,
        use_category_prompts: customLabels.length === 0,
      };
      if (customLabels.length > 0) payload.labels = customLabels;

      const res = await axios.post(
        `${this.baseUrl}/relevance`,
        payload,
        { timeout: this.timeout }
      );

      if (res.data?.scores) {
        this.isAvailable = true;
        return {
          scores: res.data.scores,          // { roads: 0.73, water_supply: 0.21, … }
          topCategory: res.data.top_label,
          topScore: res.data.top_score,
          imageEmbedding: res.data.image_embedding, // 512-dim — reuse for storage
        };
      }
      return null;
    } catch (err) {
      this.isAvailable = false;
      console.warn('[CLIPService] imageTextRelevance failed:', err.message);
      return null;
    }
  }

  // ── Core: batch similarity ──────────────────────────────────────────────────

  /**
   * Compare one query embedding against many candidate embeddings in one call.
   * Returns sorted list of { id, similarity } pairs (highest first).
   *
   * @param {number[]} queryEmbedding
   * @param {{ id: string, embedding: number[] }[]} candidates
   * @returns {Promise<{ id: string, similarity: number }[]>}
   */
  async batchSimilarity (queryEmbedding, candidates) {
    if (!queryEmbedding || candidates.length === 0) return [];

    try {
      const res = await axios.post(
        `${this.baseUrl}/batch-similarity`,
        { query_embedding: queryEmbedding, candidates },
        { timeout: this.timeout }
      );
      return res.data?.results || [];
    } catch (err) {
      console.warn('[CLIPService] batchSimilarity failed:', err.message);
      // Fallback: compute locally using JS cosine similarity
      return candidates
        .map(c => ({
          id: c.id,
          similarity: this.cosineSimilarity(queryEmbedding, c.embedding),
        }))
        .sort((a, b) => b.similarity - a.similarity);
    }
  }

  // ── Supabase storage helpers ────────────────────────────────────────────────

  /**
   * Store the CLIP embedding for a complaint in Supabase.
   * Requires the complaints table to have a `clip_embedding` jsonb column.
   *
   * @param {string} complaintId
   * @param {number[]} embedding  512-dim float array
   */
  async storeEmbedding (complaintId, embedding) {
    if (!complaintId || !embedding) return;
    try {
      const { error } = await supabase
        .from('complaints')
        .update({ clip_embedding: embedding })
        .eq('id', complaintId);

      if (error) {
        console.warn('[CLIPService] storeEmbedding DB error:', error.message);
      }
    } catch (err) {
      console.warn('[CLIPService] storeEmbedding failed:', err.message);
    }
  }

  /**
   * Fetch CLIP embeddings for a list of complaint IDs from Supabase.
   * Returns only rows that have a non-null embedding.
   *
   * @param {string[]} complaintIds
   * @returns {Promise<{ id: string, embedding: number[] }[]>}
   */
  async fetchEmbeddings (complaintIds) {
    if (!complaintIds || complaintIds.length === 0) return [];
    try {
      const { data, error } = await supabase
        .from('complaints')
        .select('id, clip_embedding')
        .in('id', complaintIds)
        .not('clip_embedding', 'is', null);

      if (error) {
        console.warn('[CLIPService] fetchEmbeddings DB error:', error.message);
        return [];
      }

      return (data || []).map(row => ({
        id: row.id,
        embedding: row.clip_embedding,
      }));
    } catch (err) {
      console.warn('[CLIPService] fetchEmbeddings failed:', err.message);
      return [];
    }
  }

  // ── Pure math helpers ───────────────────────────────────────────────────────

  /**
   * Cosine similarity between two equal-length float arrays.
   * Used as a JS fallback when the Python service is down.
   *
   * @param {number[]} a
   * @param {number[]} b
   * @returns {number}  0.0 – 1.0
   */
  cosineSimilarity (a, b) {
    if (!a || !b || a.length !== b.length) return 0;
    let dot = 0, normA = 0, normB = 0;
    for (let i = 0; i < a.length; i++) {
      dot   += a[i] * b[i];
      normA += a[i] * a[i];
      normB += b[i] * b[i];
    }
    normA = Math.sqrt(normA);
    normB = Math.sqrt(normB);
    return normA === 0 || normB === 0 ? 0 : dot / (normA * normB);
  }

  /**
   * Convenience: embed an image AND store the embedding in Supabase, returning
   * the embedding for immediate use in duplicate detection.
   *
   * @param {Buffer} imageBuffer
   * @param {string} complaintId
   * @returns {Promise<number[]|null>}
   */
  async embedAndStore (imageBuffer, complaintId) {
    const embedding = await this.embedImage(imageBuffer);
    if (embedding && complaintId) {
      // Store asynchronously — do not await to avoid blocking the response
      this.storeEmbedding(complaintId, embedding).catch(console.error);
    }
    return embedding;
  }
}

module.exports = new CLIPImageService();

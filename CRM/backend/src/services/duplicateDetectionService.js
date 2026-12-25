'use strict';
const { supabase } = require('../config/supabase');
const nlp = require('./nlpService');
const textIntelligence = require('./textIntelligenceService');
const clipImageService = require('./clipImageService');

/**
 * Duplicate Detection Service
 * ----------------------------
 * Combines three independent evidence sources to identify probable duplicate
 * complaints using weighted feature fusion:
 *
 *   combined_score = 0.35 × text_similarity
 *                  + 0.40 × image_similarity   (CLIP cosine)
 *                  + 0.25 × location_similarity (Haversine-based)
 *
 * When no image is available the weights are renormalised to:
 *   combined_score = 0.60 × text_similarity + 0.40 × location_similarity
 *
 * Thresholds
 * ----------
 *   combined_score ≥ 0.70  → HIGH confidence duplicate
 *   combined_score ≥ 0.55  → PROBABLE duplicate
 *   combined_score ≥ 0.40  → POSSIBLE duplicate (flag for review)
 *   combined_score <  0.40  → NOT a duplicate
 */

// ── Constants ─────────────────────────────────────────────────────────────────
const WEIGHTS = {
  WITH_IMAGE:    { text: 0.35, image: 0.40, location: 0.25 },
  WITHOUT_IMAGE: { text: 0.60, image: 0.00, location: 0.40 },
};

const THRESHOLDS = {
  HIGH:     0.70,
  PROBABLE: 0.55,
  POSSIBLE: 0.40,
};

// Search window: same category, within last 30 days, within 500m
const SEARCH_DAYS    = 30;
const SEARCH_RADIUS_M = 500;

// ── Helpers ───────────────────────────────────────────────────────────────────

/**
 * Convert a metre radius into approximate degree deltas for a cheap
 * bounding-box pre-filter before the precise Haversine check.
 */
function _metresToDegrees (metres) {
  return metres / 111_000; // ~1 degree ≈ 111 km
}

/**
 * Normalised location similarity score (0–1) based on Haversine distance.
 * Returns 1.0 at 0 m, 0.0 at ≥ SEARCH_RADIUS_M.
 */
function _locationSimilarity (lat1, lon1, lat2, lon2) {
  const dist = nlp.geoDistance(lat1, lon1, lat2, lon2);
  if (dist >= SEARCH_RADIUS_M) return 0;
  return 1 - dist / SEARCH_RADIUS_M;
}

/**
 * Plain Jaccard text similarity reused from nlpService.
 */
function _textSimilarity (c1, c2) {
  return nlp.textSim(
    `${c1.title || ''} ${c1.description || ''}`,
    `${c2.title || ''} ${c2.description || ''}`
  );
}

/**
 * Determine the duplicate tier from a combined score.
 */
function _tier (score) {
  if (score >= THRESHOLDS.HIGH)     return 'HIGH';
  if (score >= THRESHOLDS.PROBABLE) return 'PROBABLE';
  if (score >= THRESHOLDS.POSSIBLE) return 'POSSIBLE';
  return 'NONE';
}

// ── Main service class ────────────────────────────────────────────────────────

class DuplicateDetectionService {
  constructor () {
    this.stats = { checked: 0, duplicatesFound: 0, clipUsed: 0 };
  }

  /**
   * Check whether `newComplaint` is a duplicate of any recent complaint
   * in the same category and geographic area.
   *
   * @param {object} newComplaint  - The just-filed complaint row from Supabase
   * @param {number[]|null} newEmbedding - CLIP embedding for the primary image, or null
   * @returns {Promise<{
   *   isDuplicate: boolean,
   *   tier: 'HIGH'|'PROBABLE'|'POSSIBLE'|'NONE',
   *   parentId: string|null,
   *   combinedScore: number,
   *   breakdown: { text: number, image: number, location: number },
   *   candidates: object[]
   * }>}
   */
  async check (newComplaint, newEmbedding = null) {
    this.stats.checked++;

    // Cannot do geographic dedup without coordinates
    if (!newComplaint.latitude || !newComplaint.longitude) {
      return this._noResult('No GPS coordinates on new complaint');
    }

    // ── 1. Fetch candidate complaints from Supabase ─────────────────────────
    const since = new Date(Date.now() - SEARCH_DAYS * 86_400_000).toISOString();
    const delta = _metresToDegrees(SEARCH_RADIUS_M);
    const lat   = parseFloat(newComplaint.latitude);
    const lon   = parseFloat(newComplaint.longitude);

    const { data: candidates, error } = await supabase
      .from('complaints')
      .select('id, title, description, latitude, longitude, category, parent_complaint_id, duplicate_count, priority, clip_embedding')
      .eq('category', newComplaint.category)
      .neq('id', newComplaint.id)
      .neq('status', 'rejected')
      .gte('created_at', since)
      // Rough bounding-box pre-filter (uses DB index)
      .gte('latitude',  lat - delta)
      .lte('latitude',  lat + delta)
      .gte('longitude', lon - delta)
      .lte('longitude', lon + delta);

    if (error) {
      // Before the CLIP migration the controller can still run text + GPS matching.
      if (error.code === '42703' || error.code === 'PGRST204') throw error;
      console.warn('[DuplicateDetection] Supabase query failed:', error.message);
      return this._noResult('DB query error');
    }

    if (!candidates || candidates.length === 0) {
      return this._noResult('No nearby candidates found');
    }

    console.log(`[DuplicateDetection] Checking ${candidates.length} candidate(s) for complaint ${newComplaint.id}`);

    // ── 2. Determine which weight scheme to use ─────────────────────────────
    const hasImage  = !!newEmbedding;
    const weights   = hasImage ? WEIGHTS.WITH_IMAGE : WEIGHTS.WITHOUT_IMAGE;

    // ── 3. CLIP batch similarity (if image embedding available) ─────────────
    let imageSimilarities = {}; // { candidateId → similarity }

    if (hasImage) {
      // Filter to candidates that also have stored CLIP embeddings
      const candidatesWithEmb = candidates
        .filter(c => Array.isArray(c.clip_embedding) && c.clip_embedding.length === 512)
        .map(c => ({ id: c.id, embedding: c.clip_embedding }));

      if (candidatesWithEmb.length > 0) {
        const results = await clipImageService.batchSimilarity(newEmbedding, candidatesWithEmb);
        for (const r of results) {
          imageSimilarities[r.id] = r.similarity;
        }
        this.stats.clipUsed++;
        console.log(`[DuplicateDetection] CLIP similarity computed for ${candidatesWithEmb.length} candidate(s)`);
      }
    }

    // ── 4. Score every candidate ────────────────────────────────────────────
    const matches = await textIntelligence.semanticMatches(newComplaint, candidates);
    let bestScore  = 0;
    let bestParent = null;
    const scoredCandidates = [];

    for (const c of candidates) {
      const cLat = parseFloat(c.latitude);
      const cLon = parseFloat(c.longitude);

      // Skip if Haversine distance > SEARCH_RADIUS_M (precise check)
      const dist = nlp.geoDistance(lat, lon, cLat, cLon);
      if (dist > SEARCH_RADIUS_M || c.parent_complaint_id === newComplaint.id) continue;

      const textScore = matches === null ? _textSimilarity(newComplaint, c) : (matches.get(c.id) ?? 0);
      const locationScore = _locationSimilarity(lat, lon, cLat, cLon);
      const imageScore    = imageSimilarities[c.id] ?? 0;
      // Location alone reaches POSSIBLE at zero metres. Respect a negative E5 result.
      if (matches !== null && !textScore && !imageScore) continue;

      const combined =
        weights.text     * textScore +
        weights.image    * imageScore +
        weights.location * locationScore;

      scoredCandidates.push({
        id:            c.id,
        combinedScore: parseFloat(combined.toFixed(4)),
        breakdown: {
          text:     parseFloat(textScore.toFixed(4)),
          image:    parseFloat(imageScore.toFixed(4)),
          location: parseFloat(locationScore.toFixed(4)),
        },
        distanceMetres: Math.round(dist),
        tier: _tier(combined),
      });

      if (combined > bestScore) {
        bestScore  = combined;
        bestParent = c.parent_complaint_id || c.id;
      }
    }

    // Sort candidates by score descending for the response
    scoredCandidates.sort((a, b) => b.combinedScore - a.combinedScore);

    const tier        = _tier(bestScore);
    const isDuplicate = tier !== 'NONE';

    if (isDuplicate) {
      this.stats.duplicatesFound++;
      console.log(
        `[DuplicateDetection] ⚠️  ${tier} duplicate found — ` +
        `parent: ${bestParent} | score: ${bestScore.toFixed(3)} | ` +
        `hasImage: ${hasImage}`
      );
    }

    return {
      isDuplicate,
      tier,
      parentId:      isDuplicate ? bestParent : null,
      combinedScore: parseFloat(bestScore.toFixed(4)),
      breakdown:     scoredCandidates[0]?.breakdown || { text: 0, image: 0, location: 0 },
      candidates:    scoredCandidates,
      weightsUsed:   weights,
      hasImageSignal: hasImage,
    };
  }

  /**
   * After a duplicate is confirmed, persist the relationship and
   * escalate the parent's priority if enough duplicates have accumulated.
   *
   * @param {string} newComplaintId
   * @param {string} parentId
   * @param {number} combinedScore
   */
  async persistDuplicate (newComplaintId, parentId, combinedScore) {
    try {
      // Mark the new complaint as a duplicate
      await supabase
        .from('complaints')
        .update({
          is_duplicate: true,
          parent_complaint_id: parentId,
          duplicate_score: parseFloat(combinedScore.toFixed(4)),
        })
        .eq('id', newComplaintId);

      // Increment duplicate counter on the parent
      const { data: parent } = await supabase
        .from('complaints')
        .select('duplicate_count, priority, citizen_id, title')
        .eq('id', parentId)
        .single();

      if (!parent) return;

      const newCount = (parent.duplicate_count || 0) + 1;
      let newPriority = parent.priority;

      // Escalate priority based on duplicate accumulation
      if (newCount >= 10 && parent.priority !== 'critical') {
        newPriority = 'critical';
      } else if (newCount >= 5 && ['low', 'medium'].includes(parent.priority)) {
        newPriority = 'high';
      } else if (newCount >= 3 && parent.priority === 'low') {
        newPriority = 'medium';
      }

      await supabase
        .from('complaints')
        .update({ duplicate_count: newCount, priority: newPriority })
        .eq('id', parentId);

      if (newPriority !== parent.priority) {
        console.log(
          `[DuplicateDetection] 📈 Parent ${parentId} priority escalated ` +
          `${parent.priority} → ${newPriority} (${newCount} duplicates)`
        );
        // Log to timeline
        await supabase.from('complaint_timeline').insert({
          complaint_id: parentId,
          actor_role: 'system',
          action: 'priority_escalated',
          old_value: parent.priority,
          new_value: newPriority,
          notes: `Priority auto-escalated: ${newCount} duplicate reports detected (CLIP+NLP+GPS fusion score: ${combinedScore.toFixed(3)})`,
        });
      }

      console.log(
        `[DuplicateDetection] Duplicate persisted — ` +
        `new: ${newComplaintId} → parent: ${parentId} | count: ${newCount}`
      );
    } catch (err) {
      console.warn('[DuplicateDetection] persistDuplicate failed:', err.message);
    }
  }

  /**
   * Full pipeline convenience method: check + persist if duplicate found.
   *
   * @param {object} newComplaint  - Supabase row
   * @param {number[]|null} newEmbedding - CLIP embedding or null
   * @returns {Promise<object>}  result from check()
   */
  async checkAndPersist (newComplaint, newEmbedding = null) {
    const result = await this.check(newComplaint, newEmbedding);

    if (result.isDuplicate && result.parentId) {
      await this.persistDuplicate(
        newComplaint.id,
        result.parentId,
        result.combinedScore
      );
    }

    return result;
  }

  // ── Internal ────────────────────────────────────────────────────────────────

  _noResult (reason) {
    return {
      isDuplicate:    false,
      tier:           'NONE',
      parentId:       null,
      combinedScore:  0,
      breakdown:      { text: 0, image: 0, location: 0 },
      candidates:     [],
      hasImageSignal: false,
      skipped:        true,
      reason,
    };
  }

  getStats () {
    return { ...this.stats };
  }
}

module.exports = new DuplicateDetectionService();

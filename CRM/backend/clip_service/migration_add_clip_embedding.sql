-- ============================================================
-- Migration: Add CLIP embedding column to complaints table
-- Branch: ashraya
-- Run this once in the Supabase SQL Editor
-- ============================================================

-- 1. Add the clip_embedding column (jsonb stores the 512-dim float array)
ALTER TABLE complaints
  ADD COLUMN IF NOT EXISTS clip_embedding jsonb DEFAULT NULL;

-- 2. Add duplicate_score column (combined feature-fusion score 0–1)
ALTER TABLE complaints
  ADD COLUMN IF NOT EXISTS duplicate_score numeric(6,4) DEFAULT NULL;

-- 3. Index for fast lookup of complaints that have an embedding
--    (used when fetching candidates for similarity comparison)
CREATE INDEX IF NOT EXISTS idx_complaints_has_clip_embedding
  ON complaints ((clip_embedding IS NOT NULL));

-- 4. Composite index for the duplicate-detection candidate query:
--    same category, recent, not rejected, with GPS
CREATE INDEX IF NOT EXISTS idx_complaints_dedup_candidates
  ON complaints (category, created_at, status, latitude, longitude)
  WHERE latitude IS NOT NULL AND longitude IS NOT NULL;

-- ============================================================
-- Verification query — run after migration to confirm columns exist
-- ============================================================
-- SELECT column_name, data_type
-- FROM information_schema.columns
-- WHERE table_name = 'complaints'
--   AND column_name IN ('clip_embedding', 'duplicate_score');

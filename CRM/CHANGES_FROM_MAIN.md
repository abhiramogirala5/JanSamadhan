# Changes From `main` — Quick Team Summary

> Short, plain-English guide to what changed on branch `spoorthy` vs. `main` (and why).
> **Good news:** `main` is untouched as our backup, and **no existing Supabase data was deleted**.

---

## 1. Why Did We Move From Express (Node.js) to FastAPI (Python)?
- Our whole ML team (text + image models) already writes **Python**.
- Having Node.js for the backend + Python for ML meant running two different worlds.
- Moving to **FastAPI** puts everything in **one language**, gives us automatic API docs (`/docs`), cleaner data checks, and connects directly to Supabase Postgres.

---

## 2. The LLM vs. No-LLM Story (Read This!)
- **What happened:** In our earlier review, faculty flagged using **Gemini (an LLM API)** because it makes an AIML project look like a basic API wrapper / web-dev project.
- **What we did:** We removed all required LLM calls and built a **100% no-LLM pipeline** using real AIML:
  - Rules + keyword safety checks (so urgent hazards are never missed)
  - Our own local text model (`text_intelligence/` — IndicBERT + E5 + XGBoost)
  - Our own image checker (`clip_service/` — CLIP)
  - Location + text + image scoring to catch duplicate complaints
- **Why is there an optional Gemini switch now?** We kept **no-LLM as the default** (`ENABLE_GEMINI_FALLBACK=false`), but added a **single off-by-default toggle** for Gemini (`gemini-3.5-flash-lite`) purely as a demo/testing helper if we want to compare results or need a backup when local models are offline. Flipping it off returns us to 100% zero-LLM instantly. *(The original Express + Gemini code is also safely preserved on `main`.)*

---

## 3. Supabase Database — What Changed (Zero Data Lost)
We matched our new backend to all **16 existing Supabase tables** (keeping all existing rows, including users, complaints, timeline, departments, and location data).

We **only added** what the new system needed (21 tables total now):

### 5 New Tables Added
| Table | Why We Added It (Plain English) |
| :--- | :--- |
| `enrichment_jobs` | Background "to-do list" so submitting a complaint stays fast while ML runs separately |
| `complaint_analysis` | Saves each ML model's guess, confidence, and speed so we can evaluate accuracy for our AIML report |
| `duplicate_relationships` | Records which complaints look like duplicates and their similarity scores (text + image + distance) |
| `attachments` | Tracks uploaded complaint photos cleanly |
| `dept_performance` | Stores monthly department resolution counts & points for leaderboards |

### Small Additions to Existing Tables
- **`complaints`:** added columns for background triage status (`triage_status`), duplicate-submit protection (`idempotency_key`), protecting admin edits from being overwritten by ML (`manual_override`), review flagging (`requires_manual_review`), and escalation time (`escalated_at`). Widened status check so both old (`pending`) and new workflow statuses work.
- **`departments`:** added `jurisdiction`, `contact_email`, `is_active`.
- **Safe type fixes (no data lost):** widened short `50`-char limits on `title`/`address`, changed `users.govt_badge` from true/false to badge text, and allowed `complaints.escalated_to` to store role names like `"Department Head"`.

---

## 4. What Else Changed (TL;DR)
- **WhatsApp bot** rebuilt in Python (no LLM, works without Twilio keys in dev).
- **Security tightened:** proper login/role checks (citizens can't fake officer status updates; officers only touch their own department), safer password/token checks, stricter CORS.
- **Folder cleanup:** moved `text_intelligence/` inside `CRM/backend/` next to `clip_service/`; removed old Express code and 14 outdated `.md` files.
- **Untouched:** `CRM/frontend/` (frozen React app) and `main` branch.

---

## 5. Verified Working
- **43/43 automated tests pass** (`.\.venv\Scripts\python.exe -m pytest tests -v` inside `CRM/backend`).
- **End-to-end tested on live Supabase:** health, departments, locations, register/login, complaint submit (with duplicate-retry protection), background ML worker, upvote, comment, and cleanup back to exact original row counts.
- **Live optional Gemini check:** works with `gemini-3.5-flash-lite` when enabled; completely disabled by default.

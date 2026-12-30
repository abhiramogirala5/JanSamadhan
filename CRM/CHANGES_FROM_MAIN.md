# Changes From `main` — Review Summary

> Concise overview of what changed on branch `spoorthy` vs. `main`, **why**, **how it helps**, and **potential trade-offs**.

## Why Are We Doing This?
1. **AIML project requirement:** The old backend relied on **Gemini LLM APIs**. Faculty flagged that as a web-dev project. We removed all LLMs and moved to **conventional NLP/ML/CV/geospatial**.
2. **One stack with the ML team:** P2/P3/P4 all use Python. Replacing Node/Express with **FastAPI** removes the split stack and gives us clean Pydantic contracts, SQLAlchemy ORM, Alembic migrations, and PostGIS.
3. **Direct Postgres (`DATABASE_URL` + PostGIS):** Needed so FastAPI can connect directly to Supabase PostgreSQL for Alembic migrations, PostGIS distance queries, transactions, and the async outbox worker (without it, DB routes return `503`).

---

## Summary of Changes vs. `main`

| Area | What Changed | Why | How It Helps | Potential Downside |
| :--- | :--- | :--- | :--- | :--- |
| **Backend runtime** | Replaced Node.js/Express with **FastAPI + SQLAlchemy 2.x + Alembic** (98 OpenAPI paths under `/api` & `/api/v1`) | Align with Python ML stack & P1 architecture | Single language, auto Swagger `/docs`, strict request validation | Teammates used to Node/JS need Python `.venv` to run backend |
| **Zero-LLM AI policy** | Removed `geminiValidationService.js`, hosted Hugging Face calls, and legacy ML wrappers | Faculty AIML constraint | Real AIML engineering; zero paid API bills; works offline | Less flexible than an LLM on unusual/ambiguous free-text complaints |
| **ML services layout** | Moved `CRM/text_intelligence/` → `CRM/backend/text_intelligence/` (next to `clip_service/`) | Both are backend Python ML microservices | Cleaner repo root; all backend services live together | Run `pytest tests` inside `CRM/backend/` (not `pytest CRM/backend`) so it doesn't pick up `text_intelligence/test_pipeline.py` |
| **WhatsApp bot** | Ported `whatsappService.js` + `whatsappWebhook.js` → `app/services/whatsapp.py` + `app/api/routes/whatsapp.py` | Demo scope | Uses Twilio REST via `httpx` (no extra SDK); non-LLM classification + auto-assign | In-memory 15-min session store resets on server restart (fine for single-worker demo) |
| **Async outbox worker** | Added `enrichment_jobs` table + `app/workers/enrichment_worker.py` (rules + P3 + P4 CLIP + dedup + retries) | Prevent slow/failing ML from blocking `POST /complaints` | Fast API responses, safe on Supabase Free Tier, respects `manual_override`, logs runs for evaluation | Requires a second process (`python -m app.workers.enrichment_worker`) for async jobs to finish |
| **Schema hardening** | Added `idempotency_key`, `triage_status`, `manual_override`, `changed_by_user_id`, `latency_ms`, and `duplicate_relationships` table | Auditability, safe retries, AIML evaluation | Prevents duplicate submits on retry; stops ML from overwriting officer edits; stores dedup scores | Adds columns/tables that must be reconciled carefully against the existing 16 Supabase tables |
| **Security & RBAC** | Tightened CORS, added security headers, hardened HS256 JWT (`alg: none` check), locked down `PATCH`, `status`, `attachments`, and `analysis` routes, enforced 9-status state machine (`409` on invalid jumps) | Close unauthenticated / cross-department loopholes | Citizens can't spoof statuses; officers can only edit their own dept; invalid status jumps blocked | Clients must send a valid `Bearer` JWT for mutations and follow valid status transitions |
| **Notification store** | Replaced local SQLite `notificationStore.js` with Postgres `notifications` table + SSE | Avoid split DB state | One source of truth alongside complaints/users | Requires Postgres (`DATABASE_URL`) running for notifications |
| **Repo & docs cleanup** | Deleted 14 obsolete `.md` files + legacy Express JS; converted `update_translations.js` → `backend/scripts/update_translations.py`; updated `CRM/README.md` & `CRM/backend/README.md`; tightened `CRM/backend/.gitignore` | Too many stale/contradictory docs | Easier to navigate and maintain; `.env` and local notes stay ignored | Old notes (`INTERVIEW_PREP.md`, etc.) removed from current tree (still in git history on `main`) |
| **Tests** | Added 38 pytest tests (`CRM/backend/tests/`) covering lifecycle, auth, RBAC, CORS, JWT, WhatsApp, outbox, fusion, and attachments | Verify parity safely without touching live DB | `38 passed` on isolated SQLite; caught 3 real bugs early | Doesn't yet test live Postgres/PostGIS dialect or live GPU models |

---

## What Did NOT Change
- **`CRM/frontend/`** — completely untouched (frozen).
- **`CRM/backend/clip_service/`** — preserved in place.
- **Live Supabase data / tables** — **zero writes, alters, or deletes** have been run yet.

## Main Risk to Review Together
- **Schema mismatch with the existing 16 Supabase tables:** Our SQLAlchemy models may differ in table/column names from the current Supabase schema (e.g. `complaint_status_history` vs. `complaint_timeline`, or `public_id` vs. `ticket_number`). We should run a **read-only schema diff** first before generating or applying any Alembic migration.

# Jansamadhan Backend

Civic complaint management REST API built with **FastAPI**, **SQLAlchemy 2.x**, **Alembic**, and **PostgreSQL + PostGIS** (zero LLM / generative AI API dependencies).

## Quick Setup (Windows PowerShell)

```powershell
cd CRM\backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Set DATABASE_URL=postgresql+psycopg://... in .env (plus optional Twilio keys)
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe seed_departments.py
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 5000 --reload
```

Interactive API docs: `http://127.0.0.1:5000/docs`

## Async Enrichment Worker (Decision 4 Outbox)

Complaints enqueue a job in `enrichment_jobs` on creation (`triage_status="pending"`). Run the lightweight worker to enrich complaints via rules + P3 (`:8001`), route departments, log runs to `complaint_analysis`, and record duplicate links in `duplicate_relationships` — never overwriting `manual_override=True`:

```powershell
.\.venv\Scripts\python.exe -m app.workers.enrichment_worker --once
# Or poll continuously (safe on Supabase Free Tier):
.\.venv\Scripts\python.exe -m app.workers.enrichment_worker --interval 5
```

## Optional ML Microservices

- **P3 Text Intelligence (`:8001`):** `text_intelligence/` (IndicBERTv2 + multilingual-E5 + XGBoost) — see [text_intelligence/README.md](text_intelligence/README.md).
- **P4 CLIP Vision Service (`:5001`):** `clip_service/start_clip_service.bat`.

When either service is offline, the backend degrades gracefully to rule-based classification and local image magic-byte checks.

## API Groups

All routes are mounted under both `/api` (frontend parity) and `/api/v1` (versioned contract):
- **Health:** `GET /`, `GET /health`
- **Auth:** `/auth/{register,login,profile,change-password}`
- **Complaints:** `/complaints` (CRUD, `my`, `hotspots`, `dashboard`, `delete-reasons`, `status`, `assign`, `attachments`, `analysis`, `idempotency_key`)
- **ML Preview & Media:** `/nlp/{preview,generate-title}`, `/image/analyze`
- **Location:** `/location/{states,districts,corporations,municipalities,talukas,mandals,gram-panchayats,resolve-gps}`
- **Social & Leaderboards:** `/complaints/{public_id}/{upvote,comments}`, `/leaderboard/{citizens,departments,officers,area,district}`
- **Notifications:** `/notifications` (CRUD, `read`, `preferences`, SSE `stream`)
- **Admin:** `/admin/{users,officers,departments,stats,escalated,geocode-complaints,complaints}`
- **WhatsApp Webhook:** `POST /webhook/whatsapp` (Twilio form-encoded)

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest tests -v
```

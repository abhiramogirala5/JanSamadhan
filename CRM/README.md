<h1 align="center">🏛️ JanSamadhan — जन समाधान</h1>

<div align="center">
  <h3>Civic Grievance Management System (AIML Major Project)</h3>
  <p><em>"जन की आवाज़, सरकार के द्वार" — Citizen's Voice at Government's Door</em></p>
</div>

<p align="center">
  <img src="https://img.shields.io/badge/Backend-FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Frontend-React_19-61DAFB?style=for-the-badge&logo=react&logoColor=black" alt="React" />
  <img src="https://img.shields.io/badge/Database-Supabase_Postgres-3ECF8E?style=for-the-badge&logo=supabase&logoColor=white" alt="Supabase" />
  <img src="https://img.shields.io/badge/ML-Conventional_NLP_%26_CV-orange?style=for-the-badge" alt="Conventional ML" />
</p>

---

JanSamadhan is a full-stack civic grievance platform that classifies, routes, deduplicates, and tracks citizen complaints using **conventional NLP, ML, computer vision, and geospatial intelligence** — with **zero LLMs or hosted generative AI APIs**.

See [Text Intelligence Service](backend/text_intelligence/README.md) for the local IndicBERTv2 + multilingual-E5 + XGBoost service, training datasets, and evaluation metrics.

---

## 📁 Folder Layout

```text
CRM/
├── frontend/                   # React 19 + Vite 8 + Leaflet + i18next + PWA
└── backend/                    # FastAPI + SQLAlchemy 2.x + Alembic + Pytest
    ├── app/
    │   ├── api/routes/         # Auth, complaints, departments, NLP, image, location, social, notifications, admin, WhatsApp
    │   ├── core/               # Config, constants, error handlers, security (scrypt + JWT)
    │   ├── database/           # SQLAlchemy base & lazy session engine
    │   ├── models/             # ORM models
    │   ├── schemas/            # Pydantic v2 DTOs
    │   └── services/           # Rules, ML gateway, fusion, assignment/SLA, gamification, geocoding, notifications, storage, WhatsApp
    ├── clip_service/           # Flask CLIP ViT-B/32 service (:5001)
    ├── text_intelligence/      # FastAPI IndicBERTv2 + E5 + XGBoost service (:8001)
    ├── scripts/                # Utility scripts (e.g. update_translations.py)
    ├── tests/                  # Pytest suite (31 passing tests on isolated SQLite)
    └── seed_departments.py     # Telangana department definitions (GHMC, HMWSSB, TSSPDCL, etc.)
```

---

## ✨ Key Features

- **Citizen Portal:** 3-step filing with GPS/voice/multi-image evidence, 7-level location hierarchy, live non-LLM classification preview, timeline audit trail, upvotes/comments, public feed, hotspot map, leaderboards, and multilingual UI (i18next).
- **Officer & Admin Portals:** Department queues, lifecycle transitions (`submitted → assigned → in_progress → resolved / rejected / escalated`), manual overrides, SLA deadline tracking & escalation (Level 1→2→3), officer management, system stats, and batch geocoding.
- **WhatsApp Bot (Twilio):** File complaints via plain text or GPS location share, check complaint status (`STATUS`), and receive lifecycle alerts — mapped to `/api/webhook/whatsapp`.
- **Notifications:** Persistent Postgres notifications + preferences + real-time Server-Sent Events (`/api/notifications/stream`).
- **Gamification:** Citizen & officer points, badge tiers, and monthly department performance rollups.

---

## 🧠 AIML Architecture (No LLMs)

| Layer | Service | Role |
| :--- | :--- | :--- |
| **Rules & Routing** | `backend/app/services/rules.py` | Multilingual keyword classifier (14 categories), priority/safety cues, Telangana department routing, SLA calculation, Haversine & Jaccard similarity |
| **Text Intelligence** | `backend/text_intelligence/` (`:8001`) | Fine-tuned IndicBERTv2 + `multilingual-e5-small` (384-dim) + XGBoost category & priority classifiers |
| **Vision (CLIP)** | `backend/clip_service/` (`:5001`) | CLIP ViT-B/32 image embeddings (512-dim), zero-shot relevance, batch image similarity |
| **Fusion & Dedup** | `backend/app/services/fusion.py` | Deterministic hybrid classification (never demotes rule-detected critical hazards) and multimodal duplicate score (`0.35 text + 0.40 image + 0.25 location`, or `0.60 text + 0.40 location` without image) |

---

## 🚀 Local Development

### 1. FastAPI Backend (`:5000`)
```powershell
cd CRM\backend
# Set DATABASE_URL=postgresql+psycopg://... in .env (plus optional Twilio keys)
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 5000 --reload
```

Run backend tests:
```powershell
.\CRM\backend\.venv\Scripts\python.exe -m pytest CRM\backend\tests -v
```

### 2. Optional ML Microservices
- **Text Intelligence (`:8001`):** See [backend/text_intelligence/README.md](backend/text_intelligence/README.md).
- **CLIP Service (`:5001`):** Run `CRM\backend\clip_service\start_clip_service.bat`.

### 3. React Frontend (`:3000`)
```powershell
cd CRM\frontend
npm install
npm run dev
```

*(Frontend expects `VITE_API_URL=http://127.0.0.1:5000/api`.)*

---

## 🗂️ API Overview

All routes are mounted under both `/api` and `/api/v1`:

- **Health:** `GET /health`
- **Auth:** `POST /auth/register`, `POST /auth/login`, `GET/PUT /auth/profile`, `PUT /auth/change-password`
- **Complaints:** `POST/GET /complaints`, `GET /complaints/my`, `GET /complaints/hotspots`, `GET /complaints/dashboard`, `GET /complaints/delete-reasons`, `GET/PATCH/DELETE /complaints/{public_id}`, `PUT/PATCH /complaints/{public_id}/status`, `POST /complaints/{public_id}/assign`, `POST /complaints/{public_id}/attachments`, `POST /complaints/{public_id}/analysis`
- **ML & Media Preview:** `POST /nlp/preview`, `POST /nlp/generate-title`, `POST /image/analyze`
- **Location:** `GET /location/{states,districts,corporations,municipalities,talukas,mandals,gram-panchayats}`, `POST /location/resolve-gps`
- **Social & Leaderboards:** `POST /complaints/{public_id}/{upvote,comments}`, `GET /leaderboard/{citizens,departments,officers,area,district}`
- **Notifications:** `GET /notifications`, `GET /notifications/stream` (SSE), `PUT /notifications/{read,preferences}`, `DELETE /notifications`
- **Admin:** `GET /admin/{users,departments,stats,escalated}`, `POST /admin/{officers,geocode-complaints}`, `PUT /admin/users/{id}/{toggle-status,department}`, `DELETE /admin/complaints/{public_id}`
- **WhatsApp Webhook:** `POST /webhook/whatsapp` (Twilio form-encoded)

---

## 🔐 Security Notes

- Password hashing uses stdlib `scrypt` with salt; tokens use signed HS256 JWT (`Authorization: Bearer <token>` or SSE `?token=`).
- Upload storage verifies magic bytes (not just `Content-Type`) and computes SHA-256 checksums.
- Never commit `.env`, API keys, uploaded citizen media, or trained model weights.

---

## 📄 License

Distributed under the **MIT License**.

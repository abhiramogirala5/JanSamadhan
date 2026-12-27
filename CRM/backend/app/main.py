from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import (
    admin,
    analysis,
    attachments,
    auth,
    complaints,
    departments,
    health,
    image,
    location,
    nlp,
    notifications,
    social,
    whatsapp,
)
from app.core.config import settings
from app.core.errors import register_error_handlers

app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Civic complaint management API (conventional ML/NLP only — no LLM dependency).",
)

register_error_handlers(app)

raw_origins = [
    settings.frontend_url.rstrip("/"),
    "http://localhost:3000",
    "http://localhost:3001",
    "http://127.0.0.1:3000",
    "http://127.0.0.1:5173",
]
# Preserve order and deduplicate
allowed_origins = list(dict.fromkeys(o for o in raw_origins if o))
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "X-Request-ID", "Idempotency-Key"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "geolocation=(self), microphone=(self)")
    return response

# Health at root (handbook + Express compatibility)
app.include_router(health.router)

# Mount under /api (matches frozen React api.jsx) AND /api/v1 (versioned contract)
for prefix in ("/api", "/api/v1"):
    app.include_router(auth.router, prefix=prefix)
    app.include_router(complaints.router, prefix=prefix)
    app.include_router(departments.router, prefix=prefix)
    app.include_router(analysis.router, prefix=prefix)
    app.include_router(attachments.router, prefix=prefix)
    app.include_router(nlp.router, prefix=prefix)
    app.include_router(image.router, prefix=prefix)
    app.include_router(location.router, prefix=prefix)
    app.include_router(social.router, prefix=prefix)
    app.include_router(notifications.router, prefix=prefix)
    app.include_router(admin.router, prefix=prefix)
    app.include_router(whatsapp.router, prefix=prefix)


@app.get("/")
def root():
    return {"message": "Jansamadhan API is running"}

"""Deterministic rule-based NLP classifier, SLA calculator, and dept router.

No LLM APIs are used anywhere in this module.
Ported from JanSamadhan/CRM/backend/src/services/nlpService.js.
"""

from datetime import datetime, timedelta, timezone
import math
import re

from app.core.constants import (
    CATEGORY_TO_DEPT_CODE,
    PRIORITY_SLA_FACTOR,
    SLA_BASE_HOURS,
    TELANGANA_DEPARTMENTS,
)

_DEPT_BY_CODE = {d["code"]: d for d in TELANGANA_DEPARTMENTS}

_PATTERNS: dict[str, dict] = {
    "roads": {
        "kw": [
            "road", "pothole", "street damage", "broken street", "highway",
            "bridge", "flyover", "footpath", "pavement", "asphalt", "speed breaker",
            "broken road", "sarak", "sadak", "gaddha", "सड़क", "गड्ढा", "पुल",
        ],
        "rx": [r"pot\s*hole", r"broken\s*road", r"road\s*(damage|repair|block|crack|unsafe)"],
        "w": 1.2,
    },
    "water_supply": {
        "kw": [
            "water", "pipeline", "pipe", "leak", "tap", "borewell", "contaminated",
            "no water", "water shortage", "pani", "paani", "neer", "पानी", "नल", "पाइप",
        ],
        "rx": [r"water\s*(supply|shortage|cut|leak)", r"no\s*water", r"pipe\s*(burst|leak|broken)"],
        "w": 1.0,
    },
    "electricity": {
        "kw": [
            "electricity", "power", "current", "electric", "transformer", "pole",
            "wire", "sparking", "power cut", "outage", "voltage", "bijli", "live wire",
            "बिजली", "करंट", "तार",
        ],
        "rx": [r"power\s*(cut|outage|failure)", r"no\s*(electricity|power)", r"live\s*wire"],
        "w": 1.0,
    },
    "waste_management": {
        "kw": [
            "garbage", "waste", "trash", "dump", "dustbin", "litter", "dirty",
            "stinking", "sweeping", "kachra", "safai", "dead animal", "कचरा", "गंदगी",
        ],
        "rx": [r"garbage\s*(not|collection|dump|overflow)", r"dead\s*animal"],
        "w": 1.0,
    },
    "drainage": {
        "kw": [
            "drain", "drainage", "blocked", "clog", "flood", "waterlogging",
            "overflow", "manhole", "open drain", "sewer", "sewerage", "nali", "नाली", "सीवर",
        ],
        "rx": [r"drain\s*(blocked|clog|overflow)", r"water\s*(logging|stagnant|flood)", r"manhole\s*(open|broken)"],
        "w": 1.0,
    },
    "infrastructure": {
        "kw": ["building", "structure", "wall", "roof", "collapse", "encroachment", "public toilet"],
        "rx": [r"building\s*(collapse|crack|dangerous)", r"wall\s*(broken|fallen)"],
        "w": 0.9,
    },
    "parks": {
        "kw": ["park", "garden", "playground", "bench", "swing", "fallen tree", "पार्क"],
        "rx": [r"park\s*(dirty|broken|maintenance)", r"tree\s*(fallen|blocking)"],
        "w": 0.9,
    },
    "health": {
        "kw": ["hospital", "doctor", "medicine", "health", "mosquito", "dengue", "malaria", "clinic"],
        "rx": [r"hospital\s*(not|closed|no\s*doctor)", r"dengue|malaria|cholera|typhoid"],
        "w": 0.9,
    },
    "education": {
        "kw": ["school", "teacher", "education", "student", "classroom", "midday meal", "anganwadi"],
        "rx": [r"teacher\s*(absent|not\s*coming)", r"midday\s*meal"],
        "w": 0.8,
    },
    "public_services": {
        "kw": ["service", "office", "certificate", "ration", "pension", "subsidy", "bribe", "aadhaar"],
        "rx": [r"ration\s*(not|card|shop)", r"pension\s*(not|delayed)", r"bribe\s*(demanded|taken)"],
        "w": 0.8,
    },
    "law_enforcement": {
        "kw": ["police", "crime", "theft", "robbery", "harassment", "traffic", "accident", "suspicious"],
        "rx": [r"illegal\s*(parking|construction)", r"chain\s*snatching", r"suspicious\s*(people|activity)"],
        "w": 0.8,
    },
    "street_lights": {
        "kw": ["street light", "streetlight", "street lamp", "lamp post", "bulb fused", "dark at night"],
        "rx": [r"street\s*light\s*(not|broken|off|fused|out)", r"light\s*not\s*(working|on)"],
        "w": 1.0,
    },
    "noise_pollution": {
        "kw": ["noise", "loud", "loudspeaker", "honking", "dj"],
        "rx": [r"noise\s*(pollution|disturbance)", r"loud\s*(music|speaker)"],
        "w": 0.8,
    },
}

_PRIORITY_KW: dict[str, list[str]] = {
    "critical": [
        "emergency", "urgent", "dangerous", "life threatening", "accident",
        "death", "collapse", "explosion", "fire", "flood", "electric shock",
        "live wire", "ambulance", "bridge collapse", "आपातकाल", "खतरनाक",
    ],
    "high": [
        "no water", "power cut", "sewage overflow", "road blocked",
        "3 days", "4 days", "5 days", "week ago", "since yesterday",
        "submerged", "overflowing", "disease", "contaminated", "no electricity",
    ],
    "medium": ["broken", "damaged", "leaking", "pothole", "garbage", "dirty", "not working", "blocked"],
    "low": ["small", "minor", "request", "suggestion", "improvement", "not urgent"],
}


def preprocess(text: str) -> str:
    cleaned = re.sub(r"[^\w\s\u0900-\u097f\u0c00-\u0c7f\u0b80-\u0bff]", " ", (text or "").lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def detect_priority(text: str) -> str:
    pt = preprocess(text)
    for level in ("critical", "high", "medium", "low"):
        if any(kw in pt for kw in _PRIORITY_KW[level]):
            return level
    return "medium"


def compute_sla_deadline(category: str, priority: str, start: datetime | None = None) -> tuple[int, datetime]:
    base = SLA_BASE_HOURS.get(category, 72)
    factor = PRIORITY_SLA_FACTOR.get(priority, 0.75)
    sla_hours = max(4, round(base * factor))
    base_time = start or datetime.now(timezone.utc)
    return sla_hours, base_time + timedelta(hours=sla_hours)


def route_department(category: str) -> dict[str, object]:
    code = CATEGORY_TO_DEPT_CODE.get(category, "GHMC")
    dept = _DEPT_BY_CODE[code]
    return {
        "department_code": dept["code"],
        "department_name": dept["name"],
    }


def classify_rules(text: str) -> dict[str, object]:
    pt = preprocess(text)
    scores: dict[str, float] = {}

    for cat, cfg in _PATTERNS.items():
        score = 0.0
        for kw in cfg["kw"]:
            if kw == "park" and not re.search(r"\bparks?\b", pt):
                continue
            if kw in pt:
                score += len(kw.split()) * 1.5 * cfg["w"]
        for pattern in cfg["rx"]:
            if re.search(pattern, pt):
                score += 3.0 * cfg["w"]
        scores[cat] = score

    best_cat, best_score = max(scores.items(), key=lambda kv: kv[1])
    if best_score <= 0:
        best_cat = "other"
        confidence = 0.30
    else:
        confidence = min(0.92, round(0.45 + (best_score / (best_score + 4.0)) * 0.47, 4))

    priority = detect_priority(text)
    sla_hours, sla_deadline = compute_sla_deadline(best_cat, priority)
    routing = route_department(best_cat)

    return {
        "category": best_cat,
        "priority": priority,
        "confidence": confidence,
        "sla_hours": sla_hours,
        "sla_deadline": sla_deadline.isoformat(),
        **routing,
    }


def generate_template_title(text: str, category: str | None = None, priority: str | None = None) -> str:
    """Deterministic non-LLM title generator."""
    cat = (category or classify_rules(text)["category"]).replace("_", " ").title()
    prio = (priority or detect_priority(text)).upper()
    snippet = " ".join((text or "").strip().split()[:8]).rstrip(".,;:")
    if snippet:
        return f"[{prio}] {cat}: {snippet}"[:120]
    return f"[{prio}] {cat} Issue"


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in meters between two WGS84 coordinates."""
    r = 6_371_000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def jaccard_similarity(text_a: str, text_b: str) -> float:
    tokens_a = set(preprocess(text_a).split())
    tokens_b = set(preprocess(text_b).split())
    if not tokens_a or not tokens_b:
        return 0.0
    return round(len(tokens_a & tokens_b) / len(tokens_a | tokens_b), 4)

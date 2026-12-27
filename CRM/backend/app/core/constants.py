"""Canonical domain constants shared across JanSamadhan backend and ML contracts."""

from enum import StrEnum


class ComplaintCategory(StrEnum):
    ROADS = "roads"
    WATER_SUPPLY = "water_supply"
    ELECTRICITY = "electricity"
    WASTE_MANAGEMENT = "waste_management"
    DRAINAGE = "drainage"
    INFRASTRUCTURE = "infrastructure"
    PARKS = "parks"
    HEALTH = "health"
    EDUCATION = "education"
    PUBLIC_SERVICES = "public_services"
    LAW_ENFORCEMENT = "law_enforcement"
    STREET_LIGHTS = "street_lights"
    NOISE_POLLUTION = "noise_pollution"
    OTHER = "other"


class PriorityLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ComplaintStatus(StrEnum):
    SUBMITTED = "submitted"
    UNDER_REVIEW = "under_review"
    TRIAGED = "triaged"
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    ESCALATED = "escalated"
    RESOLVED = "resolved"
    CLOSED = "closed"
    REJECTED = "rejected"


ALLOWED_STATUSES: set[str] = {s.value for s in ComplaintStatus}

# Allowed lifecycle transitions (prevents invalid jumps like resolved -> submitted)
ALLOWED_STATUS_TRANSITIONS: dict[str, set[str]] = {
    "submitted": {"under_review", "triaged", "assigned", "escalated", "rejected"},
    "under_review": {"triaged", "assigned", "in_progress", "escalated", "rejected"},
    "triaged": {"assigned", "under_review", "escalated", "rejected"},
    "assigned": {"in_progress", "under_review", "escalated", "rejected"},
    "in_progress": {"resolved", "escalated", "rejected"},
    "escalated": {"assigned", "in_progress", "resolved", "rejected"},
    "resolved": {"closed"},
    "closed": set(),
    "rejected": set(),
}

# Priority ordering (higher index = more urgent)
PRIORITY_ORDER: list[str] = [
    PriorityLevel.LOW.value,
    PriorityLevel.MEDIUM.value,
    PriorityLevel.HIGH.value,
    PriorityLevel.CRITICAL.value,
]

# Base SLA hours per category (from existing CRM nlpService.js)
SLA_BASE_HOURS: dict[str, int] = {
    "electricity": 12,
    "law_enforcement": 12,
    "water_supply": 18,
    "drainage": 24,
    "waste_management": 24,
    "health": 24,
    "street_lights": 36,
    "roads": 48,
    "noise_pollution": 48,
    "infrastructure": 72,
    "other": 72,
    "parks": 96,
    "education": 96,
    "public_services": 120,
}

PRIORITY_SLA_FACTOR: dict[str, float] = {
    "critical": 0.25,
    "high": 0.5,
    "medium": 0.75,
    "low": 1.0,
}

# Telangana / Hyderabad department routing (matches existing CRM CITY_DEPT_MAP)
TELANGANA_DEPARTMENTS: list[dict[str, object]] = [
    {
        "code": "GHMC",
        "name": "Greater Hyderabad Municipal Corporation",
        "sla_hours": 24,
        "jurisdiction": "Telangana",
    },
    {
        "code": "HMWSSB",
        "name": "Hyderabad Metro Water Supply & Sewerage Board",
        "sla_hours": 24,
        "jurisdiction": "Telangana",
    },
    {
        "code": "TSSPDCL",
        "name": "TS Southern Power Distribution Company",
        "sla_hours": 12,
        "jurisdiction": "Telangana",
    },
    {
        "code": "HYDPOL",
        "name": "Hyderabad City Police",
        "sla_hours": 12,
        "jurisdiction": "Telangana",
    },
    {
        "code": "TSHFW",
        "name": "Health & Family Welfare - Telangana",
        "sla_hours": 24,
        "jurisdiction": "Telangana",
    },
    {
        "code": "TSEDU",
        "name": "School Education Department - Telangana",
        "sla_hours": 96,
        "jurisdiction": "Telangana",
    },
    {
        "code": "TSRTC",
        "name": "Telangana State Road Transport Corporation",
        "sla_hours": 48,
        "jurisdiction": "Telangana",
    },
    {
        "code": "HMDA",
        "name": "Hyderabad Metropolitan Development Authority",
        "sla_hours": 72,
        "jurisdiction": "Telangana",
    },
]

CATEGORY_TO_DEPT_CODE: dict[str, str] = {
    "roads": "GHMC",
    "infrastructure": "GHMC",
    "waste_management": "GHMC",
    "parks": "GHMC",
    "public_services": "GHMC",
    "street_lights": "GHMC",
    "water_supply": "HMWSSB",
    "drainage": "HMWSSB",
    "electricity": "TSSPDCL",
    "law_enforcement": "HYDPOL",
    "noise_pollution": "HYDPOL",
    "health": "TSHFW",
    "education": "TSEDU",
    "other": "GHMC",
}

CITIZEN_DELETE_REASONS: list[dict[str, str]] = [
    {"code": "issue_resolved", "label": "Issue resolved already"},
    {"code": "filed_by_mistake", "label": "Filed by mistake"},
    {"code": "duplicate_report", "label": "I filed a duplicate report"},
    {"code": "wrong_information", "label": "Wrong information submitted"},
    {"code": "privacy_concern", "label": "Privacy concern"},
    {"code": "other", "label": "Other reason"},
]

# Duplicate fusion weights & thresholds (ported from duplicateDetectionService.js)
DUPLICATE_WEIGHTS_WITH_IMAGE: dict[str, float] = {
    "text": 0.35,
    "image": 0.40,
    "location": 0.25,
}
DUPLICATE_WEIGHTS_WITHOUT_IMAGE: dict[str, float] = {
    "text": 0.60,
    "image": 0.00,
    "location": 0.40,
}
DUPLICATE_THRESHOLDS: dict[str, float] = {
    "HIGH": 0.70,
    "PROBABLE": 0.55,
    "POSSIBLE": 0.40,
}
DUPLICATE_SEARCH_RADIUS_M: float = 500.0
DUPLICATE_SEARCH_DAYS: int = 30

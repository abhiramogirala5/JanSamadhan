from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ComplaintCreate(BaseModel):
    description: str = Field(min_length=10, max_length=10000)
    title: str | None = Field(default=None, max_length=240)
    audio_transcript: str | None = Field(default=None, max_length=10000)
    category: str | None = Field(default=None, max_length=64)
    priority: str | None = Field(default=None, max_length=20)
    address_text: str | None = Field(default=None, max_length=500)
    address: str | None = Field(default=None, max_length=500)
    landmark: str | None = Field(default=None, max_length=120)
    pincode: str | None = Field(default=None, max_length=16)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    state_id: str | None = None
    district_id: str | None = None
    corporation_id: str | None = None
    municipality_id: str | None = None
    taluka_id: str | None = None
    mandal_id: str | None = None
    gram_panchayat_id: str | None = None
    images: list | None = None
    is_anonymous: bool = False
    is_public: bool = True
    idempotency_key: str | None = Field(default=None, max_length=100)

    @field_validator(
        "latitude",
        "longitude",
        "state_id",
        "district_id",
        "corporation_id",
        "municipality_id",
        "taluka_id",
        "mandal_id",
        "gram_panchayat_id",
        "title",
        "category",
        "priority",
        "address",
        "address_text",
        "landmark",
        "pincode",
        "audio_transcript",
        "idempotency_key",
        mode="before",
    )
    @classmethod
    def empty_str_to_none(cls, v):
        if isinstance(v, str) and not v.strip():
            return None
        return v

    @model_validator(mode="after")
    def coordinates_must_come_together(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must be supplied together")
        return self


class ComplaintUpdate(BaseModel):
    description: str | None = Field(default=None, min_length=10, max_length=10000)
    address_text: str | None = Field(default=None, max_length=500)


class ComplaintStatusUpdate(BaseModel):
    status: str = Field(
        pattern="^(submitted|under_review|triaged|assigned|in_progress|escalated|resolved|closed|rejected)$"
    )
    note: str | None = Field(default=None, max_length=1000)


class ComplaintRead(BaseModel):
    id: str
    public_id: str
    description: str
    address_text: str | None
    latitude: float | None
    longitude: float | None
    status: str
    triage_status: str = "pending"
    manual_override: bool = False
    assigned_department_id: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

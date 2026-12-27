from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ComplaintCreate(BaseModel):
    description: str = Field(min_length=10, max_length=10000)
    address_text: str | None = Field(default=None, max_length=500)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    idempotency_key: str | None = Field(default=None, max_length=100)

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
    id: int
    public_id: str
    description: str
    address_text: str | None
    latitude: float | None
    longitude: float | None
    status: str
    triage_status: str = "pending"
    manual_override: bool = False
    assigned_department_id: int | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

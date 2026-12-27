from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=20)


class UserRead(BaseModel):
    id: int
    full_name: str
    email: EmailStr | None
    phone: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

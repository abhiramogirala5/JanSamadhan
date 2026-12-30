from pydantic import BaseModel, ConfigDict


class DepartmentRead(BaseModel):
    id: str
    name: str
    jurisdiction: str | None
    is_active: bool

    model_config = ConfigDict(from_attributes=True)

from pydantic import BaseModel, Field


class AnalysisIngest(BaseModel):
    model_name: str = Field(min_length=1, max_length=100)
    model_version: str | None = Field(default=None, max_length=80)
    category: str | None = None
    language: str | None = None
    priority: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    result_json: dict = Field(default_factory=dict)

"""Messages passed between agents."""
from typing import Literal

from pydantic import BaseModel


class QualityReport(BaseModel):
    rows_in: int
    rows_out: int
    notes: list[str]


class Anomaly(BaseModel):
    segment: str
    latest: float
    typical: float
    score: float
    severity: Literal["medium", "high"]
    reason: str


class AgentStep(BaseModel):
    agent: str
    status: Literal["done", "skipped", "failed"]
    seconds: float
    error: str = ""
    tokens: int = 0
    detail: str = ""

"""Messages passed between agents."""
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, with_config
from typing_extensions import TypedDict


class Fact(TypedDict):
    label: str
    value: str
    raw: float
    name: str


@with_config(ConfigDict(extra="forbid"))
class Analytics(TypedDict):
    monthly: list[dict[str, Any]]
    trend: str
    seasonality: str
    forecast: dict[str, Any] | None
    regions: list[dict[str, Any]]
    products: list[dict[str, Any]]
    correlations: list[str]
    year_on_year: dict[str, Any] | None
    change_point: dict[str, Any] | None


class Source(BaseModel):
    fact_id: str
    url: str
    title: str
    domain: str
    published: str | None
    retrieved: str
    relevance: str
    score: float | None = None


class RecommendationDetail(BaseModel):
    problem: str
    action: str
    evidence: list[str]
    impact: str
    priority: Literal["high", "medium", "low"]
    confidence: Literal["high", "medium", "low"]
    confidence_basis: str
    expected_outcome: str
    risks: list[str]
    verification: str
    sources: list[str]


class QualityReport(BaseModel):
    rows_in: int
    rows_out: int
    notes: list[str]
    rows_dropped: int = 0
    duplicates: int = 0
    missing: dict[str, int] = {}
    penalties: dict[str, float] = {}
    score: int = 100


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

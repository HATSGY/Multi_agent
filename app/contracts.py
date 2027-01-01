"""What each agent reads and returns. The graph validates both on every step."""
from typing import Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from app.llm import Strategy
from app.schemas import (
    Analytics,
    Anomaly,
    Fact,
    QualityReport,
    RecommendationDetail,
    Source,
)


class Contract(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")


class Output(Contract):
    status: Literal["done", "skipped"] = "done"  # recorded in the trace, not in state


class DataEngineerInput(Contract):
    raw: pd.DataFrame | None = None  # None: the caller supplies prepared data
    mapping: dict[str, str | None] = Field(default_factory=dict)
    dayfirst: bool = True
    last_month_complete: bool = False
    question: str = ""


class DataEngineerOutput(Output):
    df: pd.DataFrame | None = None
    notes: list[str] = Field(default_factory=list)
    quality: QualityReport | None = None
    customers: dict | None = None
    daily: bool = False


class AnalystInput(Contract):
    df: pd.DataFrame
    question: str
    daily: bool = False


class AnalystOutput(Output):
    facts: dict[str, Fact]
    focus: str
    analytics: Analytics


class AnomalyInput(Contract):
    df: pd.DataFrame
    facts: dict[str, Fact]


class AnomalyOutput(Output):
    anomalies: list[Anomaly]
    facts: dict[str, Fact] = Field(default_factory=dict)


class ResearchInput(Contract):
    facts: dict[str, Fact]


class ResearchOutput(Output):
    sources: list[Source]
    research_note: str = ""


class StrategistInput(Contract):
    question: str
    facts: dict[str, Fact]
    feedback: list[str] = Field(default_factory=list)
    attempts: int = 0
    tokens: int = 0


class StrategistOutput(Output):
    strategy: Strategy
    attempts: int
    mode: Literal["Gemini", "rules"]
    fallback: str = ""
    tokens: int = 0


class ReviewerInput(Contract):
    question: str
    facts: dict[str, Fact]
    analytics: Analytics
    strategy: Strategy
    mode: Literal["Gemini", "rules"]
    attempts: int
    tokens: int = 0


class ReviewerOutput(Output):
    approved: bool
    feedback: list[str]
    review: str
    final: bool = False
    tokens: int = 0


class WriterInput(Contract):
    question: str
    facts: dict[str, Fact]
    analytics: Analytics
    strategy: Strategy
    approved: bool
    review: str
    mode: Literal["Gemini", "rules"]
    attempts: int
    fallback: str = ""
    anomalies: list[Anomaly] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    research_note: str = "Not performed: the research step failed."
    notes: list[str] = Field(default_factory=list)
    quality: QualityReport | None = None
    customers: dict | None = None


class WriterOutput(Output):
    report: str
    recommendations: list[RecommendationDetail] = Field(default_factory=list)

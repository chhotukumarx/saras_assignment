from pydantic import BaseModel, ConfigDict, Field


class KeyMetric(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    value: str
    period: str = ""
    speaker: str = ""


class AnalystQA(BaseModel):
    model_config = ConfigDict(extra="forbid")

    analyst: str = ""
    question: str
    answer: str


class SummaryContent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tldr: list[str] = Field(min_length=3, max_length=5)
    management_commentary: list[str]
    guidance_outlook: list[str]
    segment_performance: list[str]
    key_metrics: list[KeyMetric]
    analyst_qa: list[AnalystQA]
    risks: list[str]


class SummaryMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company: str = ""
    ticker: str = ""
    scrip_code: str = ""
    quarter: str = ""
    call_date: str = ""
    source_url: str = ""


class TranscriptSummary(SummaryContent):
    metadata: SummaryMetadata

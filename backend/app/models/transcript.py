from datetime import datetime

from pydantic import BaseModel


class Transcript(BaseModel):
    id: str
    symbol: str
    company: str
    sector: str
    quarter: str | None = None
    quarter_ended: str | None = None
    call_date: str | None = None
    filed_at: datetime | None = None
    title: str
    source: str
    transcript_url: str
    discovered_at: datetime

import asyncio
import hashlib
import logging
import re
import time
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
from fastapi import HTTPException, WebSocket, WebSocketDisconnect
from pypdf.errors import PdfReadError # pyright: ignore[reportMissingImports]

from app.core.config import (
    BSE_ANNOUNCEMENTS_URL,
    BSE_FILINGS_PAGE,
    COMPANIES,
    INITIAL_LOOKBACK_DAYS,
    NSE_ANNOUNCEMENTS_URL,
    NSE_FILINGS_PAGE,
    POLL_INTERVAL_SECONDS,
    REQUEST_INTERVAL_SECONDS,
)
from app.core.extraction import download_and_extract, text_path
from app.models.transcript import Transcript

logger = logging.getLogger(__name__)


class MonitorState:
    def __init__(self) -> None:
        self.transcripts: dict[str, Transcript] = {}
        self.last_checked_at: datetime | None = None
        self.source_errors: dict[str, str | None] = {"NSE": None, "BSE": None}
        self.source_retry_after: dict[str, datetime] = {}
        self.last_request_at: dict[str, float] = {}
        self.scan_lock = asyncio.Lock()
        self.is_scanning = False
        self.client: httpx.AsyncClient | None = None
        self.nse_warmed = False
        self.bse_warmed = False


state = MonitorState()


class TranscriptStream:
    def __init__(self) -> None:
        self.connections: set[WebSocket] = set()

    async def publish(self, transcript: Transcript) -> None:
        message = {"type": "transcript.new", "data": transcript.model_dump(mode="json")}
        disconnected = []
        for connection in tuple(self.connections):
            try:
                await connection.send_json(message)
            except (RuntimeError, WebSocketDisconnect):
                disconnected.append(connection)
        for connection in disconnected:
            self.connections.discard(connection)


transcript_stream = TranscriptStream()


def _quarter_from_text(text: str) -> str | None:
    match = re.search(r"\bQ([1-4])\s*FY\s*['’]?\s*(20\d{2}|\d{2})\b", text, re.IGNORECASE)
    if not match:
        return None
    year = match.group(2)
    return f"Q{match.group(1)} FY{year[-2:]}"


def _quarter_end(quarter: str | None) -> str | None:
    if quarter is None:
        return None
    quarter_number = int(quarter[1])
    fy_end_year = int("20" + quarter[-2:])
    period_ends = {
        1: date(fy_end_year - 1, 6, 30),
        2: date(fy_end_year - 1, 9, 30),
        3: date(fy_end_year - 1, 12, 31),
        4: date(fy_end_year, 3, 31),
    }
    return period_ends[quarter_number].isoformat()


def _parse_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        for date_format in (
            "%d-%b-%Y %H:%M:%S",
            "%d-%b-%Y",
            "%d-%m-%Y %H:%M:%S",
            "%d-%m-%Y",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d",
        ):
            try:
                parsed = datetime.strptime(value, date_format)
                break
            except ValueError:
                continue
        else:
            return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _first_value(item: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = item.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def _rows_from_payload(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        for key in ("data", "Data", "Table", "Table1", "announcements", "results"):
            rows = payload.get(key)
            if isinstance(rows, list):
                return [row for row in rows if isinstance(row, dict)]
        if not payload:
            return []
    raise ValueError("Exchange response did not contain an announcement list")


def _is_concall_transcript(text: str) -> bool:
    normalized = text.casefold()
    return "transcript" in normalized and any(
        phrase in normalized
        for phrase in ("earnings", "conference call", "analyst", "investor", "concall")
    )


def _announcement_to_transcript(
    company: dict[str, str], item: dict[str, Any], source: str
) -> Transcript | None:
    reported_symbol = _first_value(item, "symbol")
    reported_bse_code = _first_value(item, "SCRIP_CD", "scripCode")
    if reported_symbol and reported_symbol.casefold() != company["symbol"].casefold():
        return None
    if reported_bse_code and reported_bse_code != company["bse_code"]:
        return None

    title = _first_value(
        item,
        "desc",
        "subject",
        "NEWSSUB",
        "HEADLINE",
        "headline",
        "announcementType",
        "detail",
    )
    category = _first_value(item, "CATEGORYNAME", "SUBCATNAME", "category", "subcategory")
    if not _is_concall_transcript(f"{title} {category}"):
        return None

    attachment = _first_value(
        item,
        "attchmntFile",
        "attachment",
        "ATTACHMENTNAME",
        "attachmentName",
        "FILEURL",
        "pdf",
    )
    if not attachment:
        return None
    if attachment.startswith("//"):
        attachment = f"https:{attachment}"
    elif not urlsplit(attachment).scheme:
        if source == "NSE":
            attachment = urljoin("https://nsearchives.nseindia.com/", attachment.lstrip("/"))
        else:
            attachment = urljoin("https://www.bseindia.com/", attachment.lstrip("/"))

    filed_at = None
    for key in (
        "an_dt",
        "DissemDT",
        "News_submission_dt",
        "NEWS_DT",
        "broadcast_date",
        "submissionDate",
        "sort_date",
        "date",
    ):
        filed_at = _parse_datetime(item.get(key))
        if filed_at is not None:
            break

    quarter = _quarter_from_text(f"{title} {category}")
    semantic_key = quarter or attachment.casefold()
    record_id = hashlib.sha256(
        f"{company['symbol']}:{semantic_key}".encode("utf-8")
    ).hexdigest()
    now = datetime.now(UTC)
    return Transcript(
        id=record_id,
        symbol=company["symbol"],
        company=company["name"],
        sector=company["sector"],
        quarter=quarter,
        quarter_ended=_quarter_end(quarter),
        filed_at=filed_at,
        title=title or "Concall transcript",
        source=source,
        transcript_url=attachment,
        discovered_at=now,
    )


def _seed_initial_transcripts() -> None:
    seeds = (
        ("HDFCBANK", "Q2 FY27", "2026-10-17", "2026-10-23", "HDFC Bank Q2 FY27 Earnings Conference Call transcript", "https://www.hdfc.bank.in/content/dam/hdfcbankpws/in/en/pdf/about-us/financial-results/2026-2027/quarter-2/HDFCB-Transcript-Oct17-2026-vF.pdf"),
        ("MARUTI", "Q2 FY27", "2026-10-27", "2026-11-02", "Maruti Suzuki Q2 FY27 Earnings Conference Call transcript", "https://www.marutisuzuki.com/content/dam/arena-eds/corporate/pdf/company-reports/2026-2027/Transcript_earnings_call_Maruti_Suzuki_Q2_FY_27.pdf"),
        ("SUNPHARMA", "Q2 FY27", "2026-10-30", "2026-11-04", "Sun Pharma Q2 FY27 Earnings Call transcript", "https://nsearchives.nseindia.com/corporate/SUNPHARMA456_04112026191520_IntimationSE20261104EarningsCallTranscriptQ2FY27_Signed.pdf"),
        ("INFY", "Q2 FY27", "2026-10-23", "2026-10-28", "Infosys Q2 FY27 Earnings Conference Call transcript", "https://nsearchives.nseindia.com/corporate/Infosys_28102026173824_SE_filing_Earnings_call_transcript.pdf"),
        ("RELIANCE", "Q2 FY27", "2026-10-30", "2026-11-01", "Reliance Industries Q2 FY27 Media and Analyst Call transcript", "https://www.ril.com/sites/default/files/2026-11/30102026-RIL-Media-Analyst-Call-Transcript-Q2-FY2027-1.pdf"),
        ("HINDUNILVR", "Q2 FY27", "2026-10-28", "2026-11-04", "Hindustan Unilever Q2 FY27 Earnings Call transcript", "https://nsearchives.nseindia.com/corporate/HINDUNILVR_04112026193825_SEIntimationTranscriptofEarningsCallSigned.pdf"),
    )
    company_by_symbol = {company["symbol"]: company for company in COMPANIES}
    for symbol, quarter, call_date, filed_date, title, url in seeds:
        company = company_by_symbol[symbol]
        record_id = hashlib.sha256(f"{symbol}:{quarter}".encode("utf-8")).hexdigest()
        state.transcripts[record_id] = Transcript(
            id=record_id,
            symbol=symbol,
            company=company["name"],
            sector=company["sector"],
            quarter=quarter,
            quarter_ended="2026-09-30",
            call_date=call_date,
            filed_at=datetime.fromisoformat(f"{filed_date}T00:00:00+00:00"),
            title=title,
            source="Exchange/company disclosure",
            transcript_url=url,
            discovered_at=datetime.fromisoformat(f"{filed_date}T00:00:00+00:00"),
        )


async def _get_response(
    client: httpx.AsyncClient, url: str, params: dict[str, str] | None = None
) -> httpx.Response:
    host = urlsplit(url).netloc
    for attempt in range(3):
        elapsed = time.monotonic() - state.last_request_at.get(host, 0.0)
        if elapsed < REQUEST_INTERVAL_SECONDS:
            await asyncio.sleep(REQUEST_INTERVAL_SECONDS - elapsed)
        state.last_request_at[host] = time.monotonic()
        try:
            is_bse = "bseindia.com" in host
            referer = BSE_FILINGS_PAGE if is_bse else NSE_FILINGS_PAGE
            origin = "https://www.bseindia.com" if is_bse else "https://www.nseindia.com"
            response = await client.get(
                url,
                params=params,
                headers={"Referer": referer, "Origin": origin},
            )
        except httpx.RequestError:
            if attempt == 2:
                raise
            await asyncio.sleep(2**attempt)
            continue
        if response.status_code == 429 or response.status_code >= 500:
            if attempt < 2:
                await asyncio.sleep(2**attempt)
                continue
        response.raise_for_status()
        return response
    raise RuntimeError(f"Unable to fetch {url}")


async def _fetch_json(
    client: httpx.AsyncClient, url: str, params: dict[str, str]
) -> Any:
    response = await _get_response(client, url, params)
    try:
        return response.json()
    except ValueError as error:
        raise ValueError(f"{url} returned a non-JSON response") from error


async def _warm_exchange(client: httpx.AsyncClient, source: str) -> None:
    if source == "NSE":
        if state.nse_warmed:
            return
        url = NSE_FILINGS_PAGE
    else:
        if state.bse_warmed:
            return
        url = BSE_FILINGS_PAGE
    response = await _get_response(client, url)
    response.raise_for_status()
    if source == "NSE":
        state.nse_warmed = True
    else:
        state.bse_warmed = True


async def _scan_exchange(
    client: httpx.AsyncClient,
    source: str,
    company: dict[str, str],
    from_date: date,
    to_date: date,
) -> list[Transcript]:
    retry_after = state.source_retry_after.get(source)
    if retry_after is not None and datetime.now(UTC) < retry_after:
        return []

    try:
        await _warm_exchange(client, source)
        if source == "NSE":
            payload = await _fetch_json(
                client,
                NSE_ANNOUNCEMENTS_URL,
                {
                    "index": "equities",
                    "symbol": company["symbol"],
                    "from_date": from_date.strftime("%d-%m-%Y"),
                    "to_date": to_date.strftime("%d-%m-%Y"),
                },
            )
            rows = _rows_from_payload(payload)
        else:
            rows = []
            previous_page = []
            page = 1
            while True:
                payload = await _fetch_json(
                    client,
                    BSE_ANNOUNCEMENTS_URL,
                    {
                        "pageno": str(page),
                        "strCat": "-1",
                        "strPrevDate": from_date.strftime("%Y%m%d"),
                        "strScrip": company["bse_code"],
                        "strSearch": "P",
                        "strToDate": to_date.strftime("%Y%m%d"),
                        "strType": "C",
                        "subcategory": "-1",
                    },
                )
                page_rows = _rows_from_payload(payload)
                if not page_rows or page_rows == previous_page:
                    break
                rows.extend(page_rows)
                previous_page = page_rows
                page += 1
    except httpx.HTTPStatusError as error:
        state.source_errors[source] = str(error)
        if error.response.status_code == 403:
            state.source_retry_after[source] = datetime.now(UTC) + timedelta(minutes=30)
        elif error.response.status_code == 429:
            state.source_retry_after[source] = datetime.now(UTC) + timedelta(minutes=15)
        logger.warning(
            "%s announcements unavailable for %s (HTTP %s)",
            source,
            company["symbol"],
            error.response.status_code,
        )
        return []
    except (httpx.RequestError, ValueError) as error:
        state.source_errors[source] = str(error)
        logger.exception("Could not retrieve %s announcements for %s", source, company["symbol"])
        return []

    state.source_errors[source] = None
    state.source_retry_after.pop(source, None)
    found = []
    for item in rows:
        transcript = _announcement_to_transcript(company, item, source)
        if transcript is not None:
            found.append(transcript)
    return found


def _upsert_transcript(transcript: Transcript) -> bool:
    current = state.transcripts.get(transcript.id)
    if current is not None:
        current_date = current.filed_at or current.discovered_at
        incoming_date = transcript.filed_at or transcript.discovered_at
        if incoming_date <= current_date:
            return False
    state.transcripts[transcript.id] = transcript
    return True


async def scan_once() -> dict[str, Any]:
    if state.client is None:
        raise HTTPException(status_code=503, detail="Exchange clients are not ready")
    async with state.scan_lock:
        state.is_scanning = True
        now = datetime.now(UTC)
        from_date = (
            now.date() - timedelta(days=INITIAL_LOOKBACK_DAYS)
            if state.last_checked_at is None
            else now.date() - timedelta(days=2)
        )
        added = 0
        source_queries = 0
        try:
            for company in COMPANIES:
                for source in ("NSE", "BSE"):
                    retry_after = state.source_retry_after.get(source)
                    if retry_after is not None and now < retry_after:
                        continue
                    records = await _scan_exchange(
                        state.client, source, company, from_date, now.date()
                    )
                    source_queries += 1
                    for record in records:
                        if _upsert_transcript(record):
                            added += 1
                            await transcript_stream.publish(record)
                        current = state.transcripts[record.id]
                        if current.transcript_url != record.transcript_url or text_path(current).is_file():
                            continue
                        try:
                            await download_and_extract(state.client, current)
                        except (httpx.HTTPError, PdfReadError, ValueError, OSError) as error:
                            logger.warning("Extraction failed for %s: %s", current.symbol, error)
        finally:
            state.last_checked_at = datetime.now(UTC)
            state.is_scanning = False
        return {
            "checked_at": state.last_checked_at,
            "source_queries": source_queries,
            "new_transcripts": added,
            "source_errors": state.source_errors.copy(),
            "source_retry_after": state.source_retry_after.copy(),
        }


async def poll_forever() -> None:
    while True:
        await scan_once()
        await asyncio.sleep(POLL_INTERVAL_SECONDS)


_seed_initial_transcripts()

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder

from app.core.config import COMPANIES, POLL_INTERVAL_SECONDS
from app.core.monitor import scan_once, state, transcript_stream

router = APIRouter()


@router.get("/")
def index() -> dict[str, str]:
    return {"message": "Concall Transcript Monitor API", "docs": "/docs"}


@router.get("/api/companies")
def get_companies() -> dict[str, Any]:
    companies = []
    for company in COMPANIES:
        transcripts = sorted(
            (record for record in state.transcripts.values() if record.symbol == company["symbol"]),
            key=lambda record: record.filed_at or record.discovered_at,
            reverse=True,
        )
        companies.append(
            {
                **company,
                "exchanges": ["NSE", "BSE"],
                "latest_transcript": transcripts[0].model_dump(mode="json") if transcripts else None,
            }
        )
    return {
        "count": len(companies),
        "poll_interval_seconds": POLL_INTERVAL_SECONDS,
        "last_checked_at": state.last_checked_at,
        "companies": companies,
    }


@router.get("/api/transcripts")
def get_transcripts(
    since: datetime | None = Query(
        default=None,
        description="Only return records discovered after this timestamp",
    ),
) -> dict[str, Any]:
    if since is not None and since.tzinfo is None:
        since = since.replace(tzinfo=UTC)
    transcripts = [
        record
        for record in state.transcripts.values()
        if since is None or record.discovered_at > since
    ]
    transcripts.sort(
        key=lambda record: record.filed_at or record.discovered_at,
        reverse=True,
    )
    return {
        "count": len(transcripts),
        "since": since,
        "last_checked_at": state.last_checked_at,
        "transcripts": [record.model_dump(mode="json") for record in transcripts],
    }


@router.post("/api/refresh")
async def refresh_transcripts() -> dict[str, Any]:
    return await scan_once()


@router.websocket("/ws")
async def websocket_transcripts(websocket: WebSocket) -> None:
    await websocket.accept()
    try:
        await websocket.send_json({"type": "snapshot", "data": jsonable_encoder(get_companies())})
        transcript_stream.connections.add(websocket)
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        transcript_stream.connections.discard(websocket)


@router.get("/api/health")
def get_health() -> dict[str, Any]:
    return {
        "status": "scanning" if state.is_scanning else "ready",
        "last_checked_at": state.last_checked_at,
        "poll_interval_seconds": POLL_INTERVAL_SECONDS,
        "transcript_count": len(state.transcripts),
        "source_errors": state.source_errors.copy(),
        "source_retry_after": state.source_retry_after.copy(),
    }

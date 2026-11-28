import httpx
from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse
from pypdf.errors import PdfReadError

from app.core.extraction import download_and_extract, text_path
from app.core.monitor import state
from app.models.transcript import Transcript

router = APIRouter(prefix="/api/transcripts", tags=["Extract"])


def get_transcript(transcript_id: str) -> Transcript:
    transcript = state.transcripts.get(transcript_id)
    if transcript is None:
        raise HTTPException(status_code=404, detail="Transcript not found")
    return transcript


@router.post("/{transcript_id}/extract")
async def extract_transcript(transcript_id: str) -> dict[str, str]:
    transcript = get_transcript(transcript_id)
    if state.client is None:
        raise HTTPException(status_code=503, detail="Download client is not ready")
    try:
        await download_and_extract(state.client, transcript)
    except httpx.HTTPError as error:
        raise HTTPException(status_code=502, detail="Could not download the PDF") from error
    except (PdfReadError, ValueError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {"id": transcript.id, "text_url": f"/api/transcripts/{transcript.id}/text"}


@router.get("/{transcript_id}/text", response_class=PlainTextResponse)
def get_transcript_text(transcript_id: str) -> str:
    output = text_path(get_transcript(transcript_id))
    if not output.is_file():
        raise HTTPException(status_code=404, detail="Extracted text is not available yet")
    return output.read_text(encoding="utf-8")

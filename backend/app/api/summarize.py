from fastapi import APIRouter, HTTPException

from app.api.extract import get_transcript
from app.core.extraction import text_path
from app.core.summarization import (
    InvalidModelOutputError,
    LLMConfigurationError,
    LLMProviderError,
    LLMRateLimitError,
    load_saved_summary,
    save_generated_summary,
    summarize_transcript,
)
from app.models.summary import TranscriptSummary

router = APIRouter(prefix="/api/transcripts", tags=["Summarize"])


@router.post("/{transcript_id}/summary", response_model=TranscriptSummary)
async def create_transcript_summary(transcript_id: str) -> TranscriptSummary:
    transcript = get_transcript(transcript_id)
    extracted_text_path = text_path(transcript)
    if not extracted_text_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Extracted text is not available yet. Run the extract endpoint first.",
        )

    text = extracted_text_path.read_text(encoding="utf-8")
    if not text.strip():
        raise HTTPException(status_code=422, detail="The extracted transcript is empty.")

    cached = load_saved_summary(extracted_text_path, text)
    if cached is not None:
        return cached

    try:
        summary = await summarize_transcript(text, transcript)
        await save_generated_summary(extracted_text_path, text, summary)
    except LLMConfigurationError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except LLMRateLimitError as error:
        raise HTTPException(status_code=429, detail=str(error)) from error
    except InvalidModelOutputError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    except LLMProviderError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error

    return summary

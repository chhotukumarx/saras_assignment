import asyncio
import logging
from pathlib import Path

import httpx
from pypdf.errors import PyPdfError

from app.core.extraction import download_and_extract
from app.core.monitor import state, transcript_stream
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
from app.models.transcript import Transcript

logger = logging.getLogger(__name__)
summary_lock = asyncio.Lock()


async def generate_summary(transcript: Transcript, path: Path, text: str) -> TranscriptSummary:
    async with summary_lock:
        cached = load_saved_summary(path, text)
        if cached is not None:
            return cached
        
        summary = await summarize_transcript(text, transcript, path.parent / "summary-progress")
        await save_generated_summary(path, text, summary)
        current = state.transcripts.get(transcript.id)
        if current is not None and current.transcript_url == transcript.transcript_url:
            await transcript_stream.publish(
                "summary.ready",
                {
                    "transcript_id": transcript.id,
                    "transcript_url": transcript.transcript_url,
                    "summary": summary.model_dump(mode="json"),
                },
            )
        return summary


async def process_filings(client: httpx.AsyncClient) -> None:
    completed: dict[str, str] = {}
    while True:
        await state.scan_finished.wait()
        state.scan_finished.clear()
        provider_available = True
        for transcript in list(state.transcripts.values()):
            current = state.transcripts.get(transcript.id)
            if current is None or current.transcript_url != transcript.transcript_url:
                continue
            if completed.get(transcript.id) == transcript.transcript_url:
                continue

            try:
                path = await download_and_extract(client, transcript)
                if not provider_available:
                    continue
                text = await asyncio.to_thread(path.read_text, encoding="utf-8")
                await generate_summary(transcript, path, text)
                completed[transcript.id] = transcript.transcript_url
                
            except (LLMConfigurationError, LLMRateLimitError) as error:
                provider_available = False
                logger.warning("Summary pipeline paused until the next scan. %s", error)
            except (LLMProviderError, InvalidModelOutputError) as error:
                logger.warning("Summary failed for %s. %s", transcript.symbol, error)
            except (httpx.HTTPError, PyPdfError, ValueError, OSError) as error:
                logger.warning("Transcript processing failed for %s (%s)", transcript.symbol, type(error).__name__)

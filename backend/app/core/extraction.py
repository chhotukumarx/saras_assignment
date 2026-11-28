import asyncio
import hashlib
from pathlib import Path

import httpx
from pypdf import PdfReader

from app.models.transcript import Transcript

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
extract_lock = asyncio.Lock()


def text_path(transcript: Transcript) -> Path:
    url_key = hashlib.sha256(transcript.transcript_url.encode()).hexdigest()[:16]
    return DATA_DIR / transcript.id / url_key / "transcript.txt"


def extract_text(pdf_path: Path) -> str:
    reader = PdfReader(pdf_path)
    pages = [(page.extract_text(extraction_mode="layout") or "").strip() for page in reader.pages]
    text = "\n\n".join(page for page in pages if page)
    if not text:
        raise ValueError("The PDF has no extractable text. It may need OCR.")
    return text


async def download_and_extract(client: httpx.AsyncClient, transcript: Transcript) -> Path:
    output = text_path(transcript)
    async with extract_lock:
        if output.is_file():
            return output

        pdf_path = output.with_suffix(".pdf")
        if not pdf_path.is_file():
            response = await client.get(transcript.transcript_url)
            response.raise_for_status()
            if not response.content.startswith(b"%PDF-"):
                raise ValueError("The attachment did not return a PDF.")
            pdf_path.parent.mkdir(parents=True, exist_ok=True)
            pdf_path.write_bytes(response.content)

        text = await asyncio.to_thread(extract_text, pdf_path)
        temporary = output.with_suffix(".tmp")
        temporary.write_text(text, encoding="utf-8")
        temporary.replace(output)
        return output

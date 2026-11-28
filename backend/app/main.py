import asyncio
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from app.api.extract import router as extract_router
from app.api.ingest import router as ingest_router
from app.api.summarize import router as summarize_router
from app.core.config import NSE_FILINGS_PAGE
from app.core.monitor import poll_forever, state
from app.core.pipeline import process_filings


@asynccontextmanager
async def lifespan(_: FastAPI):
    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": NSE_FILINGS_PAGE,
    }
    async with httpx.AsyncClient(
        headers=headers,
        timeout=httpx.Timeout(20.0, connect=10.0),
        follow_redirects=True,
    ) as client:
        state.client = client
        poll_task = asyncio.create_task(poll_forever(), name="exchange-announcement-poller")
        pipeline_task = asyncio.create_task(process_filings(client), name="transcript-pipeline")
        try:
            yield
        finally:
            poll_task.cancel()
            pipeline_task.cancel()
            try:
                await asyncio.gather(poll_task, pipeline_task, return_exceptions=True)
            finally:
                state.client = None


app = FastAPI(
    title="Indian Concall Transcript Monitor",
    description="Latest transcript disclosures for six NSE/BSE-listed companies.",
    version="1.0.0",
    lifespan=lifespan,
)
app.include_router(ingest_router)
app.include_router(extract_router)
app.include_router(summarize_router)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", reload=True)

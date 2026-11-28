## How to Run
PATH ../saras_assignment/backend

with uv
```
uv venv
```

```
uv pip install -r requirements.txt
```

```
uv run uvicorn app.main:app --reload
```

without uv
```
python3 -m venv .venv
```

```
pip install -r requirements.txt
```

```
uvicorn app.main:app --reload
```

## Concall transcript API

The service seeds the latest Q2 FY27 transcript links for HDFC Bank, Maruti
Suzuki, Sun Pharma, Infosys, Reliance Industries, and Hindustan Unilever. On
startup it immediately checks NSE and BSE announcements, then polls every five
minutes. Exchange request failures are reported in `/api/health`; the seeded
transcript details remain available while an exchange is unavailable. A 403
or 429 puts that exchange feed on cooldown to avoid repeatedly hitting a
blocked or rate-limited endpoint.

HTTP and WebSocket endpoints are registered through the `APIRouter` in
`app/api/ingest.py`. Exchange polling and transcript state are in
`app/core/monitor.py`; company and polling settings are in `app/core/config.py`.

- `GET /api/companies` returns the six companies and each company's latest known transcript.
- `GET /api/transcripts` returns the transcript records. Add `?since=<ISO-8601 timestamp>` to fetch records discovered after that time.
- `POST /api/refresh` runs an on-demand NSE/BSE scan.
- `GET /api/health` reports the last scan and source errors.
- `WS /ws` sends a company snapshot on connect and streams new transcript records.
- `GET /docs` opens the interactive API documentation.

The monitor uses NSE's corporate-announcements endpoint and BSE's announcement
feed, filters for concall transcript notices with PDF attachments, and checks
again at a respectful interval. Set `POLL_INTERVAL_SECONDS` to adjust the
five-minute default; values below one minute are rejected.

## Extract transcript text

The watcher downloads and extracts exchange transcripts during a scan. To try
the same flow manually, get a transcript ID from `GET /api/transcripts` and
call `POST /api/transcripts/{id}/extract`. Read the result with
`GET /api/transcripts/{id}/text`.

The backend keeps the PDF and UTF-8 text under `backend/data/` and reuses them
on repeated requests. pypdf reads the embedded text in layout mode. Scanned
PDFs without a text layer need OCR.

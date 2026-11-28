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

## Summarize a transcript

The summary endpoint calls an OpenAI-compatible chat completions API. Copy
`.env.example` as a reference and export the settings in the shell where the
backend will run. Replace the example URL, key, and model with values from your
provider; do not commit real credentials.

```sh
cd backend
export LLM_BASE_URL="https://your-provider.example/v1"
export LLM_API_KEY="your-provider-api-key"
export LLM_MODEL="your-model-name"
uv run uvicorn app.main:app --reload
```

To try the endpoint on one transcript, use a second terminal:

1. List known transcripts and copy an `id`:

   ```sh
   curl http://127.0.0.1:8000/api/transcripts
   ```

2. Extract its text (replace `TRANSCRIPT_ID` with the copied id):

   ```sh
   curl -X POST http://127.0.0.1:8000/api/transcripts/TRANSCRIPT_ID/extract
   ```

3. Generate or retrieve its structured summary:

   ```sh
   curl -X POST http://127.0.0.1:8000/api/transcripts/TRANSCRIPT_ID/summary
   ```

The JSON response includes filing metadata, a 3–5 point TL;DR, management
commentary, outlook, segment performance, metrics, analyst Q&A, and risks.
The validated JSON and readable Markdown are saved next to the extracted text
as `summary.json` and `summary.md`. Repeating the request for unchanged text
reuses the saved summary.

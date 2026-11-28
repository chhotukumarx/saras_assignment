# Problem Statement
Listed Indian companies hold quarterly earnings conference calls ("concalls") with analysts and investors. The transcripts of these calls are filed as disclosures on the NSE and BSE websites — usually as PDF attachments, tagged with an XBRL filing that carries the metadata (company, scrip code, event type, date). 
These transcripts are packed with qualitative signals — management guidance, order books, margins, expansion plans, analyst concerns — but it's all buried in unstructured PDFs that no one has time to read at scale.

build a real-time pipeline that automatically finds these transcripts the moment they are filed, extracts them, turns them into a faithful, structured AI summary, and streams that summary out to any service that wants it. 


```
[ 1. WATCH & INGEST ] → [ 2. EXTRACT ] → [ 3. SUMMARIZE ] → [ 4. SERVE & STREAM ]
```
## Run locally

In one terminal, from the repository root:

```sh
cd backend
uv run uvicorn app.main:app --reload --env-file .env
```

Copy `backend/.env.example` to `backend/.env` if needed and configure your
provider's OpenAI-compatible base URL, key, and model before starting.

In a second terminal:

```sh
cd frontend
npm ci
npm run dev
```

Open http://localhost:5173 and choose a filing to read its summary.
Use **Generate summary** to run extraction and summarization manually.
Opening an existing summary reads the saved result. **Transcript text** and
**Summary JSON** open their FastAPI endpoints in a new tab. If the text is not
available yet, generate a summary to run extraction first. Set
`VITE_BACKEND_URL` in `frontend/.env.local` to use a different backend origin.

The summarizer processes all transcript text in chunks of up to 8,000
characters and merges at most four summaries per request. It prompts for
concise output, validates JSON, and retries a truncated response once with a
larger token budget.

### Automatic updates

FastAPI starts the exchange watcher and a background worker. After each scan,
the worker downloads and extracts known filings and generates missing summaries.
It reuses saved results and retries unfinished filings on a later scan. Configure
the backend's `LLM_*` settings to enable automatic summaries.

Connect to `ws://localhost:8000/ws` to receive a `snapshot` when joining,
`transcript.new` when a filing is detected or updated, and `summary.ready`
with the transcript ID and saved summary. The Vue app subscribes automatically
and refreshes current data after reconnecting. The REST endpoints remain
available for manual use.

### Free-tier LLM quotas

The worker processes transcripts and their chunks sequentially. Groq requests
start at least 12 seconds apart by default. Set
`LLM_REQUEST_INTERVAL_SECONDS` to adjust the interval for your model's quota.
For a short HTTP 429 cooldown, the backend waits for `Retry-After` and retries,
up to three total attempts. Longer cooldowns defer the job to a later watcher
scan, and manual requests receive a 429 with a `Retry-After` header.

Validated chunk and merge results are saved under `summary-progress/` next to
the extracted text. A subsequent run reuses them when the prompt, model, and
provider match. This also preserves progress when a daily quota runs out.

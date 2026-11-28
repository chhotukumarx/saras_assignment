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

Open http://localhost:5173. Choose a filing and select **Generate summary**.
This extracts the transcript if needed, then requests and saves a summary.
Opening an existing summary reads the saved result. **Transcript text** and
**Summary JSON** open their FastAPI endpoints in a new tab. If the text is not
available yet, generate a summary to run extraction first. Set
`VITE_BACKEND_URL` in `frontend/.env.local` to use a different backend origin.

The summarizer processes all transcript text in chunks of up to 8,000
characters and merges at most four summaries per request. It prompts for
concise output, validates JSON, and retries a truncated response once with a
larger token budget.

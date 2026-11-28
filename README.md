# Saras earnings-call transcript monitor

This project watches NSE and BSE company announcements, extracts earnings-call
transcripts, creates evidence-grounded summaries, and streams filing and summary
updates to a Vue UI over WebSockets.

## Run the whole application

### Prerequisites

- Linux with Bash, `setsid`, and `curl`
- Python 3.14+ and `uv`, the Python package manager (see [installation
  instructions](https://docs.astral.sh/uv/getting-started/installation/))
- Node.js supported by Vite 8 and npm
- Network access to the exchanges; an LLM provider is only needed to generate
  new summaries
- Ports 8000 and 5173 available (or set alternate ports below)

Clone the repository and start the application:

```sh
git clone https://github.com/chhotukumarx/saras_assignment.git
cd saras_assignment
bash start.sh
```

On first run, `start.sh` installs backend dependencies from `backend/uv.lock`
and frontend dependencies from `frontend/package-lock.json`. It creates an
empty, Git-ignored `backend/.env` if one does not exist, then starts FastAPI
(including the watcher, pipeline, and WebSocket endpoint) and Vite. The app can
start without an LLM key, but summary generation requires provider settings.
To configure them, copy the example and edit it locally:

```sh
cp backend/.env.example backend/.env
```

Set the following values in `backend/.env`:

```dotenv
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_API_KEY=your-provider-key
LLM_MODEL=your-provider-model
```

The key is ignored by Git and must not be added to logs, screenshots, or commits.
The provider URL and model must be compatible with OpenAI chat completions. For
Groq, requests are sequential and default to a 12-second interval; optionally
set `LLM_REQUEST_INTERVAL_SECONDS` to adjust pacing for the account/model.

After startup, the watcher begins polling for filings automatically. The
pipeline then ingests matching transcripts, extracts their PDF text, and
generates and publishes AI summaries without a manual trigger (once the LLM
settings above are configured). On a free-tier provider, a long transcript can
require many sequential requests, so allow several minutes for its summary to
appear. Provider quotas or cooldowns can extend that wait; completed chunks are
checkpointed so a later retry can continue without starting over.

If dependencies are already installed, the same command is safe to rerun:

Run this command after updating .env
```sh
bash start.sh
```

The script waits for the API and UI to respond and prints the UI URL. Press
**Ctrl+C** to stop both processes. Startup errors and unexpected child-process
exits clean up the other service as well. If the defaults are occupied, choose
ports:

```sh
BACKEND_PORT=8001 FRONTEND_PORT=5174 bash start.sh
```

Then open the printed UI URL. API docs are at `/docs` on the backend, and the
WebSocket endpoint is `/ws`. `VITE_BACKEND_URL` can override the frontend proxy
target when the backend is hosted elsewhere.

## Pipeline

1. **Watch and ingest:** At startup the monitor scans announcements for HDFC
   Bank, Maruti Suzuki, Sun Pharma, Infosys, Reliance Industries, and Hindustan
   Unilever, then polls on `POLL_INTERVAL_SECONDS` (300 seconds by default).
   Records currently live in process memory; six known Q2 FY27 transcript
   filings are seeded so the app remains useful if an exchange is unavailable.
2. **Extract:** The pipeline downloads the original filing PDF and uses pypdf
   layout extraction. PDF, UTF-8 transcript, and outputs are stored under
   ignored `backend/data/`, keyed by transcript ID and source-URL hash. Existing
   downloads and extracted text are reused. Scanned PDFs without a text layer
   need OCR, which is not currently implemented.
3. **Summarize:** Transcript text is split into sequential chunks (up to 8,000
   characters, with boundary overlap). Each chunk is summarized in its own LLM
   request; summaries are reduced in batches of at most four until one remains.
   Requests are paced to respect free-tier quotas. Short rate limits honor
   `Retry-After`; longer cooldowns pause work until a later scan or caller retry.
4. **Checkpoint and save:** Validated chunk and merge results are checkpointed
   beside the extracted text. A failed merge can be retried without repeating
   completed chunks. The final validated response is written as `summary.json`
   and `summary.md`. A summary is reused when its extracted-text hash matches.
5. **Serve and stream:** REST endpoints provide companies, transcripts, health,
   extracted text, and saved/generated summaries. `/ws` sends a `snapshot`,
   `transcript.new` for new or updated filings, and `summary.ready` after a
   summary is saved. The Vue UI subscribes to the WebSocket and refreshes the
   displayed filing when relevant events arrive.

Useful endpoints:

- `GET /api/companies`
- `GET /api/transcripts` (optional `?since=<ISO-8601 timestamp>`)
- `POST /api/refresh`
- `GET /api/health`
- `POST /api/transcripts/{id}/extract`
- `GET /api/transcripts/{id}/text`
- `POST /api/transcripts/{id}/summary`
- `GET /api/transcripts/{id}/summary`
- `WS /ws`

## Summary schema

The output is strict Pydantic-validated JSON, with extra fields rejected:

- `metadata` is an object containing company, ticker, scrip code, quarter, call
  date, and source URL; unavailable metadata is an empty string.
- `tldr` is a list of 3–5 strings.
- Commentary, outlook, segment performance, and risks are string lists; an
  unsupported topic is an empty list.
- `key_metrics` is a list of objects (`name`, `value`, optional `period` and
  `speaker`) instead of unstructured number strings, preserving units and
  attribution.
- `analyst_qa` is a list of objects (`analyst`, `question`, `answer`) so the
  exchange and response stay together; unknown analyst attribution is empty.

Compared with a flatter assignment-example shape, this uses nested metadata and
typed metric/Q&A records to retain filing provenance, periods, units, and
speaker attribution. Required keys and types are not relaxed to accommodate
missing model output; only topic lists and optional attribution may be empty.
The Markdown file is rendered from the validated JSON so the two formats remain
consistent.

## Q2 FY27 sample bundles

This workspace's local cache contains the real PDF filings, extracted text,
and pipeline outputs for all six seeded Q2 FY27 transcripts. These bundles
reuse those outputs (no additional provider calls) and include JSON, Markdown,
official filing links, source/transcript/output hashes, and review notes. Full
source transcripts are not duplicated into Git; they remain available from the
original filing URLs and, after download, in the ignored local `backend/data/`
cache. The cached transcript text was re-extracted from each cached PDF and
matched byte-for-byte.
Each saved output's transcript hash matches and the JSON validates against the
current Pydantic model.

| Company | Bundle | Review |
| --- | --- | --- |
| HDFC Bank | [Q2 FY27 sample](frontend/src/samples/hdfc-bank-q2-fy27/README.md) | Spot-checked figures, margin outlook, and Q&A against source text. |
| Maruti Suzuki | [Q2 FY27 sample](frontend/src/samples/maruti-suzuki-q2-fy27/README.md) | Figures and guidance checked; one generated Q&A item is a synthesized paraphrase, noted in bundle. |
| Sun Pharma | [Q2 FY27 sample](frontend/src/samples/sun-pharma-q2-fy27/README.md) | Key financial figures checked; generated Q&A/guidance attribution has a noted limitation. |

The UI's **Sample summaries** navigation item loads these saved JSON files from
the frontend bundle; browsing them does not call the backend or an LLM.

### Latest-quarter summary audit across the six configured companies

As of 28 November 2026, the latest quarter in the local filing catalog is Q2
FY27 (Q3 FY27 had not ended). All six have a cached Q2 FY27 PDF, text, and
schema-valid summary whose source URL and text hash match. “Verified” below
means the listed material claim spot-checks passed; it is not a guarantee that
every generated sentence is error-free.

| Company | Q2 FY27 artifacts | Content spot-check |
| --- | --- | --- |
| HDFC Bank | Present | Verified spot-checks: deposits 18.8%, CASA 10.8%, GNPA 1.11%, PAT Rs 19.5 billion, Q3 margin outlook, and transcript Q&A. |
| Maruti Suzuki | Present | Partial: volume/sales figures and H2 domestic/export outlook match; first Q&A is a synthesized question/answer, not clearly a verbatim analyst exchange. |
| Sun Pharma | Present | Partial: sales, gross margin, EBITDA, and net profit figures match; 6–7% R&D guidance is introduced in an analyst question, and saved summary attribution is incomplete. |
| Infosys | Present | Partial: revenue, margin, free cash flow, and formal growth guidance match; saved Q&A has questionable speaker attribution and requires review. |
| Reliance Industries | Present | Not verified: saved summary says online grocery B2C growth was 42%; the transcript says 46%. |
| Hindustan Unilever | Present | Not verified: summary metadata says Q2 FY27 while metric period labels say Q3 2026; period conventions are inconsistent. |

These are real cached AI outputs, not manually rewritten or invented
summaries. The gaps are intentionally reported rather than silently editing
pipeline output and presenting it as model-generated truth. In particular,
“artifacts present” does not imply full semantic verification. Sample folders
include the generated JSON, Markdown, filing metadata, source URL, and
provenance hashes. Full third-party transcript PDFs/text remain in the
Git-ignored `backend/data/` cache when downloaded, and are linked to their
original filings instead of being redistributed in the repository.

## Known limitations

- NSE/BSE endpoints can time out, return 403/429, or change formats. Failures
  appear in `/api/health`; exchange cooldowns avoid repeated requests.
- LLM free tiers have model- and account-specific RPM/TPM limits. Long
  transcripts require multiple sequential calls and can take several minutes;
  a rate limit may defer a job.
- Scanned/image-only PDFs are not OCR-processed.
- Transcript state and scan completion tracking are in memory. Saved files and
  summary checkpoints persist locally, but this is not a multi-worker durable
  queue or shared database.
- Summaries are model-generated. Schema validation checks shape and types, not
  factual correctness; spot-check claims against the source before relying on
  them for investment decisions.

## What I’d do with more time

- Add OCR and stronger PDF text-quality detection.
- Add persistent filing state, retries, and per-stage observability.
- Improve source-grounded citations and automated claim-to-transcript checks.
- Add a curated evaluation set for figures, periods, speaker attribution, and
  analyst Q&A, then compare models using quota-aware runs.
- Expand the summary-quality audit to all claims and expose review status in the
  UI.

## Tests

```sh
cd backend
.venv/bin/python -m unittest discover -s tests -v
cd ../frontend
npm run build
```

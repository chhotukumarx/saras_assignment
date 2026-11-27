# Problem Statement
Listed Indian companies hold quarterly earnings conference calls ("concalls") with analysts and investors. The transcripts of these calls are filed as disclosures on the NSE and BSE websites — usually as PDF attachments, tagged with an XBRL filing that carries the metadata (company, scrip code, event type, date). 
These transcripts are packed with qualitative signals — management guidance, order books, margins, expansion plans, analyst concerns — but it's all buried in unstructured PDFs that no one has time to read at scale.

build a real-time pipeline that automatically finds these transcripts the moment they are filed, extracts them, turns them into a faithful, structured AI summary, and streams that summary out to any service that wants it. 


```
[ 1. WATCH & INGEST ] → [ 2. EXTRACT ] → [ 3. SUMMARIZE ] → [ 4. SERVE & STREAM ]
```
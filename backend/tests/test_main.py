import asyncio
import unittest
from datetime import date, timedelta

import httpx

from app.core.config import COMPANIES
from app.core.monitor import _announcement_to_transcript, _scan_exchange, state
from app.main import app


class TranscriptApiTests(unittest.TestCase):
    def test_seeded_company_and_transcript_endpoints(self) -> None:
        async def request_endpoints() -> tuple[httpx.Response, httpx.Response]:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as client:
                companies = await client.get("/api/companies")
                transcripts = await client.get("/api/transcripts")
                return companies, transcripts

        companies_response, transcripts_response = asyncio.run(request_endpoints())
        self.assertEqual(companies_response.status_code, 200)
        companies = companies_response.json()
        self.assertEqual(companies["count"], 6)
        self.assertEqual(
            {company["symbol"] for company in companies["companies"]},
            {"HDFCBANK", "MARUTI", "SUNPHARMA", "INFY", "RELIANCE", "HINDUNILVR"},
        )
        self.assertTrue(
            all(
                company["latest_transcript"]["quarter"] == "Q2 FY27"
                for company in companies["companies"]
            )
        )
        self.assertEqual(transcripts_response.status_code, 200)
        self.assertEqual(transcripts_response.json()["count"], 6)

    def test_since_filter_excludes_older_seeded_transcripts(self) -> None:
        async def request_updates() -> httpx.Response:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as client:
                return await client.get("/api/transcripts?since=2030-01-01T00:00:00Z")

        response = asyncio.run(request_updates())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 0)

    def test_nse_announcement_is_normalized(self) -> None:
        company = next(item for item in COMPANIES if item["symbol"] == "INFY")
        transcript = _announcement_to_transcript(
            company,
            {
                "symbol": "INFY",
                "desc": "Transcript of Q3 FY27 Earnings Call",
                "attchmntFile": "/corporate/infy.pdf",
                "an_dt": "27-Nov-2026 10:30:00",
            },
            "NSE",
        )
        self.assertIsNotNone(transcript)
        assert transcript is not None
        self.assertEqual(transcript.quarter, "Q3 FY27")
        self.assertEqual(transcript.quarter_ended, "2026-12-31")
        self.assertEqual(
            transcript.transcript_url,
            "https://nsearchives.nseindia.com/corporate/infy.pdf",
        )

    def test_bse_403_is_reported_and_put_on_cooldown(self) -> None:
        request_count = 0

        def forbidden_response(request: httpx.Request) -> httpx.Response:
            nonlocal request_count
            request_count += 1
            return httpx.Response(403, request=request)

        async def scan_twice(client: httpx.AsyncClient) -> None:
            async with client:
                company = COMPANIES[0]
                start_date = date.today() - timedelta(days=1)
                end_date = date.today()
                await _scan_exchange(client, "BSE", company, start_date, end_date)
                await _scan_exchange(client, "BSE", company, start_date, end_date)

        was_warmed = state.bse_warmed
        prior_cooldown = state.source_retry_after.pop("BSE", None)
        previous_error = state.source_errors["BSE"]
        previous_request_time = state.last_request_at.pop("api.bseindia.com", None)
        state.bse_warmed = True
        client = httpx.AsyncClient(transport=httpx.MockTransport(forbidden_response))
        try:
            asyncio.run(scan_twice(client))
            self.assertEqual(request_count, 1)
            self.assertIsNotNone(state.source_retry_after.get("BSE"))
            self.assertIn("403", state.source_errors["BSE"] or "")
        finally:
            state.bse_warmed = was_warmed
            state.source_errors["BSE"] = previous_error
            state.last_request_at.pop("api.bseindia.com", None)
            if previous_request_time is not None:
                state.last_request_at["api.bseindia.com"] = previous_request_time
            if prior_cooldown is not None:
                state.source_retry_after["BSE"] = prior_cooldown
            else:
                state.source_retry_after.pop("BSE", None)


if __name__ == "__main__":
    unittest.main()

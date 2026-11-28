import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.core.monitor import state
from app.main import app
from app.models.summary import TranscriptSummary


class PipelineTests(unittest.TestCase):
    def test_watcher_processes_filing_and_streams_saved_summary(self) -> None:
        transcript = next(iter(state.transcripts.values()))
        summary = TranscriptSummary(
            metadata={"company": transcript.company},
            tldr=["Example one", "Example two", "Example three"],
            management_commentary=[],
            guidance_outlook=[],
            segment_performance=[],
            key_metrics=[],
            analyst_qa=[],
            risks=[],
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "transcript.txt"

            async def extract(_client, _transcript):
                path.write_text("Transcript source text.", encoding="utf-8")
                return path

            provider = AsyncMock(return_value=summary)
            with (
                patch.object(state, "transcripts", {}),
                patch.object(state, "scan_finished", asyncio.Event()),
                patch.object(state, "last_checked_at", transcript.discovered_at),
                patch.dict("os.environ", {}, clear=True),
                patch("app.core.monitor._scan_exchange", new_callable=AsyncMock) as scan,
                patch("app.core.pipeline.download_and_extract", side_effect=extract),
                patch("app.core.pipeline.summarize_transcript", provider),
                patch("app.api.summarize.text_path", return_value=path),
                patch("app.main.poll_forever", new_callable=AsyncMock),
                TestClient(app) as client,
                client.websocket_connect("/ws") as socket,
            ):
                scan.return_value = [transcript]
                self.assertEqual(socket.receive_json()["type"], "snapshot")
                self.assertEqual(client.post("/api/refresh").status_code, 200)
                self.assertEqual(socket.receive_json()["type"], "transcript.new")
                event = socket.receive_json()
                self.assertEqual(event["type"], "summary.ready")
                self.assertEqual(event["data"]["transcript_id"], transcript.id)
                url = f"/api/transcripts/{transcript.id}/summary"
                self.assertEqual(client.get(url).json(), event["data"]["summary"])
                self.assertEqual(client.post(url).status_code, 200)
                provider.assert_awaited_once()

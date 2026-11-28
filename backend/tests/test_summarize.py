import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from httpx import AsyncClient as RealAsyncClient

from app.core.monitor import state
from app.core.summarization import chunk_transcript
from app.main import app
from app.models.summary import SummaryContent


def valid_model_summary() -> dict[str, object]:
    return {
        "tldr": ["Revenue increased.", "Margins were stable.", "Management expects growth."],
        "management_commentary": ["Revenue increased during the quarter."],
        "guidance_outlook": ["Management expects growth."],
        "segment_performance": [],
        "key_metrics": [{"name": "Revenue", "value": "INR 10 crore", "period": "Q2 FY27"}],
        "analyst_qa": [{"analyst": "Analyst A", "question": "Margins?", "answer": "Stable."}],
        "risks": [],
    }


class TranscriptSummaryApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.transcript = next(iter(state.transcripts.values()))
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.text_file = Path(self.directory.name) / "transcript.txt"
        self.patch_text_path = patch(
            "app.api.summarize.text_path", return_value=self.text_file
        )
        self.patch_text_path.start()
        self.addCleanup(self.patch_text_path.stop)

    def request_summary(self, transcript_id: str | None = None, method: str = "POST") -> httpx.Response:
        requested_id = transcript_id or self.transcript.id

        async def send_request() -> httpx.Response:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as client:
                return await client.request(method, f"/api/transcripts/{requested_id}/summary")

        return asyncio.run(send_request())

    def test_summary_endpoint_saves_and_reuses_mocked_provider_response(self) -> None:
        self.text_file.write_text("Transcript paragraph.", encoding="utf-8")
        self.assertEqual(self.request_summary(method="GET").status_code, 404)
        response_count = 0

        def provider_response(request: httpx.Request) -> httpx.Response:
            nonlocal response_count
            response_count += 1
            self.assertEqual(request.url.path, "/v1/chat/completions")
            body = json.loads(request.content)
            self.assertEqual(body["response_format"], {"type": "json_object"})
            self.assertIn("JSON Schema:", body["messages"][0]["content"])
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {"content": json.dumps(valid_model_summary())},
                            "finish_reason": "stop",
                        }
                    ]
                },
                request=request,
            )

        def provider_client(**kwargs: object) -> RealAsyncClient:
            return RealAsyncClient(
                transport=httpx.MockTransport(provider_response),
                **kwargs,
            )

        settings = {
            "LLM_BASE_URL": "https://provider.example/v1",
            "LLM_API_KEY": "test-key",
            "LLM_MODEL": "test-model",
        }
        with (
            patch.dict("os.environ", settings),
            patch("app.core.summarization.AsyncClient", side_effect=provider_client),
        ):
            first_response = self.request_summary()
            second_response = self.request_summary()

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 200)
        self.assertEqual(first_response.json(), second_response.json())
        self.assertEqual(first_response.json()["metadata"]["ticker"], self.transcript.symbol)
        self.assertEqual(response_count, 1)
        self.assertEqual(self.request_summary(method="GET").json(), first_response.json())
        self.assertTrue((self.text_file.parent / "summary.json").is_file())
        markdown = (self.text_file.parent / "summary.md").read_text(encoding="utf-8")
        self.assertIn("## TL;DR", markdown)
        self.assertIn("Revenue increased.", markdown)
        (self.text_file.parent / "summary.md").unlink()
        self.assertEqual(self.request_summary().status_code, 200)
        self.assertTrue((self.text_file.parent / "summary.md").is_file())

    def test_summary_requires_extracted_text(self) -> None:
        response = self.request_summary()
        self.assertEqual(response.status_code, 404)
        self.assertIn("extract endpoint first", response.json()["detail"])

    def test_summary_requires_a_known_transcript(self) -> None:
        response = self.request_summary("unknown-transcript-id")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Transcript not found")

    def test_invalid_model_output_returns_provider_error(self) -> None:
        self.text_file.write_text("Transcript paragraph.", encoding="utf-8")

        def provider_response(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "not valid JSON"}}]},
                request=request,
            )

        def provider_client(**kwargs: object) -> RealAsyncClient:
            return RealAsyncClient(
                transport=httpx.MockTransport(provider_response),
                **kwargs,
            )

        settings = {
            "LLM_BASE_URL": "https://provider.example/v1",
            "LLM_API_KEY": "test-secret-key",
            "LLM_MODEL": "test-model",
        }
        with self.assertLogs("app.core.summarization", level="WARNING") as captured:
            with (
                patch.dict("os.environ", settings),
                patch("app.core.summarization.AsyncClient", side_effect=provider_client),
            ):
                response = self.request_summary()

        self.assertEqual(response.status_code, 502)
        self.assertIn("valid JSON", response.json()["detail"])
        self.assertIn("chunk[1/1]", response.json()["detail"])
        logs = "\n".join(captured.output)
        self.assertIn("stage=chunk[1/1]", logs)
        self.assertIn("json_parse_error", logs)
        self.assertNotIn("not valid JSON", logs)
        self.assertNotIn("test-secret-key", logs)

    def test_missing_llm_configuration_returns_service_unavailable(self) -> None:
        self.text_file.write_text("Transcript paragraph.", encoding="utf-8")
        with (
            patch.dict("os.environ", {}, clear=True),
        ):
            response = self.request_summary()

        self.assertEqual(response.status_code, 503)
        self.assertIn("LLM_BASE_URL", response.json()["detail"])

    def test_provider_rate_limit_returns_too_many_requests(self) -> None:
        self.text_file.write_text("Transcript paragraph.", encoding="utf-8")

        def provider_response(request: httpx.Request) -> httpx.Response:
            return httpx.Response(429, request=request)

        def provider_client(**kwargs: object) -> RealAsyncClient:
            return RealAsyncClient(
                transport=httpx.MockTransport(provider_response),
                **kwargs,
            )

        settings = {
            "LLM_BASE_URL": "https://provider.example/v1",
            "LLM_API_KEY": "test-key",
            "LLM_MODEL": "test-model",
        }
        with (
            patch.dict("os.environ", settings),
            patch("app.core.summarization.AsyncClient", side_effect=provider_client),
        ):
            response = self.request_summary()

        self.assertEqual(response.status_code, 429)
        self.assertIn("rate limited", response.json()["detail"])

    def test_provider_http_error_exposes_only_status_and_stage(self) -> None:
        self.text_file.write_text("Transcript paragraph.", encoding="utf-8")

        def provider_response(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                400,
                json={"error": {"message": "provider-private error detail"}},
                request=request,
            )

        def provider_client(**kwargs: object) -> RealAsyncClient:
            return RealAsyncClient(
                transport=httpx.MockTransport(provider_response),
                **kwargs,
            )

        settings = {
            "LLM_BASE_URL": "https://provider.example/v1",
            "LLM_API_KEY": "test-secret-key",
            "LLM_MODEL": "test-model",
        }
        with (
            patch.dict("os.environ", settings),
            patch("app.core.summarization.AsyncClient", side_effect=provider_client),
        ):
            response = self.request_summary()

        self.assertEqual(response.status_code, 502)
        detail = response.json()["detail"]
        self.assertIn("HTTP 400", detail)
        self.assertIn("chunk[1/1]", detail)
        self.assertNotIn("provider-private", detail)
        self.assertNotIn("test-secret-key", detail)

    def test_groq_json_validate_failed_merge_retries_without_json_mode(self) -> None:
        self.text_file.write_text(
            "Management discussed current performance. " * 170
            + "\n\n"
            + "Analysts asked about margin performance. " * 170,
            encoding="utf-8",
        )
        requests = []

        def provider_response(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            prompt = body["messages"][1]["content"]
            has_json_mode = "response_format" in body
            requests.append((prompt, has_json_mode))
            if prompt.startswith("Summarize transcript chunk"):
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {
                                "message": {"content": json.dumps(valid_model_summary())},
                                "finish_reason": "stop",
                            }
                        ]
                    },
                    request=request,
                )
            if has_json_mode:
                return httpx.Response(
                    400,
                    json={
                        "error": {
                            "code": "json_validate_failed",
                            "message": "provider-private validation detail",
                        }
                    },
                    request=request,
                )
            self.assertIn("raw JSON", prompt)
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {"content": json.dumps(valid_model_summary())},
                            "finish_reason": "stop",
                        }
                    ]
                },
                request=request,
            )

        def groq_client(**kwargs: object) -> RealAsyncClient:
            return RealAsyncClient(
                transport=httpx.MockTransport(provider_response),
                **kwargs,
            )

        settings = {
            "LLM_BASE_URL": "https://api.groq.com/openai/v1",
            "LLM_API_KEY": "test-secret-key",
            "LLM_MODEL": "test-groq-model",
            "LLM_REQUEST_INTERVAL_SECONDS": "0",
        }
        with (
            patch.dict("os.environ", settings),
            patch("app.core.summarization.AsyncClient", side_effect=groq_client),
            patch("app.core.summarization.next_provider_request", 0),
        ):
            response = self.request_summary()

        self.assertEqual(response.status_code, 200)
        chunk_requests = [
            prompt for prompt, _ in requests
            if prompt.startswith("Summarize transcript chunk")
        ]
        self.assertEqual(len(chunk_requests), 2)
        merge_requests = [
            json_mode for prompt, json_mode in requests
            if prompt.startswith(("Merge the following", "Retry this merge"))
        ]
        self.assertEqual(merge_requests, [True, False])
        request_order = []
        for prompt, _ in requests:
            if prompt.startswith("Summarize transcript chunk 1 of 2."):
                request_order.append("chunk-1")
            elif prompt.startswith("Summarize transcript chunk 2 of 2."):
                request_order.append("chunk-2")
            elif prompt.startswith("Merge the following"):
                request_order.append("merge-json")
            elif prompt.startswith("Retry this merge"):
                request_order.append("merge-raw")
        self.assertEqual(
            request_order,
            ["chunk-1", "chunk-2", "merge-json", "merge-raw"],
        )

    def test_groq_unrelated_merge_400_is_actionable_without_retry(self) -> None:
        self.text_file.write_text(
            "Management discussed current performance. " * 170
            + "\n\n"
            + "Analysts asked about margin performance. " * 170,
            encoding="utf-8",
        )
        chunk_requests = 0
        merge_requests = 0

        def provider_response(request: httpx.Request) -> httpx.Response:
            nonlocal chunk_requests, merge_requests
            body = json.loads(request.content)
            prompt = body["messages"][1]["content"]
            if prompt.startswith("Summarize transcript chunk"):
                chunk_requests += 1
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {
                                "message": {"content": json.dumps(valid_model_summary())},
                                "finish_reason": "stop",
                            }
                        ]
                    },
                    request=request,
                )
            merge_requests += 1
            return httpx.Response(
                400,
                json={
                    "error": {
                        "code": "model_not_found",
                        "message": "provider-private error detail",
                    }
                },
                request=request,
            )

        def groq_client(**kwargs: object) -> RealAsyncClient:
            return RealAsyncClient(
                transport=httpx.MockTransport(provider_response),
                **kwargs,
            )

        settings = {
            "LLM_BASE_URL": "https://api.groq.com/openai/v1",
            "LLM_API_KEY": "test-secret-key",
            "LLM_MODEL": "test-groq-model",
            "LLM_REQUEST_INTERVAL_SECONDS": "0",
        }
        with (
            patch.dict("os.environ", settings),
            patch("app.core.summarization.AsyncClient", side_effect=groq_client),
            patch("app.core.summarization.next_provider_request", 0),
        ):
            response = self.request_summary()

        self.assertEqual(response.status_code, 502)
        detail = response.json()["detail"]
        self.assertIn("LLM_MODEL", detail)
        self.assertIn("HTTP 400", detail)
        self.assertNotIn("provider-private", detail)
        self.assertNotIn("test-secret-key", detail)
        self.assertEqual(chunk_requests, 2)
        self.assertEqual(merge_requests, 1)

    def test_failed_groq_merge_retry_reuses_chunk_checkpoints(self) -> None:
        self.text_file.write_text(
            "Management discussed current performance. " * 170
            + "\n\n"
            + "Analysts asked about margin performance. " * 170,
            encoding="utf-8",
        )
        chunk_requests = 0
        json_mode_merges = 0
        raw_merges = 0

        def provider_response(request: httpx.Request) -> httpx.Response:
            nonlocal chunk_requests, json_mode_merges, raw_merges
            body = json.loads(request.content)
            prompt = body["messages"][1]["content"]
            if prompt.startswith("Summarize transcript chunk"):
                chunk_requests += 1
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {
                                "message": {"content": json.dumps(valid_model_summary())},
                                "finish_reason": "stop",
                            }
                        ]
                    },
                    request=request,
                )
            if "response_format" in body:
                json_mode_merges += 1
                return httpx.Response(
                    400,
                    json={"error": {"code": "json_validate_failed"}},
                    request=request,
                )
            raw_merges += 1
            if raw_merges == 1:
                return httpx.Response(500, request=request)
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {"content": json.dumps(valid_model_summary())},
                            "finish_reason": "stop",
                        }
                    ]
                },
                request=request,
            )

        def groq_client(**kwargs: object) -> RealAsyncClient:
            return RealAsyncClient(
                transport=httpx.MockTransport(provider_response),
                **kwargs,
            )

        settings = {
            "LLM_BASE_URL": "https://api.groq.com/openai/v1",
            "LLM_API_KEY": "test-secret-key",
            "LLM_MODEL": "test-groq-model",
            "LLM_REQUEST_INTERVAL_SECONDS": "0",
        }
        with (
            patch.dict("os.environ", settings),
            patch("app.core.summarization.AsyncClient", side_effect=groq_client),
            patch("app.core.summarization.next_provider_request", 0),
        ):
            first_response = self.request_summary()
            second_response = self.request_summary()

        self.assertEqual(first_response.status_code, 502)
        self.assertEqual(second_response.status_code, 200)
        self.assertEqual(chunk_requests, 2)
        self.assertEqual(json_mode_merges, 2)
        self.assertEqual(raw_merges, 2)

    def test_truncated_chunk_response_is_logged_as_truncated(self) -> None:
        self.text_file.write_text("Transcript paragraph.", encoding="utf-8")

        token_limits = []

        def provider_response(request: httpx.Request) -> httpx.Response:
            token_limits.append(json.loads(request.content)["max_completion_tokens"])
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {"content": '{"tldr": ['},
                            "finish_reason": "length",
                        }
                    ]
                },
                request=request,
            )

        def provider_client(**kwargs: object) -> RealAsyncClient:
            return RealAsyncClient(
                transport=httpx.MockTransport(provider_response),
                **kwargs,
            )

        settings = {
            "LLM_BASE_URL": "https://provider.example/v1",
            "LLM_API_KEY": "test-secret-key",
            "LLM_MODEL": "test-model",
        }
        with self.assertLogs("app.core.summarization", level="WARNING") as captured:
            with (
                patch.dict("os.environ", settings),
                patch("app.core.summarization.AsyncClient", side_effect=provider_client),
            ):
                response = self.request_summary()

        self.assertEqual(response.status_code, 502)
        self.assertEqual(token_limits, [2_048, 4_096])
        logs = "\n".join(captured.output)
        self.assertIn("stage=chunk[1/1]", logs)
        self.assertIn("truncated_response", logs)
        self.assertNotIn('{"tldr": [', logs)
        self.assertNotIn("test-secret-key", logs)

    def test_truncated_chunk_recovers_on_retry(self) -> None:
        self.text_file.write_text("Transcript paragraph.", encoding="utf-8")

        token_limits = []

        def provider_response(request: httpx.Request) -> httpx.Response:
            token_limits.append(json.loads(request.content)["max_completion_tokens"])
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {"content": '{"tldr": [' if len(token_limits) == 1 else json.dumps(valid_model_summary())},
                            "finish_reason": "length" if len(token_limits) == 1 else "stop",
                        }
                    ]
                },
                request=request,
            )

        def provider_client(**kwargs: object) -> RealAsyncClient:
            return RealAsyncClient(
                transport=httpx.MockTransport(provider_response),
                **kwargs,
            )

        settings = {
            "LLM_BASE_URL": "https://provider.example/v1",
            "LLM_API_KEY": "test-secret-key",
            "LLM_MODEL": "test-model",
        }
        with self.assertLogs("app.core.summarization", level="WARNING") as captured:
            with (
                patch.dict("os.environ", settings),
                patch("app.core.summarization.AsyncClient", side_effect=provider_client),
            ):
                response = self.request_summary()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(token_limits, [2_048, 4_096])

    def test_schema_failure_during_merge_logs_only_paths_and_types(self) -> None:
        self.text_file.write_text(
            "Speaker: " + ("transcript detail " * 1_000),
            encoding="utf-8",
        )

        def provider_response(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            prompt = body["messages"][1]["content"]
            output = (
                {"tldr": []}
                if prompt.startswith("Merge the following")
                else valid_model_summary()
            )
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {"content": json.dumps(output)},
                            "finish_reason": "stop",
                        }
                    ]
                },
                request=request,
            )

        def provider_client(**kwargs: object) -> RealAsyncClient:
            return RealAsyncClient(
                transport=httpx.MockTransport(provider_response),
                **kwargs,
            )

        settings = {
            "LLM_BASE_URL": "https://provider.example/v1",
            "LLM_API_KEY": "test-secret-key",
            "LLM_MODEL": "test-model",
        }
        with self.assertLogs("app.core.summarization", level="WARNING") as captured:
            with (
                patch.dict("os.environ", settings),
                patch("app.core.summarization.AsyncClient", side_effect=provider_client),
            ):
                response = self.request_summary()

        self.assertEqual(response.status_code, 502)
        logs = "\n".join(captured.output)
        self.assertIn("stage=merge", logs)
        self.assertIn("tldr", logs)
        self.assertIn("too_short", logs)
        self.assertNotIn("transcript detail", logs)
        self.assertNotIn("test-secret-key", logs)

    def test_large_transcript_summarizes_chunks_and_merges_them(self) -> None:
        self.text_file.write_text(
            "Management discussed current performance. " * 170
            + "\n\n"
            + "Analysts asked about margin performance. " * 170,
            encoding="utf-8",
        )
        chunk_prompts = []
        merge_seen = False

        def provider_response(request: httpx.Request) -> httpx.Response:
            nonlocal merge_seen
            body = json.loads(request.content)
            prompt = body["messages"][1]["content"]
            if prompt.startswith("Summarize transcript chunk"):
                chunk_prompts.append(prompt)
                source = prompt.split("Transcript chunk:\n", maxsplit=1)[1]
                self.assertLessEqual(len(source), 8_000)
                schema = body["messages"][0]["content"].split("JSON Schema:\n", 1)[1]
                self.assertEqual(set(json.loads(schema)["required"]), set(SummaryContent.model_fields))
                if "chunk 1 of 2" in prompt:
                    summary = valid_model_summary()
                    summary["guidance_outlook"] = []
                    summary["analyst_qa"] = []
                    output = summary
                else:
                    output = valid_model_summary()
            elif prompt.startswith("Merge the following"):
                merge_seen = True
                output = valid_model_summary()
            else:
                self.fail("Unexpected LLM prompt stage")
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {"content": json.dumps(output)},
                            "finish_reason": "stop",
                        }
                    ]
                },
                request=request,
            )

        def provider_client(**kwargs: object) -> RealAsyncClient:
            return RealAsyncClient(
                transport=httpx.MockTransport(provider_response),
                **kwargs,
            )

        settings = {
            "LLM_BASE_URL": "https://provider.example/v1",
            "LLM_API_KEY": "test-key",
            "LLM_MODEL": "test-model",
        }
        with (
            patch.dict("os.environ", settings),
            patch("app.core.summarization.AsyncClient", side_effect=provider_client),
        ):
            response = self.request_summary()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(chunk_prompts), 2)
        self.assertIn("Use [] for sections without evidence", chunk_prompts[0])
        self.assertTrue(merge_seen)

    def test_long_summary_reuses_checkpoints_after_quota_cooldown(self) -> None:
        self.text_file.write_text("Management discussed stable margins. " * 480, encoding="utf-8")
        prompts = []
        clock = [1000]

        def provider_response(request):
            prompt = json.loads(request.content)["messages"][1]["content"]
            prompts.append(prompt)
            if len(prompts) == 2:
                return httpx.Response(429, headers={"Retry-After": "600"})
            return httpx.Response(200, json={"choices": [{
                "message": {"content": json.dumps(valid_model_summary())},
                "finish_reason": "stop",
            }]})

        def provider_client(**kwargs):
            return RealAsyncClient(transport=httpx.MockTransport(provider_response), **kwargs)

        with (
            patch.dict("os.environ", {
                "LLM_BASE_URL": "https://provider.example/v1",
                "LLM_API_KEY": "test-key",
                "LLM_MODEL": "test-model",
            }),
            patch("app.core.summarization.AsyncClient", side_effect=provider_client),
            patch("app.core.summarization.next_provider_request", 0),
            patch("app.core.summarization.monotonic", side_effect=lambda: clock[0]),
        ):
            limited = self.request_summary()
            self.assertEqual(limited.status_code, 429)
            self.assertEqual(limited.headers["Retry-After"], "600")
            clock[0] += 601
            self.assertEqual(self.request_summary().status_code, 200)

        self.assertEqual(prompts.count(prompts[0]), 1)
        self.assertEqual(prompts.count(prompts[1]), 2)
        self.assertTrue((self.text_file.parent / "summary.md").is_file())

    def test_chunking_preserves_all_text_at_paragraph_and_line_boundaries(self) -> None:
        text = "\n\n".join(
            f"Speaker {index}:\nClaim {index} " + ("detail " * 8)
            for index in range(8)
        )
        chunks = chunk_transcript(text, max_chars=50, overlap_chars=0)
        self.assertGreater(len(chunks), 1)
        self.assertEqual("".join(chunks), text)
        self.assertTrue(all(len(chunk) <= 50 for chunk in chunks))


if __name__ == "__main__":
    unittest.main()

import unittest
from types import ModuleType
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from career_agent.llm import (
    backend_supports_multimodal,
    call_anthropic_with_metadata,
    call_claude_cli_with_metadata,
    call_gemini_with_metadata,
    call_ollama,
    call_ollama_with_metadata,
    call_openai_compatible_with_metadata,
    invoke_backend_with_metadata,
    invoke_multimodal_backend_with_metadata,
)


class LlmRuntimeTest(unittest.TestCase):
    def test_call_ollama_prefers_explicit_base_url_and_runtime_options(self) -> None:
        post_mock = MagicMock()
        fake_requests = SimpleNamespace(post=post_mock)
        fake_requests.post.return_value.json.return_value = {"message": {"content": "ok"}}
        fake_requests.post.return_value.raise_for_status.return_value = None

        with patch.dict("sys.modules", {"requests": fake_requests}):
            response = call_ollama(
                "system",
                "user",
                "your-local-strategist-model",
                256,
                0.1,
                30,
                base_url="http://example-host:11434",
                context_window_tokens=16384,
                flash_attention=True,
                kv_cache_type="q4_0",
                top_p=0.95,
                top_k=32,
                seed=7,
            )

        self.assertEqual(response, "ok")
        self.assertEqual(post_mock.call_args.args[0], "http://example-host:11434/api/chat")
        payload = post_mock.call_args.kwargs["json"]
        self.assertEqual(payload["messages"][0]["role"], "system")
        self.assertEqual(payload["messages"][1]["role"], "user")
        self.assertEqual(payload["options"]["num_ctx"], 16384)
        self.assertEqual(payload["options"]["kv_cache_type"], "q4_0")
        self.assertTrue(payload["options"]["flash_attn"])
        self.assertEqual(payload["options"]["top_p"], 0.95)
        self.assertEqual(payload["options"]["top_k"], 32)
        self.assertEqual(payload["options"]["seed"], 7)

    def test_call_ollama_with_metadata_surfaces_token_counters(self) -> None:
        post_mock = MagicMock()
        fake_requests = SimpleNamespace(post=post_mock)
        fake_requests.post.return_value.json.return_value = {
            "message": {"content": "ok"},
            "prompt_eval_count": 101,
            "eval_count": 17,
            "prompt_eval_duration": 200,
            "eval_duration": 300,
            "load_duration": 50,
            "total_duration": 700,
        }
        fake_requests.post.return_value.raise_for_status.return_value = None

        with patch.dict("sys.modules", {"requests": fake_requests}):
            response = call_ollama_with_metadata(
                "system",
                "user",
                "your-local-strategist-model",
                256,
                0.1,
                30,
                base_url="http://example-host:11434",
                context_window_tokens=16384,
            )

        self.assertEqual(response["text"], "ok")
        self.assertEqual(response["metadata"]["prompt_eval_count"], 101)
        self.assertEqual(response["metadata"]["eval_count"], 17)

    def test_call_ollama_with_metadata_coerces_list_content_blocks(self) -> None:
        post_mock = MagicMock()
        fake_requests = SimpleNamespace(post=post_mock)
        fake_requests.post.return_value.json.return_value = {
            "message": {
                "content": [
                    {"type": "text", "text": "https://www.shopify.com/careers"},
                ]
            },
            "prompt_eval_count": 5,
            "eval_count": 3,
        }
        fake_requests.post.return_value.raise_for_status.return_value = None

        with patch.dict("sys.modules", {"requests": fake_requests}):
            response = call_ollama_with_metadata(
                "system",
                "user",
                "your-local-curator-model",
                256,
                0.1,
                30,
            )

        self.assertEqual(response["text"], "https://www.shopify.com/careers")
        self.assertEqual(response["metadata"]["raw_payload"]["message"]["content"][0]["text"], "https://www.shopify.com/careers")

    def test_call_ollama_with_metadata_attaches_multimodal_images(self) -> None:
        post_mock = MagicMock()
        fake_requests = SimpleNamespace(post=post_mock)
        fake_requests.post.return_value.json.return_value = {
            "message": {"content": "ok"},
            "prompt_eval_count": 12,
            "eval_count": 3,
        }
        fake_requests.post.return_value.raise_for_status.return_value = None

        with patch.dict("sys.modules", {"requests": fake_requests}):
            response = call_ollama_with_metadata(
                "system",
                "user",
                "your-local-strategist-model",
                256,
                0.1,
                30,
                base_url="http://example-host:11434",
                images=[
                    {
                        "data_base64": "YWJj",
                        "mime_type": "image/jpeg",
                        "capture_role": "current",
                    }
                ],
            )

        payload = post_mock.call_args.kwargs["json"]
        self.assertEqual(payload["messages"][1]["images"], ["YWJj"])
        self.assertTrue(response["metadata"]["multimodal_used"])
        self.assertEqual(response["metadata"]["visual_snapshot_count"], 1)

    def test_call_anthropic_with_metadata_surfaces_native_usage(self) -> None:
        class FakeAnthropic:
            def __init__(self, api_key: str) -> None:
                self.api_key = api_key
                self.messages = SimpleNamespace(create=self._create)

            def _create(self, **kwargs):
                self.kwargs = kwargs
                return SimpleNamespace(
                    content=[SimpleNamespace(text="ok")],
                    usage=SimpleNamespace(input_tokens=41, output_tokens=9),
                )

        fake_module = SimpleNamespace(Anthropic=FakeAnthropic)
        with patch.dict("sys.modules", {"anthropic": fake_module}), patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test"}):
            response = call_anthropic_with_metadata("system", "user", "claude", 512)

        self.assertEqual(response["text"], "ok")
        self.assertTrue(response["metadata"]["usage_available"])
        self.assertEqual(response["metadata"]["usage_source"], "anthropic_native")
        self.assertEqual(response["metadata"]["prompt_eval_count"], 41)
        self.assertEqual(response["metadata"]["eval_count"], 9)

    def test_call_gemini_with_metadata_surfaces_native_usage(self) -> None:
        fake_google = ModuleType("google")
        fake_genai = ModuleType("google.genai")
        fake_types = ModuleType("google.genai.types")

        class FakeClient:
            def __init__(self, api_key: str) -> None:
                self.api_key = api_key
                self.models = SimpleNamespace(generate_content=self._generate_content)

            def _generate_content(self, **kwargs):
                self.kwargs = kwargs
                return SimpleNamespace(
                    text="ok",
                    usage_metadata=SimpleNamespace(prompt_token_count=52, candidates_token_count=11),
                )

        fake_types.GenerateContentConfig = lambda **kwargs: kwargs
        fake_genai.Client = FakeClient
        fake_genai.types = fake_types
        fake_google.genai = fake_genai

        with patch.dict(
            "sys.modules",
            {"google": fake_google, "google.genai": fake_genai, "google.genai.types": fake_types},
        ), patch.dict("os.environ", {"GEMINI_API_KEY": "test"}):
            response = call_gemini_with_metadata("system", "user", "gemini", 512, 0.2)

        self.assertEqual(response["text"], "ok")
        self.assertTrue(response["metadata"]["usage_available"])
        self.assertEqual(response["metadata"]["usage_source"], "gemini_native")
        self.assertEqual(response["metadata"]["prompt_eval_count"], 52)
        self.assertEqual(response["metadata"]["eval_count"], 11)

    def test_call_gemini_with_metadata_attaches_images(self) -> None:
        fake_google = ModuleType("google")
        fake_genai = ModuleType("google.genai")
        fake_types = ModuleType("google.genai.types")
        captured: dict[str, object] = {}

        class FakePart:
            @staticmethod
            def from_bytes(*, data: bytes, mime_type: str):
                return {"bytes": data, "mime_type": mime_type}

        class FakeClient:
            def __init__(self, api_key: str) -> None:
                self.api_key = api_key
                self.models = SimpleNamespace(generate_content=self._generate_content)

            def _generate_content(self, **kwargs):
                captured.update(kwargs)
                return SimpleNamespace(
                    text="ok",
                    usage_metadata=SimpleNamespace(prompt_token_count=12, candidates_token_count=4),
                )

        fake_types.Part = FakePart
        fake_types.GenerateContentConfig = lambda **kwargs: kwargs
        fake_genai.Client = FakeClient
        fake_genai.types = fake_types
        fake_google.genai = fake_genai

        with patch.dict(
            "sys.modules",
            {"google": fake_google, "google.genai": fake_genai, "google.genai.types": fake_types},
        ), patch.dict("os.environ", {"GEMINI_API_KEY": "test"}):
            response = call_gemini_with_metadata(
                "system",
                "user",
                "gemini-3-pro",
                512,
                0.2,
                images=[{"data_base64": "YWJj", "mime_type": "image/jpeg", "capture_role": "current"}],
            )

        self.assertEqual(response["text"], "ok")
        self.assertTrue(response["metadata"]["multimodal_used"])
        self.assertEqual(response["metadata"]["visual_snapshot_count"], 1)
        self.assertIsInstance(captured["contents"], list)

    def test_backend_supports_multimodal_recognizes_supported_backends(self) -> None:
        self.assertTrue(backend_supports_multimodal("ollama", "your-local-strategist-model"))
        self.assertTrue(backend_supports_multimodal("gemini", "gemini-3-pro"))
        self.assertFalse(backend_supports_multimodal("ollama", "mistral:7b"))

    def test_invoke_multimodal_backend_with_metadata_falls_back_to_text_when_unsupported(self) -> None:
        with patch(
            "career_agent.llm.invoke_backend_with_metadata",
            return_value={"text": "ok", "metadata": {"usage_available": True}},
        ) as invoke_mock:
            response = invoke_multimodal_backend_with_metadata(
                "ollama",
                "mistral:7b",
                "system",
                "user",
                30,
                256,
                0.1,
                images=[{"data_base64": "YWJj", "mime_type": "image/jpeg"}],
            )

        invoke_mock.assert_called_once()
        self.assertEqual(response["text"], "ok")
        self.assertFalse(response["metadata"]["multimodal_used"])
        self.assertEqual(response["metadata"]["visual_snapshot_count"], 0)

    def test_call_openai_compatible_with_metadata_surfaces_native_usage(self) -> None:
        class FakeOpenAI:
            def __init__(self, **kwargs) -> None:
                self.kwargs = kwargs
                self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

            def _create(self, **kwargs):
                self.request = kwargs
                return SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content="ok", refusal=None))],
                    usage=SimpleNamespace(prompt_tokens=33, completion_tokens=7),
                )

        fake_module = SimpleNamespace(OpenAI=FakeOpenAI)
        with patch.dict("sys.modules", {"openai": fake_module}):
            response = call_openai_compatible_with_metadata(
                "system",
                "user",
                "gpt-test",
                512,
                0.1,
                30,
                base_url="http://example.invalid/v1",
                api_key="local",
            )

        self.assertEqual(response["text"], "ok")
        self.assertTrue(response["metadata"]["usage_available"])
        self.assertEqual(response["metadata"]["usage_source"], "openai_native")
        self.assertEqual(response["metadata"]["prompt_eval_count"], 33)
        self.assertEqual(response["metadata"]["eval_count"], 7)

    def test_call_claude_cli_with_metadata_parses_json_usage_when_available(self) -> None:
        fake_result = SimpleNamespace(
            returncode=0,
            stdout='{"result":"ok","usage":{"input_tokens":19,"output_tokens":4}}',
            stderr="",
        )
        with patch("career_agent.llm._find_claude_cli", return_value="/tmp/claude"), patch.dict(
            "os.environ",
            {"CLAUDE_CODE_OAUTH_TOKEN": "token"},
        ), patch("career_agent.llm.subprocess.run", return_value=fake_result) as run_mock:
            response = call_claude_cli_with_metadata("system", "user", "claude-opus", 30)

        self.assertEqual(response["text"], "ok")
        self.assertTrue(response["metadata"]["usage_available"])
        self.assertEqual(response["metadata"]["usage_source"], "claude_cli_native")
        self.assertEqual(response["metadata"]["prompt_eval_count"], 19)
        self.assertEqual(response["metadata"]["eval_count"], 4)
        self.assertIn("--output-format", run_mock.call_args.args[0])
        self.assertIn("json", run_mock.call_args.args[0])

    def test_claude_cli_metadata_is_exact_or_estimated(self) -> None:
        with patch("career_agent.llm.call_claude_cli_with_metadata", return_value={"text": "ok", "metadata": {"usage_available": False, "usage_source": "unavailable", "prompt_eval_count": 0, "eval_count": 0}}):
            response = invoke_backend_with_metadata("claude_cli", "claude-opus", "system", "user", 30, 512, 0.1)

        self.assertEqual(response["text"], "ok")
        self.assertFalse(response["metadata"]["usage_available"])
        self.assertEqual(response["metadata"]["usage_source"], "estimated_local_tokenizer")
        self.assertTrue(response["metadata"]["usage_estimated"])
        self.assertGreater(response["metadata"]["prompt_eval_count"], 0)


if __name__ == "__main__":
    unittest.main()

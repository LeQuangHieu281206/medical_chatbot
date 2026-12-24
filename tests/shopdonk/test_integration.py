"""Kiểm thử provider và FastAPI không cần NER, database hay API Key thật.
Chạy từ thư mục gốc: python -m unittest discover -s tests/shopdonk -v
"""
import os
import sys
import unittest
from types import ModuleType, SimpleNamespace as NS
from unittest.mock import patch, MagicMock
from contextlib import contextmanager

# Test độc lập: không import mô hình nặng, không dùng .env thật.
if "ollama" not in sys.modules:
    sys.modules["ollama"] = ModuleType("ollama")
from app.services import llm, topic_filter
from fastapi.testclient import TestClient
fake_pipeline = ModuleType("app.services.pipeline")
fake_pipeline.MedicalChatbot = MagicMock
with patch.dict(sys.modules, {"app.services.pipeline": fake_pipeline}):
    from app.api import server

MESSAGES = [{"role": "user", "content": "Test fixture"}]


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.config = patch.multiple(
            llm, PROVIDER="shopdonk", SHOPDONK_API_KEY="fake-key-only-for-test",
            SHOPDONK_MODEL="mock-text-model", SHOPDONK_BASE_URL="https://api.shopdonk.com/v1",
            GEMINI_KEY="mock-gemini-key",
        )
        self.config.start()
        self.addCleanup(self.config.stop)
        self.client = TestClient(server.app)

    def test_models_endpoint_includes_three_providers_and_default(self):
        response = self.client.get("/models")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["default"], "shopdonk")
        self.assertEqual([p["id"] for p in data["providers"]], ["ollama", "gemini", "shopdonk"])
        self.assertTrue(data["providers"][2]["ready"])
        self.assertNotIn(llm.SHOPDONK_API_KEY, response.text)

    def test_missing_config_disabled_and_explicit_or_default_request_fails(self):
        with patch.object(llm, "SHOPDONK_API_KEY", ""):
            self.assertFalse(llm.available_providers()[2]["ready"])
            for provider in ({}, {"provider": "shopdonk"}):
                res = self.client.post("/chat", json={"question": "Test", **provider})
                self.assertEqual(res.status_code, 400)
                self.assertIn("SHOPDONK_API_KEY", res.json()["detail"])

    def test_invalid_provider_fails(self):
        self.assertEqual(self.client.post("/chat", json={"question": "test", "provider": "unknown"}).status_code, 400)

    def fake_client(self, response):
        client = MagicMock()
        client.__enter__.return_value = client
        client.chat.completions.create.return_value = response
        return client

    def test_nonstream_and_explicit_dispatch(self):
        client = self.fake_client(NS(choices=[NS(message=NS(content="YES"))]))
        with patch.object(llm, "_shopdonk_client", return_value=client):
            self.assertEqual(llm.chat(MESSAGES, provider="shopdonk"), "YES")
        client.chat.completions.create.assert_called_once()
        self.assertEqual(client.chat.completions.create.call_args.kwargs["model"], "mock-text-model")
        with patch.object(llm, "_ollama_chat", return_value="local") as local:
            self.assertEqual(llm.chat(MESSAGES, provider="ollama"), "local")
            local.assert_called_once()
        with patch.object(llm, "_gemini_chat", return_value="gemini") as gemini:
            self.assertEqual(llm.chat(MESSAGES, provider="gemini"), "gemini")
            gemini.assert_called_once()

    def test_stream_tokens_and_stats(self):
        stream = MagicMock()
        stream.__enter__.return_value = iter([
            NS(choices=[NS(delta=NS(content="A"))], usage=None),
            NS(choices=[NS(delta=NS(content=None))], usage=None),
            NS(choices=[NS(delta=NS(content="B"))], usage=None),
            NS(choices=[], usage=NS(prompt_tokens=3, completion_tokens=2)),
        ])
        client = self.fake_client(stream)
        with patch.object(llm, "_shopdonk_client", return_value=client):
            events = list(llm.chat_stream(MESSAGES))
        self.assertEqual(events[:2], [("token", "A"), ("token", "B")])
        self.assertEqual(events[-1][0], "stats")
        self.assertEqual(events[-1][1]["provider"], "shopdonk")
        self.assertEqual(events[-1][1]["gen_tokens"], 2)
        self.assertTrue(client.chat.completions.create.call_args.kwargs["stream"])
        stream.__exit__.assert_called_once()
        client.__exit__.assert_called_once()

    def test_empty_output_is_failure(self):
        stream = MagicMock()
        stream.__enter__.return_value = iter([NS(choices=[])])
        with patch.object(llm, "_shopdonk_client", return_value=self.fake_client(stream)):
            self.assertIn("không trả về văn bản", list(llm.chat_stream(MESSAGES))[-1][1]["error"])

    def test_error_redacts_key_and_reports_status(self):
        class Unauthorized(Exception):
            status_code = 401
        client = self.fake_client(None)
        client.chat.completions.create.side_effect = Unauthorized(llm.SHOPDONK_API_KEY)
        with patch.object(llm, "_shopdonk_client", return_value=client):
            events = list(llm.chat_stream(MESSAGES, provider="shopdonk"))
            self.assertIn("401", events[-1][1]["error"])
            self.assertNotIn(llm.SHOPDONK_API_KEY, str(events))
            with self.assertRaisesRegex(RuntimeError, "HTTP 401") as err:
                llm.chat(MESSAGES)
            self.assertNotIn(llm.SHOPDONK_API_KEY, str(err.exception))

    def test_partial_stream_error_no_fallback(self):
        def broken():
            yield NS(choices=[NS(delta=NS(content="A"))])
            raise OSError("mock outage")
        stream = MagicMock()
        stream.__enter__.return_value = broken()
        with patch.object(llm, "_shopdonk_client", return_value=self.fake_client(stream)), patch.object(llm, "_ollama_stream") as local:
            events = list(llm.chat_stream(MESSAGES))
        self.assertEqual(events[0], ("token", "A"))
        self.assertIn("error", events[-1][1])
        local.assert_not_called()

    def test_chat_endpoint_passes_selected_provider(self):
        bot = MagicMock()
        bot.ask_stream.return_value = iter([{"type":"text","text":"mock answer"}])
        with patch.object(server, "get_bot", return_value=bot):
            res = self.client.post("/chat", json={"question":"test", "provider":"shopdonk"})
        self.assertEqual(res.status_code, 200)
        self.assertIn("mock answer", res.text)
        bot.ask_stream.assert_called_once_with("test", provider="shopdonk")

    def test_grey_zone_uses_selected_provider_and_rejected_stays_local(self):
        topic = object.__new__(topic_filter.TopicFilter)
        with patch.object(topic, "_top1_distance", return_value=(topic_filter.PASS_MAX + topic_filter.REJECT_MIN)/2), patch.object(llm, "chat", return_value="YES") as call:
            self.assertTrue(topic.check("test", provider="ollama").allowed)
            self.assertEqual(call.call_args.kwargs["provider"], "ollama")
        with patch.object(topic, "_top1_distance", return_value=topic_filter.REJECT_MIN + 1), patch.object(llm, "chat") as call:
            self.assertFalse(topic.check("test", provider="shopdonk").allowed)
            call.assert_not_called()

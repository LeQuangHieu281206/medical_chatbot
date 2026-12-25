"""Gọi API bên thứ ba (OpenAI-compatible) qua GEMINI_BASE_URL."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

import httpx

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services import llm  # noqa: E402


def _client(transport):
    real_client = httpx.Client
    return lambda **kw: real_client(transport=transport, **kw)


class CompatTest(unittest.TestCase):
    def test_stream_parses_sse_and_usage(self):
        sse = (
            b'data: {"choices":[{"delta":{"content":"Xin "}}]}\n\n'
            b'data: {"choices":[{"delta":{"content":"chao"}}]}\n\n'
            b'data: {"choices":[],"usage":{"prompt_tokens":3,"completion_tokens":2}}\n\n'
            b"data: [DONE]\n\n"
        )

        def handler(request):
            self.assertEqual(request.headers["authorization"], "Bearer test-key")
            self.assertEqual(str(request.url), "https://api.example/v1/chat/completions")
            return httpx.Response(200, content=sse)

        with mock.patch.object(llm, "GEMINI_BASE_URL", "https://api.example"), \
                mock.patch.object(llm, "GEMINI_KEY", "test-key"), \
                mock.patch.object(llm, "GEMINI_MODEL", "gemini-test"), \
                mock.patch.object(llm.httpx, "Client", _client(httpx.MockTransport(handler))):
            events = list(llm._compat_stream([{"role": "user", "content": "hi"}], 0.2, 20))

        self.assertEqual([v for k, v in events if k == "token"], ["Xin ", "chao"])
        stats = events[-1][1]
        self.assertEqual(stats["prompt_tokens"], 3)
        self.assertEqual(stats["gen_tokens"], 2)

    def test_chat_raises_with_status_on_error(self):
        def handler(request):
            return httpx.Response(401, json={"error": "bad key"})

        with mock.patch.object(llm, "GEMINI_BASE_URL", "https://api.example/v1"), \
                mock.patch.object(llm, "GEMINI_KEY", "test-key"), \
                mock.patch.object(llm, "GEMINI_MODEL", "gemini-test"), \
                mock.patch.object(llm.httpx, "Client", _client(httpx.MockTransport(handler))):
            with self.assertRaisesRegex(RuntimeError, "HTTP 401"):
                llm._compat_chat([{"role": "user", "content": "hi"}], 0.2, 20)


if __name__ == "__main__":
    unittest.main()

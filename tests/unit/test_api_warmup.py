"""Vòng đời khởi tạo của FastAPI (hạng mục #5).

Mọi test dùng `_create_bot` giả: không nạp torch, không gọi Ollama.
"""

from __future__ import annotations

import os
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.api import server as srv  # noqa: E402


class FakeBot:
    """Đủ bề mặt mà server dùng: warmup(), topic, encyc_error, ask_stream()."""

    def __init__(self):
        self.topic = SimpleNamespace(
            collection=SimpleNamespace(name="medical_kb_v3"),
            model_mismatch=None,
        )
        self.encyc_error = None
        self.calls: list[str] = []

    def warmup(self) -> None:
        self.calls.append("warmup")

    def ask_stream(self, question: str, provider=None):
        self.calls.append(question)
        yield {"type": "answer", "text": "xin chào"}
        yield {"type": "done"}


def _reset_server(state=srv.BotState.NOT_INITIALIZED) -> None:
    srv._bot = None
    srv._bot_error = None
    srv._state = state
    srv._failures = 0
    srv._retry_at = 0.0


class WarmupTest(unittest.TestCase):
    def setUp(self):
        _reset_server()
        self.created: list[FakeBot] = []

    def tearDown(self):
        _reset_server()

    def _ok_factory(self):
        def factory():
            bot = FakeBot()
            bot.warmup()
            self.created.append(bot)
            return bot
        return mock.patch.object(srv, "_create_bot", side_effect=factory)

    def _fail_factory(self, exc: Exception):
        def factory():
            self.created.append(None)
            raise exc
        return mock.patch.object(srv, "_create_bot", side_effect=factory)

    # ---------- trạng thái cơ bản ----------

    def test_starts_not_initialized(self):
        info = srv.readiness()
        self.assertFalse(info["ready"])
        self.assertEqual(info["state"], "not_initialized")
        self.assertIsNone(info["error"])
        self.assertFalse(info["model_ready"])
        self.assertEqual(info["collection"], srv.kb_store.config("kb")[1])
        self.assertIn(info["collection_source"], ("env", "pointer", "default"))

    def test_success_reaches_ready_and_creates_one_instance(self):
        with self._ok_factory():
            bot = srv.get_bot()
            again = srv.get_bot()
        self.assertIs(bot, again)
        self.assertEqual(len(self.created), 1)
        self.assertEqual(srv._state, srv.BotState.READY)
        self.assertEqual(bot.calls, ["warmup"])
        info = srv.readiness()
        self.assertTrue(info["ready"])
        self.assertTrue(info["model_ready"])
        self.assertEqual(info["collection"], "medical_kb_v3")
        self.assertIsNone(info["error"])

    def test_failure_marks_failed_and_does_not_raise_other_errors(self):
        with self._fail_factory(RuntimeError("Ollama không phản hồi")):
            with self.assertRaises(srv.BotNotReady) as ctx:
                srv.get_bot()
        self.assertEqual(ctx.exception.state, srv.BotState.FAILED)
        self.assertEqual(srv._state, srv.BotState.FAILED)
        self.assertGreater(ctx.exception.retry_after, 0)
        info = srv.readiness()
        self.assertFalse(info["ready"])
        self.assertIn("RuntimeError", info["error"])
        self.assertEqual(info["failures"], 1)

    # ---------- không thử lại ở mọi request ----------

    def test_repeated_requests_during_cooldown_do_not_reload_model(self):
        with self._fail_factory(RuntimeError("model chưa có")):
            with self.assertRaises(srv.BotNotReady):
                srv.get_bot()
            for _ in range(5):
                with self.assertRaises(srv.BotNotReady) as ctx:
                    srv.get_bot()
                self.assertEqual(ctx.exception.state, srv.BotState.RETRY_WAIT)
                self.assertGreater(ctx.exception.retry_after, 0)
        # Chỉ một lần thử nạp model dù có 6 request.
        self.assertEqual(len(self.created), 1)
        self.assertEqual(srv._failures, 1)
        self.assertLessEqual(srv.readiness()["retry_after"], srv.RETRY_BASE_SECONDS)

    def test_retry_allowed_after_cooldown(self):
        with self._fail_factory(RuntimeError("lần 1")):
            with self.assertRaises(srv.BotNotReady):
                srv.get_bot()
        srv._retry_at = time.monotonic() - 1  # hết cooldown
        with self._ok_factory():
            bot = srv.get_bot()
        self.assertIsInstance(bot, FakeBot)
        self.assertEqual(len(self.created), 2)
        self.assertEqual(srv._state, srv.BotState.READY)
        self.assertEqual(srv._failures, 0)

    def test_failed_state_is_not_left_initializing(self):
        with self._fail_factory(ValueError("hỏng")):
            with self.assertRaises(srv.BotNotReady):
                srv.get_bot()
        self.assertNotEqual(srv._state, srv.BotState.INITIALIZING)
        # Sau cooldown vẫn dùng được, tức là không bị kẹt vĩnh viễn.
        srv._retry_at = time.monotonic() - 1
        with self._ok_factory():
            self.assertIsInstance(srv.get_bot(), FakeBot)

    def test_backoff_grows_and_is_capped(self):
        with mock.patch.object(srv, "RETRY_BASE_SECONDS", 10.0), \
                mock.patch.object(srv, "RETRY_MAX_SECONDS", 60.0):
            self.assertEqual(srv._retry_delay(1), 10.0)
            self.assertEqual(srv._retry_delay(2), 20.0)
            self.assertEqual(srv._retry_delay(3), 40.0)
            self.assertEqual(srv._retry_delay(4), 60.0)
            self.assertEqual(srv._retry_delay(50), 60.0)

    # ---------- đồng thời ----------

    def test_concurrent_requests_create_only_one_instance(self):
        started = threading.Event()
        release = threading.Event()
        calls = []

        def factory():
            calls.append(1)
            started.set()
            release.wait(5)
            return FakeBot()

        results: list[object] = []
        errors: list[srv.BotNotReady] = []

        def worker():
            try:
                results.append(srv.get_bot())
            except srv.BotNotReady as exc:
                errors.append(exc)

        with mock.patch.object(srv, "_create_bot", side_effect=factory):
            first = threading.Thread(target=worker)
            first.start()
            self.assertTrue(started.wait(2))
            others = [threading.Thread(target=worker) for _ in range(4)]
            for thread in others:
                thread.start()
            # Các request khác phải nhận 503 ngay, không chờ nạp model.
            deadline = time.monotonic() + 2
            while len(errors) < 4 and time.monotonic() < deadline:
                time.sleep(0.01)
            release.set()
            for thread in [first, *others]:
                thread.join(5)

        self.assertEqual(len(calls), 1)
        self.assertEqual(len(results), 1)
        self.assertEqual(len(errors), 4)
        self.assertTrue(all(e.state is srv.BotState.INITIALIZING for e in errors))

    # ---------- health / readiness / chat ----------

    def test_health_never_initializes_model(self):
        with self._ok_factory() as factory:
            client = TestClient(srv.app)
            body = client.get("/health").json()
        self.assertTrue(body["ok"])
        self.assertFalse(body["model_ready"])
        self.assertEqual(body["state"], "not_initialized")
        factory.assert_not_called()

    def test_readiness_returns_503_until_ready(self):
        client = TestClient(srv.app)
        first = client.get("/ready")
        self.assertEqual(first.status_code, 503)
        self.assertFalse(first.json()["ready"])

        with self._ok_factory():
            srv.get_bot()
        second = client.get("/ready")
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.json()["ready"])

    def test_readiness_reports_retry_after_when_failed(self):
        with self._fail_factory(RuntimeError("Ollama tắt")):
            with self.assertRaises(srv.BotNotReady):
                srv.get_bot()
        response = TestClient(srv.app).get("/ready")
        self.assertEqual(response.status_code, 503)
        self.assertIn("Retry-After", response.headers)
        self.assertEqual(response.json()["state"], "failed")
        self.assertNotIn("Traceback", response.text)

    def test_chat_returns_503_before_streaming_when_not_ready(self):
        with self._fail_factory(RuntimeError("Ollama tắt")):
            with self.assertRaises(srv.BotNotReady):
                srv.get_bot()
        with self.assertRaises(HTTPException) as ctx:
            srv.chat(srv.ChatRequest(question="đau đầu"))
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertIn("Retry-After", ctx.exception.headers)
        self.assertGreater(int(ctx.exception.headers["Retry-After"]), 0)
        self.assertIn("chưa sẵn sàng", ctx.exception.detail)

    def test_chat_503_while_initializing(self):
        _reset_server(srv.BotState.INITIALIZING)
        with self.assertRaises(HTTPException) as ctx:
            srv.chat(srv.ChatRequest(question="sốt"))
        self.assertEqual(ctx.exception.status_code, 503)

    def test_chat_streams_with_ready_bot(self):
        bot = FakeBot()
        with mock.patch.object(srv, "_create_bot", return_value=bot):
            srv.get_bot()
        client = TestClient(srv.app)
        with client.stream("POST", "/chat", json={"question": "đau đầu"}) as response:
            self.assertEqual(response.status_code, 200)
            body = "".join(response.iter_text())
        self.assertIn("data:", body)
        self.assertIn("xin chào", body)
        self.assertIn("đau đầu", bot.calls)

    # ---------- lỗi được che thông tin nhạy cảm ----------

    def test_error_message_is_scrubbed(self):
        home = str(Path.home())
        exc = RuntimeError(
            f"không mở được {home}/Documents/medical_chatbot/app/db "
            f"key=AIzaSyA1234567890abcdef sk-abcdefgh12345678")
        text = srv._public_error(exc)
        self.assertNotIn(home, text)
        # Đường dẫn repo nằm trong home nên bị thay bằng <repo> trước.
        self.assertIn("<repo>", text)
        self.assertNotIn("AIzaSyA1234567890abcdef", text)
        self.assertNotIn("sk-abcdefgh12345678", text)
        self.assertIn("<redacted>", text)
        self.assertLessEqual(len(text), 500)

    def test_startup_logs_runtime_collection_and_model_mismatch(self):
        bot = FakeBot()
        bot.topic.model_mismatch = "KB nhúng bằng model khác"
        with self.assertLogs("medbot.api", level="INFO") as logs:
            srv._log_runtime_config(bot)
        text = "\n".join(logs.output)
        self.assertIn("KB runtime", text)
        self.assertIn(srv.kb_store.config("kb")[1], text)
        self.assertIn("KHÔNG khớp collection", text)

    def test_warmup_swallows_failure(self):
        with self._fail_factory(OSError("không có model")):
            srv.warmup()  # không được ném ra ngoài
        self.assertEqual(srv._state, srv.BotState.FAILED)


class ServerContractTest(unittest.TestCase):
    """Bề mặt HTTP cũ vẫn còn (frontend/script đang dùng /health, /models)."""

    def setUp(self):
        _reset_server()

    def tearDown(self):
        _reset_server()

    def test_models_endpoint_still_works(self):
        body = TestClient(srv.app).get("/models").json()
        self.assertIn("providers", body)
        self.assertTrue(body["default"])

    def test_root_openapi_imports_cleanly(self):
        self.assertEqual(srv.app.title, "Medical Chatbot API")
        paths = TestClient(srv.app).get("/openapi.json").json()["paths"]
        self.assertIn("/chat", paths)
        self.assertIn("/health", paths)
        self.assertIn("/ready", paths)


if __name__ == "__main__":
    unittest.main(verbosity=2)

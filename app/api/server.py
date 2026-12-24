"""HTTP bridge for the Next.js chat UI.

Run from the repository root:
    uvicorn app.api.server:app --port 8000

The Next.js app proxies /api/chat to POST /chat here, so the browser never
needs direct access to the model process.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import sys
import threading
import time
from contextlib import asynccontextmanager
from enum import Enum
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.services import kb_store, llm  # noqa: E402
from app.services.pipeline import MedicalChatbot  # noqa: E402
from app.services.topic_filter import TopicResult  # noqa: E402

log = logging.getLogger("medbot.api")
_ROOT = Path(__file__).resolve().parents[2]


class BotState(str, Enum):
    """Vòng đời khởi tạo chatbot, dùng chung cho /ready và /chat."""

    NOT_INITIALIZED = "not_initialized"
    INITIALIZING = "initializing"
    READY = "ready"
    FAILED = "failed"
    RETRY_WAIT = "retry_wait"


class BotNotReady(RuntimeError):
    """Chatbot chưa phục vụ được; kèm trạng thái và thời gian nên thử lại."""

    def __init__(self, message: str, *, state: BotState, retry_after: float = 0.0):
        super().__init__(message)
        self.state = state
        self.retry_after = max(0.0, retry_after)


# Thử lại sau lỗi được giãn dần, có trần: lỗi cấu hình (Ollama tắt, thiếu model)
# không được biến mỗi request thành một lần nạp model.
RETRY_BASE_SECONDS = max(1.0, float(os.getenv("WARMUP_RETRY_SECONDS", "30") or 30))
RETRY_MAX_SECONDS = max(RETRY_BASE_SECONDS, 300.0)

_bot: MedicalChatbot | None = None
_bot_error: str | None = None
_state = BotState.NOT_INITIALIZED
_failures = 0
_retry_at = 0.0
_lock = threading.Lock()

_SECRET_RE = re.compile(
    r"(AIza[0-9A-Za-z_\-]{10,}|sk-[A-Za-z0-9_\-]{8,}|ghp_[A-Za-z0-9]{20,})")


def _public_error(exc: BaseException) -> str:
    """Thông điệp lỗi an toàn để trả qua HTTP: bỏ đường dẫn nhà và khoá API."""
    text = f"{type(exc).__name__}: {exc}"
    for path, label in ((str(_ROOT), "<repo>"), (str(Path.home()), "<home>")):
        if path:
            text = text.replace(path, label)
    for secret in (llm.SHOPDONK_API_KEY, llm.GEMINI_KEY):
        if secret:
            text = text.replace(secret, "<redacted>")
    return _SECRET_RE.sub("<redacted>", text)[:500]


def _retry_delay(failures: int) -> float:
    """30s, 60s, 120s, ... tối đa RETRY_MAX_SECONDS."""
    return min(RETRY_BASE_SECONDS * (2 ** max(0, failures - 1)), RETRY_MAX_SECONDS)


def _create_bot() -> MedicalChatbot:
    """Tạo và làm nóng chatbot. Tách riêng để test thay bằng bản giả."""
    bot = MedicalChatbot()
    bot.warmup()
    _log_runtime_config(bot)
    return bot


def _log_runtime_config(bot: MedicalChatbot) -> None:
    """Ghi lại collection runtime, nguồn cấu hình và cảnh báo lệch model."""
    source, name = kb_store.config("kb")
    log.info("KB runtime: '%s' (nguồn %s) | ency: '%s'",
             name, source.upper(), kb_store.active_name("ency"))
    if source == "env":
        log.warning("%s đang ghi đè con trỏ active của KB: bản vừa activate sẽ "
                    "không được dùng cho tới khi bỏ biến môi trường này.",
                    kb_store.ENV_VAR["kb"])
    mismatch = getattr(getattr(bot, "topic", None), "model_mismatch", None)
    if mismatch:
        log.warning("Model nhúng KHÔNG khớp collection: %s", mismatch)
    if getattr(bot, "encyc_error", None):
        log.warning("Không mở được kho bách khoa: %s", bot.encyc_error)


def get_bot() -> MedicalChatbot:
    """Trả chatbot sẵn sàng, hoặc ném BotNotReady.

    Khởi tạo chạy NGOÀI lock: request khác thấy INITIALIZING và nhận 503 ngay
    thay vì xếp hàng chờ nạp model. Sau lỗi, trạng thái là FAILED và mọi request
    bị chặn tới hết cooldown (RETRY_WAIT), nên model không bị nạp lại liên tục.
    """
    global _bot, _bot_error, _state, _failures, _retry_at

    with _lock:
        if _state is BotState.READY and _bot is not None:
            return _bot
        if _state is BotState.INITIALIZING:
            raise BotNotReady(
                "Chatbot đang khởi tạo, vui lòng thử lại sau ít giây.",
                state=BotState.INITIALIZING, retry_after=5)
        if _state in (BotState.FAILED, BotState.RETRY_WAIT):
            remaining = _retry_at - time.monotonic()
            if remaining > 0:
                _state = BotState.RETRY_WAIT
                raise BotNotReady(
                    "Chatbot chưa sẵn sàng do lần khởi tạo trước thất bại.",
                    state=BotState.RETRY_WAIT, retry_after=remaining)
        _state = BotState.INITIALIZING

    try:
        bot = _create_bot()
    except Exception as exc:  # noqa: BLE001 - giữ API sống để /ready giải thích
        with _lock:
            _failures += 1
            delay = _retry_delay(_failures)
            _bot_error = _public_error(exc)
            _retry_at = time.monotonic() + delay
            _state = BotState.FAILED
            _bot = None
        log.exception("Khởi tạo chatbot thất bại (lần %s), thử lại sau %.0fs",
                      _failures, delay)
        raise BotNotReady(
            _bot_error, state=BotState.FAILED, retry_after=delay) from exc

    with _lock:
        _bot = bot
        _bot_error = None
        _failures = 0
        _retry_at = 0.0
        _state = BotState.READY
    log.info("Chatbot ready")
    return bot


def readiness() -> dict[str, Any]:
    """Ảnh chụp trạng thái phục vụ; KHÔNG khởi tạo model."""
    with _lock:
        state = _state
        bot = _bot
        error = _bot_error
        failures = _failures
        retry_after = max(0.0, _retry_at - time.monotonic()) \
            if state in (BotState.FAILED, BotState.RETRY_WAIT) else 0.0
    source, name = kb_store.config("kb")
    info: dict[str, Any] = {
        "ready": state is BotState.READY,
        "state": state.value,
        "model_ready": state is BotState.READY,
        "error": error,
        "failures": failures,
        "retry_after": round(retry_after, 1),
        "collection": name,
        "collection_source": source,
        "ency_collection": kb_store.active_name("ency"),
        "embed_model": kb_store.EMBED_MODEL,
    }
    if bot is not None:
        info["collection"] = getattr(bot.topic.collection, "name", name)
        info["model_mismatch"] = getattr(bot.topic, "model_mismatch", None)
        info["ency_error"] = getattr(bot, "encyc_error", None)
    return info


def warmup() -> None:
    """Chạy nền lúc khởi động; lỗi đã được ghi trong get_bot()."""
    try:
        get_bot()
    except BotNotReady as exc:
        log.warning("Warmup chưa hoàn tất: trạng thái %s", exc.state.value)


def _topic(topic: TopicResult | None) -> dict[str, Any] | None:
    if topic is None:
        return None
    return {
        "allowed": topic.allowed,
        "distance": topic.distance,
        "zone": topic.zone,
        "reason": topic.reason,
    }


def _event(event: dict[str, Any]) -> str:
    payload = dict(event)
    topic = _topic(payload.pop("topic", None))
    if topic is not None:
        payload["topic"] = topic
    if "sources" in payload:
        payload["sources"] = [
            {
                "question": source.get("question", ""),
                "link": source.get("link", ""),
                "source": source.get("source", ""),
                "distance": source.get("distance"),
            }
            for source in payload["sources"]
        ]
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    # Chỉ nhận id provider, KHÔNG nhận tên model tự do: tên model do server
    # quyết định để client không thể gọi model đắt tiền hoặc không tồn tại.
    provider: str | None = Field(default=None, max_length=20)


@asynccontextmanager
async def lifespan(_: FastAPI):
    threading.Thread(target=warmup, name="medbot-warmup", daemon=True).start()
    yield


app = FastAPI(title="Medical Chatbot API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.get("/models")
def models() -> dict[str, Any]:
    """Danh sách model cho menu chọn ở giao diện."""
    return {"providers": llm.available_providers(), "default": llm.chain_for(None)[0]}


@app.get("/health")
def health() -> dict[str, Any]:
    """Liveness: tiến trình API còn chạy. Không bao giờ nạp model."""
    with _lock:
        state = _state
    return {"ok": True, "state": state.value,
            "model_ready": state is BotState.READY}


@app.get("/ready")
def ready(response: Response) -> dict[str, Any]:
    """Readiness: chatbot đã phục vụ được chưa, đang đọc collection nào."""
    info = readiness()
    if not info["ready"]:
        response.status_code = 503
        if info["retry_after"]:
            response.headers["Retry-After"] = str(math.ceil(info["retry_after"]))
    return info


@app.post("/chat")
def chat(request: ChatRequest) -> StreamingResponse:
    question = request.question.strip()
    provider = request.provider or None
    selected = provider or llm.chain_for(None)[0]
    if selected is not None:
        known = {p["id"]: p for p in llm.available_providers()}
        if selected not in known:
            raise HTTPException(status_code=400, detail="Model không hợp lệ.")
        if not known[selected]["ready"]:
            hint = ("SHOPDONK_API_KEY và SHOPDONK_MODEL"
                    if selected == "shopdonk" else "GEMINI_API_KEY")
            raise HTTPException(
                status_code=400,
                detail=f"{known[selected]['label']} chưa sẵn sàng: kiểm tra {hint} trong .env.",
            )

    try:
        bot = get_bot()
    except BotNotReady as exc:
        # Trả 503 ngay trước khi mở stream: client biết là chưa sẵn sàng, không
        # phải chờ một stream rỗng rồi mới thấy lỗi.
        headers = ({"Retry-After": str(math.ceil(exc.retry_after))}
                   if exc.retry_after else None)
        raise HTTPException(status_code=503, detail=str(exc),
                            headers=headers) from exc

    def stream():
        try:
            for event in bot.ask_stream(question, provider=provider):
                yield _event(event)
        except Exception as exc:
            log.exception("chat stream failed")
            yield _event(
                {
                    "type": "error",
                    "message": (
                        "Xin lỗi, hệ thống gặp sự cố khi tạo câu trả lời "
                        f"({type(exc).__name__}). "
                        + ("Hãy kiểm tra cấu hình model và kết nối API." if selected != "ollama"
                           else "Hãy kiểm tra Ollama đang chạy.")
                    ),
                }
            )

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.api.server:app", host="127.0.0.1", port=8000, reload=False)

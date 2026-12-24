"""Lớp gọi LLM dùng chung: Ollama (local), Gemini hoặc ShopDonk (API).

Nguyên tắc của dự án là **local-first**: Ollama là mặc định, các API trực tuyến chỉ bật khi
có cấu hình. Nhờ vậy:

  * Không có mạng vẫn chạy được.
  * Câu hỏi ngoài chủ đề bị bộ lọc local từ chối thì KHÔNG bao giờ rời khỏi máy.
  * Số đo trên bộ eval ổn định, vì model local đứng yên (Gemini có thể bị đổi
    ngầm bởi Google).

Cấu hình bằng biến môi trường:

  LLM_PROVIDER   ollama (mặc định) | gemini | shopdonk | auto
                 auto = thử Ollama trước, lỗi thì chuyển Gemini (nếu có key)
  OLLAMA_MODEL   mặc định "qwen3.5:4b"
  GEMINI_MODEL   mặc định "gemini-2.5-flash" (tên model đổi khá nhanh, nên
                 kiểm tra lại ở https://ai.google.dev/gemini-api/docs/models)
  GEMINI_API_KEY (hoặc GOOGLE_API_KEY) — bắt buộc khi dùng Gemini

  SHOPDONK_API_KEY, SHOPDONK_BASE_URL, SHOPDONK_MODEL — khi dùng ShopDonk

Hai hàm công khai trả về cùng một dạng cho mọi provider, nên phần còn lại
của pipeline không cần biết đang chạy model nào:

  chat(messages, ...)        -> str
  chat_stream(messages, ...) -> ("token", str) ... rồi ("stats", dict)
"""

from __future__ import annotations

import itertools
import os
import re
import time
from pathlib import Path
from typing import Iterator

# Địa chỉ Ollama: chấp nhận OLLAMA_BASE_URL (Docker/Windows host) hoặc
# OLLAMA_HOST (tên chuẩn của ollama-python). Phải đặt TRƯỚC `import ollama` vì
# client mặc định đọc biến môi trường ngay lúc import.
_OLLAMA_BASE = (os.getenv("OLLAMA_BASE_URL") or "").strip()
if _OLLAMA_BASE and not (os.getenv("OLLAMA_HOST") or "").strip():
    os.environ["OLLAMA_HOST"] = _OLLAMA_BASE

import ollama

ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv(path: Path = ROOT / ".env") -> None:
    """Đọc .env ở thư mục gốc dự án; biến đã có trong môi trường thì giữ nguyên.

    Cố ý không cần thư viện ngoài: chỉ cần KEY=VALUE, bỏ qua dòng trống và
    dòng bắt đầu bằng #.
    """
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


_load_dotenv()

# Đọc SAU khi nạp .env, nếu không các biến trong .env sẽ bị bỏ qua


def _env(name: str, default: str) -> str:
    """Như os.getenv nhưng coi giá trị rỗng là "chưa đặt".

    Cần thiết vì .env mẫu có dòng `GEMINI_MODEL=` để trống; nếu đọc thẳng thì
    model thành chuỗi rỗng và mọi lệnh gọi đều lỗi.
    """
    val = (os.getenv(name) or "").strip()
    return val or default


PROVIDER = _env("LLM_PROVIDER", "ollama").strip().lower()
SHOPDONK_API_KEY = _env("SHOPDONK_API_KEY", "")
SHOPDONK_BASE_URL = _env(
    "SHOPDONK_BASE_URL",
    "https://api.shopdonk.com/v1"
)
SHOPDONK_MODEL = _env("SHOPDONK_MODEL", "")
OLLAMA_MODEL = _env("OLLAMA_MODEL", "qwen3.5:4b")
GEMINI_MODEL = _env("GEMINI_MODEL", "gemini-3.5-flash")
GEMINI_KEY = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
# Model rẻ/nhanh cho việc phân loại YES/NO (chỉ cần 8 token), tách khỏi model sinh
# câu trả lời để bộ lọc không kéo độ trễ và chi phí của model lớn.
GEMINI_MODEL_FAST = _env("GEMINI_MODEL_FAST", "gemini-3.5-flash-lite")
# off = tắt phần suy luận (mặc định: cần cho RAG vì max_output_tokens chỉ 400,
#       bật suy luận thì nó ăn hết ngân sách và câu trả lời bị cụt/rỗng)
# low = để suy luận mức thấp | auto = không can thiệp, dùng mặc định của model
GEMINI_THINKING = _env("GEMINI_THINKING", "off").lower()
DEFAULT_NUM_CTX = int(_env("NUM_CTX", "4096"))
KEEP_ALIVE = _env("KEEP_ALIVE", "30m")

# Lần gọi Gemini lỗi gần nhất, để API báo cho người dùng biết vì sao chậm/khác
LAST_ERROR = {"provider": "", "error": ""}

_gemini_client = None


def gemini_ready() -> bool:
    return bool(GEMINI_KEY)


def shopdonk_ready() -> bool:
    return bool(SHOPDONK_API_KEY and SHOPDONK_MODEL and SHOPDONK_BASE_URL)


def current_model(provider: str | None = None) -> str:
    selected = provider or PROVIDER
    if selected == "shopdonk":
        return SHOPDONK_MODEL

    if selected == "gemini":
        return GEMINI_MODEL

    return OLLAMA_MODEL


def provider_chain() -> list:
    if PROVIDER == "shopdonk":
        return ["shopdonk"]

    if PROVIDER == "gemini":
        return ["gemini"]

    if PROVIDER == "auto":
        return ["ollama", "gemini"] if GEMINI_KEY else ["ollama"]

    return ["ollama"]


def available_providers() -> list:
    """Danh sách cho giao diện dựng menu chọn model."""
    return [
        {
            "id": "ollama",
            "label": f"Qwen · {OLLAMA_MODEL}",
            "model": OLLAMA_MODEL,
            "ready": True,
            "note": "Chạy trên máy, câu hỏi không rời khỏi máy.",
        },
        {
            "id": "gemini",
            "label": f"Gemini · {GEMINI_MODEL}",
            "model": GEMINI_MODEL,
            "ready": gemini_ready(),
            "note": "Cần mạng; nội dung câu hỏi được gửi tới Google."
                    if gemini_ready() else "Cần GEMINI_API_KEY trong .env.",
        },
        {
            "id": "shopdonk",
            "label": f"ShopDonk · {SHOPDONK_MODEL}",
            "model": SHOPDONK_MODEL,
            "ready": shopdonk_ready(),
            "note": "Cần mạng; câu hỏi và ngữ cảnh RAG được gửi tới ShopDonk."
                    if shopdonk_ready() else "Cần SHOPDONK_API_KEY và SHOPDONK_MODEL trong .env.",
        },
    ]


def chain_for(provider: str | None) -> list:
    """Thứ tự provider thử cho một lựa chọn cụ thể từ giao diện.

    Chọn thẳng một provider thì dùng đúng nó, không âm thầm chuyển sang model
    khác — người dùng đang muốn so sánh, đổi ngầm sẽ làm kết quả vô nghĩa.
    """
    if provider in ("ollama", "gemini", "shopdonk"):
        return [provider]
    return provider_chain()


# ---------------------------------------------------------------- Ollama

def ollama_endpoint() -> str:
    """Địa chỉ Ollama đang dùng (để báo lỗi cho người dùng cuối)."""
    return _env("OLLAMA_BASE_URL", _env("OLLAMA_HOST", "http://127.0.0.1:11434"))


def ollama_hint(exc: Exception) -> str:
    """Đổi lỗi thô của thư viện thành hướng dẫn dễ hiểu (Windows + Docker)."""
    msg = str(exc).lower()
    endpoint = ollama_endpoint()
    if ("connection" in msg or "refused" in msg or "failed to connect" in msg
            or "timed out" in msg or "timeout" in msg):
        return (f"Ollama chưa chạy trên Windows (đang gọi {endpoint}).\n"
                "Cách sửa:\n"
                "1. Mở PowerShell và chạy: ollama serve\n"
                "2. Kiểm tra model: ollama list")
    if "not found" in msg or "no such model" in msg or "pull" in msg:
        return (f"Chưa có model {OLLAMA_MODEL} trên Ollama.\n"
                f"Cách sửa: ollama pull {OLLAMA_MODEL}")
    return f"Lỗi khi gọi Ollama tại {endpoint}: {exc}"


def _ollama_chat(messages, temperature, max_tokens, num_ctx, model=None) -> str:
    try:
        resp = ollama.chat(
            model=model or OLLAMA_MODEL,
            messages=messages,
            think=False,
            keep_alive=KEEP_ALIVE,
            options={
                "temperature": temperature,
                "num_ctx": num_ctx,
                "num_predict": max_tokens,
            },
        )
    except Exception as exc:  # lỗi mạng/model -> hướng dẫn dễ hiểu
        raise RuntimeError(ollama_hint(exc)) from exc
    return resp["message"]["content"]


def _ollama_stream(messages, temperature, max_tokens, num_ctx, model=None):
    t0 = time.perf_counter()
    ttft = None
    try:
        stream = ollama.chat(
            model=model or OLLAMA_MODEL,
            messages=messages,
            think=False,
            stream=True,
            keep_alive=KEEP_ALIVE,
            options={
                "temperature": temperature,
                "num_ctx": num_ctx,
                "num_predict": max_tokens,
            },
        )
    except Exception as exc:
        raise RuntimeError(ollama_hint(exc)) from exc
    stats = {}
    for chunk in stream:
        piece = chunk["message"]["content"]
        if piece:
            if ttft is None:
                ttft = time.perf_counter() - t0
            yield "token", piece
        if getattr(chunk, "done", False):
            stats = {
                "prompt_tokens": getattr(chunk, "prompt_eval_count", None),
                "gen_tokens": getattr(chunk, "eval_count", None),
                "prompt_s": round((getattr(chunk, "prompt_eval_duration", 0) or 0) / 1e9, 1),
                "gen_s": round((getattr(chunk, "eval_duration", 0) or 0) / 1e9, 1),
            }
    stats.update(model=model or OLLAMA_MODEL, provider="ollama",
                 ttft_s=round(ttft, 2) if ttft is not None else None,
                 total_s=round(time.perf_counter() - t0, 1))
    yield "stats", stats


# ---------------------------------------------------------------- Gemini

def _gemini_client_get():
    global _gemini_client
    if not GEMINI_KEY:
        raise RuntimeError(
            "Chưa có GEMINI_API_KEY. Đặt biến môi trường rồi chạy lại, "
            "hoặc dùng LLM_PROVIDER=ollama.")
    if _gemini_client is None:
        try:
            from google import genai      # import muộn: không bắt buộc cài
        except ImportError as exc:
            raise RuntimeError(
                "Chưa cài SDK Gemini. Chạy: .venv/bin/pip install google-genai"
            ) from exc
        _gemini_client = genai.Client(api_key=GEMINI_KEY)
    return _gemini_client


# Gemini 2.5 dùng thinking_budget, Gemini 3.x/4 dùng thinking_level: hai API khác
# nhau và model sẽ báo lỗi nếu gửi sai. Đoán theo tên model, đoán sai thì tự đổi
# và thử lại một lần (xem _THINK_FALLBACK).
_THINK_STYLE: dict = {}


def _think_style(model: str) -> str:
    if model not in _THINK_STYLE:
        _THINK_STYLE[model] = "budget" if re.match(r"gemini-2\.", model) else "level"
    return _THINK_STYLE[model]


def _thinking_cfg(types, model: str):
    if GEMINI_THINKING == "auto":
        return None
    if _think_style(model) == "budget":
        return types.ThinkingConfig(thinking_budget=0 if GEMINI_THINKING == "off" else 512)
    return types.ThinkingConfig(
        thinking_level="MINIMAL" if GEMINI_THINKING == "off" else "LOW")


def _is_thinking_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return "thinking" in text and ("invalid" in text or "unsupported" in text
                                   or "not supported" in text)


def _flip_think_style(model: str) -> None:
    _THINK_STYLE[model] = "level" if _think_style(model) == "budget" else "budget"


def _gemini_payload(messages, temperature, max_tokens, model=None):
    """Đổi messages kiểu OpenAI sang (system_instruction, contents, config)."""
    from google.genai import types

    system = " ".join(m["content"] for m in messages if m["role"] == "system").strip()
    turns = [m for m in messages if m["role"] != "system"]
    if len(turns) == 1 and turns[0]["role"] == "user":
        contents = turns[0]["content"]
    else:
        contents = [
            types.Content(
                role="model" if t["role"] == "assistant" else "user",
                parts=[types.Part(text=t["content"])],
            )
            for t in turns
        ]
    cfg = types.GenerateContentConfig(
        temperature=temperature,
        max_output_tokens=max_tokens,
        system_instruction=system or None,
        thinking_config=_thinking_cfg(types, model) if model else None,
    )
    return contents, cfg


def _gemini_chat(messages, temperature, max_tokens, num_ctx=None, model=None) -> str:
    client = _gemini_client_get()
    name = model or GEMINI_MODEL
    for attempt in (0, 1):
        contents, cfg = _gemini_payload(messages, temperature, max_tokens, name)
        try:
            resp = client.models.generate_content(
                model=name, contents=contents, config=cfg)
        except Exception as exc:                  # noqa: BLE001
            if attempt == 0 and _is_thinking_error(exc):
                _flip_think_style(name)
                continue
            raise
        text = (getattr(resp, "text", None) or "").strip()
        if not text:
            # Không có chữ nào: thường do suy luận ăn hết max_output_tokens
            raise RuntimeError(
                f"{name} trả về rỗng (có thể do thinking chiếm hết max_output_tokens="
                f"{max_tokens}). Thử GEMINI_THINKING=off hoặc tăng max_tokens.")
        return text


def _gemini_stream(messages, temperature, max_tokens, num_ctx=None, model=None):
    client = _gemini_client_get()
    name = model or GEMINI_MODEL
    t0 = time.perf_counter()
    ttft = None
    usage = None
    stream = None
    for attempt in (0, 1):
        contents, cfg = _gemini_payload(messages, temperature, max_tokens, name)
        try:
            # Lấy chunk đầu để lỗi tham số lộ ra ngay, rồi nối phần CÒN LẠI
            # của cùng iterator (không được tạo iterator mới, sẽ mất các chunk sau).
            it = iter(client.models.generate_content_stream(
                model=name, contents=contents, config=cfg))
            first = next(it, None)
            stream = itertools.chain([first], it) if first is not None else it
            break
        except Exception as exc:                  # noqa: BLE001
            if attempt == 0 and _is_thinking_error(exc):
                _flip_think_style(name)
                continue
            raise
    for chunk in stream:
        text = getattr(chunk, "text", None)
        if text:
            if ttft is None:
                ttft = time.perf_counter() - t0
            yield "token", text
        # usage_metadata chỉ đầy đủ ở chunk cuối
        if getattr(chunk, "usage_metadata", None):
            usage = chunk.usage_metadata
    yield "stats", {
        "prompt_tokens": getattr(usage, "prompt_token_count", None),
        "gen_tokens": getattr(usage, "candidates_token_count", None),
        "prompt_s": None,       # Gemini không trả thời gian, chỉ có tổng
        "gen_s": round(time.perf_counter() - t0, 1),
        "model": model or GEMINI_MODEL,
        "provider": "gemini",
        "ttft_s": round(ttft, 2) if ttft is not None else None,
        "total_s": round(time.perf_counter() - t0, 1),
    }

# ---------------------------------------------------------------- ShopDonk

def _shopdonk_client():
    if not shopdonk_ready():
        raise RuntimeError("Cần cấu hình SHOPDONK_API_KEY và SHOPDONK_MODEL trong .env.")
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError("Chưa cài openai. Hãy build lại backend.") from exc
    return OpenAI(
        api_key=SHOPDONK_API_KEY,
        base_url=SHOPDONK_BASE_URL,
        timeout=60.0,
        max_retries=1,
    )


def _shopdonk_error(exc: Exception) -> str:
    """Không đưa nội dung lỗi từ gateway (có thể chứa dữ liệu/key) ra giao diện."""
    status = getattr(exc, "status_code", None)
    hints = {
        400: "Kiểm tra Model ID và các tham số Chat Completions.",
        401: "API Key không hợp lệ hoặc đã hết hạn.",
        402: "Kiểm tra số dư và gói dịch vụ.",
        403: "API Key không có quyền sử dụng model này.",
        404: "Kiểm tra SHOPDONK_BASE_URL và SHOPDONK_MODEL.",
        429: "Đã đạt giới hạn API; thử lại sau.",
    }
    if status is not None:
        return f"ShopDonk HTTP {status}: {hints.get(status, 'Kiểm tra dịch vụ ShopDonk và thử lại.')}"
    if not shopdonk_ready():
        return "Cần cấu hình SHOPDONK_API_KEY và SHOPDONK_MODEL trong .env."
    if isinstance(exc, _ShopDonkEmptyResponse):
        return "ShopDonk không trả về văn bản; kiểm tra model và giới hạn token."
    if isinstance(exc, RuntimeError) and str(exc) == "Chưa cài openai. Hãy build lại backend.":
        return str(exc)
    return f"Không gọi được ShopDonk ({type(exc).__name__}); kiểm tra kết nối và cấu hình."


class _ShopDonkEmptyResponse(RuntimeError):
    pass


def _shopdonk_chat(messages, temperature, max_tokens, num_ctx=None, model=None) -> str:
    with _shopdonk_client() as client:
        response = client.chat.completions.create(
            model=model or SHOPDONK_MODEL,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        text = response.choices[0].message.content if response.choices else None
        if not text or not text.strip():
            raise _ShopDonkEmptyResponse()
        return text


def _shopdonk_stream(messages, temperature, max_tokens, num_ctx=None, model=None):
    t0 = time.perf_counter()
    ttft = None
    usage = None
    with _shopdonk_client() as client:
        with client.chat.completions.create(
            model=model or SHOPDONK_MODEL,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=True,
        ) as stream:
            for chunk in stream:
                usage = getattr(chunk, "usage", None) or usage
                if not chunk.choices:
                    continue
                text = getattr(chunk.choices[0].delta, "content", None)
                if text:
                    if ttft is None:
                        ttft = time.perf_counter() - t0
                    yield "token", text
    if ttft is None:
        raise _ShopDonkEmptyResponse()
    elapsed = round(time.perf_counter() - t0, 1)
    yield "stats", {
        "provider": "shopdonk",
        "model": model or SHOPDONK_MODEL,
        "prompt_tokens": getattr(usage, "prompt_tokens", None),
        "gen_tokens": getattr(usage, "completion_tokens", None),
        "prompt_s": None,
        "gen_s": elapsed,
        "ttft_s": round(ttft, 2),
        "total_s": elapsed,
    }


def _provider_error(provider: str, exc: Exception) -> str:
    if provider == "shopdonk":
        return _shopdonk_error(exc)
    return f"{type(exc).__name__}: {exc}"


# ---------------------------------------------------------------- Công khai


def chat(messages, temperature: float = 0.2, max_tokens: int = 400,
         num_ctx: int = DEFAULT_NUM_CTX, model: str | None = None,
         fast: bool = False, provider: str | None = None) -> str:
    """Gọi LLM không streaming, trả về chuỗi trả lời."""

    last = None
    for prov in chain_for(provider):
        try:
            if prov == "shopdonk":
                return _shopdonk_chat(
                    messages, temperature, max_tokens, num_ctx, model
                )

            if prov == "gemini":
                return _gemini_chat(
                    messages, temperature, max_tokens, num_ctx,
                    model or (GEMINI_MODEL_FAST if fast else None)
                )

            return _ollama_chat(
                messages, temperature, max_tokens, num_ctx, model
            )

        except Exception as exc:
            last = _provider_error(prov, exc)
            LAST_ERROR.update(provider=prov, error=last)

    raise RuntimeError(f"Không gọi được LLM nào: {last}")




def chat_stream(messages, temperature: float = 0.2, max_tokens: int = 400,
                num_ctx: int = DEFAULT_NUM_CTX,
                model: str | None = None,
                provider: str | None = None) -> Iterator:
    """Sinh dần: yield ("token", str) rồi cuối cùng ("stats", dict).

    Chỉ chuyển provider khi lỗi xảy ra TRƯỚC token đầu tiên.
    """
    chain = chain_for(provider)
    for idx, prov in enumerate(chain):
        started = False
        try:
            if prov == "shopdonk":
                gen = _shopdonk_stream(
                    messages, temperature, max_tokens, num_ctx, model
                )
            elif prov == "gemini":
                gen = _gemini_stream(
                    messages, temperature, max_tokens, num_ctx, model
                )
            else:
                gen = _ollama_stream(
                    messages, temperature, max_tokens, num_ctx, model
                )

            for kind, val in gen:
                if kind == "token":
                    started = True
                yield kind, val
            return

        except Exception as exc:
            LAST_ERROR.update(
                provider=prov,
                error=_provider_error(prov, exc)
            )
            if started or idx == len(chain) - 1:
                yield "stats", {
                    "provider": prov,
                    "model": model or current_model(prov),
                    "error": LAST_ERROR["error"]
                }
                return


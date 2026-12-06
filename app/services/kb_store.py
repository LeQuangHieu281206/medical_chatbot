"""Nguồn cấu hình duy nhất cho collection ChromaDB và con trỏ phiên bản.

`topic_filter`, `pipeline`, `ingest_kb`, `ingest_vimedaqa` đều lấy tên collection
từ đây để không tự ghép chuỗi ở từng module.

Thứ tự ưu tiên khi xác định collection đang dùng:

1. biến môi trường (`KB_COLLECTION` / `KB_ENCY_COLLECTION`) — dùng khi thí nghiệm;
2. file con trỏ `app/db/active_<kind>.json` do ingestion ghi lúc activate;
3. mặc định trong `DEFAULT`.

Ghi con trỏ: ghi file tạm cùng thư mục rồi `os.replace()` nên không có trạng thái
nửa chừng. Đọc con trỏ diễn ra lúc import module, vì vậy sau khi activate cần khởi
động lại tiến trình server để dùng collection mới.

Module này chỉ đọc/ghi file: không import model, ChromaDB hay mạng.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path

# Cho phép đổi chỗ đặt ChromaDB (Docker mount read-only). Mặc định giữ nguyên
# đường dẫn tương đối như trước nên chạy local không cần cấu hình gì.
DB_PATH = os.getenv("CHROMA_DB_PATH", "app/db/chroma_db")
_DB_DIR = Path(DB_PATH).parent
# Dấu model đã dùng để nhúng KB. Ghi lúc nạp KB thành công; đọc lúc truy vấn để
# phát hiện trường hợp KB cũ bị dùng với model mới (vector lệch, truy xuất rác).
EMBED_STAMP = _DB_DIR / "embed_model.txt"
EMBED_MODEL = os.getenv("EMBED_MODEL", "intfloat/multilingual-e5-small")

# "kb" là kho hỏi đáp; "ency" là kho bách khoa (bài viết y khoa). Hai kho độc lập:
# đổi KB_COLLECTION không được làm đổi tên kho bách khoa.
DEFAULT = {"kb": "medical_kb_v3", "ency": "medical_kb_vimedaqa"}
ENV_VAR = {"kb": "KB_COLLECTION", "ency": "KB_ENCY_COLLECTION"}
KINDS = ("kb", "ency")

_NAME_MAX = 63                      # giới hạn tên collection của ChromaDB
_BUILD_SUFFIX_RE = re.compile(r"__build_\d{8}_\d{6}$")


def manifest_path(kind: str) -> Path:
    """Đường dẫn file con trỏ phiên bản đang dùng của một loại kho."""
    if kind not in DEFAULT:
        raise ValueError(f"kind không hợp lệ: {kind!r} (chỉ nhận {KINDS})")
    return _DB_DIR / f"active_{kind}.json"


def read_manifest(kind: str) -> dict:
    """Đọc con trỏ; trả {} nếu chưa có hoặc file hỏng (không làm sập ứng dụng)."""
    path = manifest_path(kind)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_manifest(kind: str, data: dict) -> None:
    """Ghi con trỏ nguyên tử: file tạm cùng thư mục rồi os.replace()."""
    path = manifest_path(kind)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def active_name(kind: str) -> str:
    """Tên collection đang dùng: env → con trỏ → mặc định."""
    source, name = config(kind)
    return name


def config(kind: str) -> tuple[str, str]:
    """Nguồn cấu hình đang quyết định tên collection: (nguồn, tên).

    Nguồn là "env", "pointer" hoặc "default". Dùng để phân biệt collection vừa
    activate với collection runtime thực sự đọc khi biến môi trường đang được đặt.
    """
    env = os.getenv(ENV_VAR[kind], "").strip()
    if env:
        return "env", env
    active = read_manifest(kind).get("active")
    if isinstance(active, str) and active.strip():
        return "pointer", active.strip()
    return "default", DEFAULT[kind]


def config_source(kind: str) -> str:
    """Chỉ trả về nguồn cấu hình: "env" | "pointer" | "default"."""
    return config(kind)[0]


def active_embed_model(kind: str) -> str:
    """Model nhúng ghi trong con trỏ, nếu con trỏ đang trỏ đúng collection active.

    Trả "" khi không có hoặc con trỏ đang bị env ghi đè sang collection khác — khi
    đó model của con trỏ không nói gì về collection runtime đang đọc.
    """
    manifest = read_manifest(kind)
    active = manifest.get("active")
    if not isinstance(active, str) or active.strip() != active_name(kind):
        return ""
    model = manifest.get("embed_model")
    return model.strip() if isinstance(model, str) else ""


def active_base(kind: str) -> str:
    """Tên base (bỏ hậu tố build) của kho đang dùng, để đặt tên bản staging."""
    base = read_manifest(kind).get("base")
    if isinstance(base, str) and base.strip():
        return base.strip()
    return _BUILD_SUFFIX_RE.sub("", active_name(kind)) or DEFAULT[kind]


def build_name(base: str, ts: datetime | None = None) -> str:
    """Tên collection staging duy nhất: `<base>__build_YYYYmmdd_HHMMSS`."""
    stamp = (ts or datetime.now()).strftime("%Y%m%d_%H%M%S")
    suffix = f"__build_{stamp}"
    return _safe(base)[: _NAME_MAX - len(suffix)] + suffix


def is_active_name(name: str) -> bool:
    """Tên này có đang là collection runtime của kho nào không (kb hoặc ency).

    Dùng để chặn script cũ xoá nhầm collection đang phục vụ.
    """
    return any(active_name(kind) == name for kind in DEFAULT)


def is_build_name(name: str) -> bool:
    """True nếu tên là collection staging do ingestion tạo."""
    return bool(_BUILD_SUFFIX_RE.search(name or ""))


def _safe(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", (name or "").strip())
    return cleaned.strip("._-") or "kb"

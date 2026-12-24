import os
import threading
from collections import OrderedDict
from dataclasses import dataclass

import re
import unicodedata

from app.services import kb_store, llm

DB_PATH = kb_store.DB_PATH
# Dấu model đã dùng để nhúng KB. Ghi lúc nạp KB thành công; đọc lúc truy vấn để
# phát hiện trường hợp KB cũ bị dùng với model mới (vector lệch, truy xuất rác).
EMBED_STAMP = kb_store.EMBED_STAMP
# Mặc định dùng bản đã bổ sung vaccine/dinh dưỡng (medical_kb_v3). Muốn quay lại
# bản cũ thì chạy: KB_COLLECTION=medical_kb .venv/bin/python app/api/server.py
# Tên do kb_store quyết định: env → con trỏ active_kb.json → mặc định.
COLLECTION = kb_store.active_name("kb")
# Kho bách khoa (bài viết y khoa) là collection RIÊNG, không phụ thuộc phiên bản KB.
# Trước đây pipeline tự ghép f"{COLLECTION}_vimedaqa" nên khi đổi KB sang v3 thì
# thành "medical_kb_v3_vimedaqa" — không tồn tại, mất toàn bộ bài bách khoa.
ENCY_COLLECTION = kb_store.active_name("ency")
# Model nhúng: ĐỔI ĐƯỢC bằng env, nhưng đổi model thì PHẢI nạp lại toàn bộ KB và
# hiệu chuẩn lại PASS_MAX/REJECT_MIN (mỗi model có thang khoảng cách khác nhau).
EMBED_MODEL = kb_store.EMBED_MODEL
LLM_MODEL = llm.OLLAMA_MODEL      # giữ tên cũ cho code/test đang import

PASS_MAX = float(os.getenv("TOPIC_PASS_MAX", "0.12"))   # <= : chắc chắn là y tế
REJECT_MIN = float(os.getenv("TOPIC_REJECT_MIN", "0.14"))  # > : chắc chắn ngoài chủ đề

ANIMAL_PATTERN = re.compile(
    r"\b(chó|mèo|thú cưng|thú y|vật nuôi|gà|vịt|heo|lợn|trâu|bò|ngựa|cá cảnh|chim cảnh|cây trồng)\b",
    re.IGNORECASE,
)

CLASSIFIER_PROMPT = (
    "Bạn là bộ phân loại chủ đề. Chỉ trả lời đúng một từ: YES hoặc NO.\n"
    "YES nếu câu hỏi thuộc lĩnh vực sức khoẻ, y tế, bệnh tật, thuốc, vaccine, "
    "hoặc dinh dưỡng và vận động liên quan đến sức khoẻ của con người.\n"
    "NO với mọi chủ đề khác (giải trí, công nghệ, tài chính, nấu ăn, thú y, truyện phim...)."
)


# Nhớ vector của câu hỏi: pipeline encode cùng một câu hai lần (một lần để lọc
# chủ đề, một lần để truy xuất). Cache nhỏ, khoá theo (model, chuỗi) nên không
# trộn vector của hai model khác nhau và không phình theo thời gian.
QUERY_CACHE_MAX = 128
_query_cache: "OrderedDict[tuple[str, str], list[float]]" = OrderedDict()
_query_cache_lock = threading.Lock()


def _model_id(embedder) -> str:
    """Tên model để khoá cache; thiếu thì dùng model đang cấu hình."""
    return str(getattr(embedder, "model_name_or_path", "") or EMBED_MODEL)


def encode_query(embedder, text: str) -> list[float]:
    """Vector của `text` cho truy vấn (tiền tố "query: "), có nhớ tạm.

    Chuỗi được dùng nguyên trạng làm khoá, nên câu đã chuẩn hoá khác câu thô sẽ
    được tính riêng (không trả nhầm vector). Kết quả giống hệt
    `embedder.encode([f"query: {text}"], normalize_embeddings=True).tolist()[0]`.
    """
    key = (_model_id(embedder), text)
    with _query_cache_lock:
        hit = _query_cache.get(key)
        if hit is not None:
            _query_cache.move_to_end(key)
            return hit
    vec = embedder.encode([f"query: {text}"],
                          normalize_embeddings=True).tolist()[0]
    with _query_cache_lock:
        _query_cache[key] = vec
        while len(_query_cache) > QUERY_CACHE_MAX:
            _query_cache.popitem(last=False)
    return vec


def clear_query_cache() -> None:
    """Xoá cache (dùng khi đổi model hoặc trong test)."""
    with _query_cache_lock:
        _query_cache.clear()


@dataclass
class TopicResult:
    allowed: bool
    distance: float
    zone: str    # "pass", "grey" hoặc "reject"
    reason: str


class TopicFilter:
    def __init__(self, embedder=None, collection=None):
        if embedder is None:
            # Nạp model nhúng tại đây, không phải lúc import module.
            from sentence_transformers import SentenceTransformer
            embedder = SentenceTransformer(EMBED_MODEL)
        if collection is None:
            import chromadb
            collection = chromadb.PersistentClient(
                path=DB_PATH
            ).get_collection(COLLECTION)
        self.embedder = embedder
        self.collection = collection
        self.model_mismatch = self._check_embed_model()

    def _check_embed_model(self) -> str | None:
        """Cảnh báo nếu KB được nhúng bằng model KHÁC model đang cấu hình.

        Lỗi này không gây exception — vector vẫn "chạy" nhưng truy xuất ra rác,
        nên phải kiểm tra tường minh. Nguồn theo thứ tự: metadata của chính
        collection → con trỏ active (ingest_kb ghi cùng lúc activate) → file
        embed_model.txt cũ. Metadata từng collection là nguồn đúng nhất; file dấu
        chỉ còn là phương án cuối cho collection cũ.
        """
        try:
            built = (self.collection.metadata or {}).get("embed_model")
        except Exception:
            built = None
        if not built:
            built = kb_store.active_embed_model("kb") or None
        if not built:
            try:
                built = EMBED_STAMP.read_text(encoding="utf-8").strip() or None
            except Exception:
                built = None
        if not built or built == EMBED_MODEL:
            return None
        msg = (f"KB [{COLLECTION}] được nhúng bằng '{built}' nhưng đang cấu hình "
               f"'{EMBED_MODEL}'. Truy xuất sẽ sai. Nạp lại KB hoặc đặt "
               f"EMBED_MODEL={built}.")
        print(f"[topic_filter] CẢNH BÁO: {msg}")
        return msg

    def _top1_distance(self, query: str) -> float:
        emb = [encode_query(self.embedder, query)]
        res = self.collection.query(query_embeddings=emb, n_results=1)
        return res["distances"][0][0]

    def _ask_llm(self, query: str, provider: str | None = None) -> bool:
        try:
            text = llm.chat(
                [
                    {"role": "system", "content": CLASSIFIER_PROMPT},
                    {"role": "user", "content": query},
                ],
                temperature=0,
                max_tokens=8,
                fast=True,          # phân loại chỉ cần model rẻ, đừng dùng model lớn
                **({"provider": provider} if provider else {}),
            )
            return text.strip().upper().startswith("YES")
        except Exception as e:
            print("Lỗi gọi LLM phân loại:", e)
            return False  # lỗi thì từ chối cho an toàn

    def check(self, query: str, provider: str | None = None) -> TopicResult:
        query = unicodedata.normalize("NFC", query)
        d = self._top1_distance(query)
        if d > REJECT_MIN:
            return TopicResult(False, d, "reject", "xa dữ liệu y tế")
        if d <= PASS_MAX and not ANIMAL_PATTERN.search(query):
            return TopicResult(True, d, "pass", "gần dữ liệu y tế")
        ok = self._ask_llm(query, provider=provider) if provider else self._ask_llm(query)
        zone = "grey" if d > PASS_MAX else "animal"
        return TopicResult(ok, d, zone, "LLM phân loại: " + ("YES" if ok else "NO"))
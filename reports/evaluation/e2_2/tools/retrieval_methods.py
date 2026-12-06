"""Ba cách lấy tài liệu dùng chung cho E2.2 (chỉ đọc, không đổi production).

- `dense_cap`: dense theo **đúng thứ tự production** (bách khoa trước, hỏi đáp
  sau) nhưng cho phép tới `limit` tài liệu. Đây là bản sửa của "dense5" ở E2.1:
  bản đó gộp hai collection theo khoảng cách nên đã đổi top-1 ở 45/50 câu.
- `expand_cap`: Parent Expansion production (`_encyc_docs`) + tài liệu hỏi đáp.
- `hybrid_cap`: nguyên `_retrieve_hybrid` (dense POOL + BM25 + RRF, quota 2+3).

Không tham số nào của production bị sửa; chỉ dùng các hàm sẵn có.
"""
from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services import hybrid, pipeline  # noqa: E402


def doc_key(doc: dict) -> tuple:
    return ((doc.get("link") or "").strip().rstrip("/"),
            (doc.get("question") or "").strip()[:120])


def unique_docs(docs: list) -> list:
    seen, out = set(), []
    for d in docs:
        k = doc_key(d)
        if k in seen:
            continue
        seen.add(k)
        out.append(d)
    return out


def dense_cap(bot, emb: list, limit: int = 5) -> list:
    """Dense thứ tự production: bách khoa trước, rồi hỏi đáp, cắt `limit`."""
    docs = []
    if bot.encyc is not None:
        docs += bot._query(bot.encyc, emb, limit, max_chars=pipeline.MAX_DOC_CHARS)
    docs += bot._query(bot.collection, emb, limit,
                       max_chars=pipeline.MAX_QA_CHARS, is_qa=True)
    return bot._fit_budget(unique_docs(docs)[:limit])


def expand_cap(bot, emb: list, limit: int = 5) -> list:
    """Parent Expansion production trước, rồi hỏi đáp (giữ thứ tự production)."""
    docs = []
    if bot.encyc is not None:
        docs += bot._encyc_docs(emb)
    docs += bot._query(bot.collection, emb, hybrid.POOL,
                       max_chars=pipeline.MAX_QA_CHARS, is_qa=True)
    return bot._fit_budget(unique_docs(docs)[:limit])


def hybrid_cap(bot, query: str, emb: list, limit: int = 5) -> list:
    return bot._fit_budget(bot._retrieve_hybrid(query, emb)[:limit])


METHODS = {
    "A_dense5": lambda bot, q, emb: dense_cap(bot, emb, 5),
    "B_expand5": lambda bot, q, emb: expand_cap(bot, emb, 5),
    "C_hybrid5": lambda bot, q, emb: hybrid_cap(bot, q, emb, 5),
}

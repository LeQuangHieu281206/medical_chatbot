"""Hai đường truy xuất của pipeline (hạng mục #7).

Mục đích: chốt lại hành vi thật của `retrieve()` để test parent-expansion không
đo nhầm. Dùng collection và embedder giả — không nạp model, không mở ChromaDB.

Thiết kế hiện tại (theo lịch sử git):
- `expand` (parent expansion: lấy thêm các mục cùng bài bách khoa) ra đời trước
  hybrid retrieval và chỉ áp dụng cho **đường dense**.
- Hybrid retrieval (mặc định bật) cố ý thay cách chọn bài bách khoa bằng bể ứng
  viên rộng + BM25-RRF, nên nó không đi qua `_encyc_docs` và bỏ qua `expand`.
  Test ở đây chốt đúng điều đó; nếu sau này hybrid hỗ trợ expansion thì phải
  sửa test này một cách có chủ đích.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services import hybrid, pipeline  # noqa: E402


class FakeEmbedder:
    model_name_or_path = "fake-embedder"

    def __init__(self):
        self.calls: list[list[str]] = []

    def encode(self, texts, normalize_embeddings=True):  # noqa: ARG002
        self.calls.append(list(texts))
        return SimpleNamespace(tolist=lambda: [[0.1, 0.2, 0.3] for _ in texts])


class FakeCollection:
    """Trả tài liệu theo thứ tự đã cho, lọc theo `where`, ghi lại lời gọi."""

    def __init__(self, docs):
        self.docs = docs
        self.calls: list[dict] = []

    def query(self, query_embeddings, n_results, where=None, include=None):  # noqa: ARG002
        self.calls.append({"n": n_results, "where": where})
        picked = [
            d for d in self.docs
            if not where or all(d["meta"].get(k) == v for k, v in where.items())
        ][:n_results]
        return {
            "documents": [[d["text"] for d in picked]],
            "metadatas": [[d["meta"] for d in picked]],
            "distances": [[d["distance"] for d in picked]],
        }


def doc(text, link="", distance=0.05, question=None, source="bachkhoa"):
    return {
        "text": text,
        "distance": distance,
        "meta": {"question": question or text[:20], "link": link, "source": source},
    }


def make_bot(encyc_docs=None, qa_docs=None):
    bot = pipeline.MedicalChatbot.__new__(pipeline.MedicalChatbot)
    bot.embedder = FakeEmbedder()
    bot.encyc = FakeCollection(encyc_docs) if encyc_docs is not None else None
    bot.collection = FakeCollection(qa_docs or [])
    return bot


ARTICLE_A = [
    doc("A mục 1", link="a", distance=0.05),
    doc("A mục 2", link="a", distance=0.06),
    doc("A mục 3", link="a", distance=0.09),
]
ARTICLE_B = [doc("B mục 1", link="b", distance=0.20)]
QA_DOCS = [doc(f"QA {i}", link="", distance=0.1 + i / 100, source="hoidap")
           for i in range(5)]


class DenseRetrievalTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(pipeline, "HYBRID_RETRIEVAL", False)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.bot = make_bot(ARTICLE_A + ARTICLE_B, QA_DOCS)

    def test_expand_pulls_other_sections_of_same_article(self):
        docs = self.bot.retrieve("cúm", [], expand=True)
        texts = [d["text"] for d in docs]
        self.assertIn("A mục 1", texts)
        self.assertIn("A mục 2", texts)
        self.assertIn("A mục 3", texts)
        self.assertNotIn("B mục 1", texts, "bài chính đã đủ mục thì không lấy bài khác")
        # Truy vấn mở rộng phải lọc theo đúng bài chính.
        where_calls = [c["where"] for c in self.bot.encyc.calls if c["where"]]
        self.assertEqual(where_calls, [{"link": "a"}])
        self.assertTrue(any(d["source"] == "hoidap" for d in docs),
                        "vẫn phải có tài liệu kho hỏi đáp")

    def test_without_expand_uses_quota_and_no_link_filter(self):
        docs = self.bot.retrieve("cúm", [], expand=False)
        self.assertEqual(len(docs), pipeline.QUOTA_ENCYC + pipeline.QUOTA_QA)
        self.assertTrue(all(c["where"] is None for c in self.bot.encyc.calls))
        self.assertEqual(self.bot.encyc.calls[0]["n"], pipeline.QUOTA_ENCYC)

    def test_expand_drops_far_sections_then_falls_back_to_other_article(self):
        encyc = [
            doc("A mục 1", link="a", distance=0.05),
            doc("A mục xa", link="a", distance=0.30),
            doc("B mục 1", link="b", distance=0.20),
        ]
        bot = make_bot(encyc, QA_DOCS)
        docs = bot.retrieve("cúm", [], expand=True)
        texts = [d["text"] for d in docs]
        self.assertNotIn("A mục xa", texts, "mục quá xa bị loại theo SECTION_MAX_DISTANCE")
        # Bài chính chỉ còn 1 mục nên lấy thêm một bài khác.
        self.assertIn("B mục 1", texts)

    def test_expand_keeps_two_near_sections_without_other_article(self):
        encyc = [
            doc("A mục 1", link="a", distance=0.05),
            doc("A mục gần", link="a", distance=0.08),
            doc("B mục 1", link="b", distance=0.20),
        ]
        docs = make_bot(encyc, QA_DOCS).retrieve("cúm", [], expand=True)
        texts = [d["text"] for d in docs]
        self.assertIn("A mục gần", texts)
        self.assertNotIn("B mục 1", texts, "đã đủ 2 mục cùng bài thì không cần bài khác")

    def test_no_duplicate_document_in_context(self):
        docs = self.bot.retrieve("cúm", [], expand=True)
        texts = [d["text"] for d in docs]
        self.assertEqual(len(texts), len(set(texts)))

    def test_budget_still_applies_with_expansion(self):
        encyc = [doc("A " + "x" * 400, link="a", distance=0.05),
                 doc("A " + "y" * 400, link="a", distance=0.06)]
        bot = make_bot(encyc, [doc("Q " + "z" * 400, distance=0.2, source="hoidap")])
        with mock.patch.object(pipeline, "MAX_CONTEXT_CHARS", 500):
            docs = bot.retrieve("cúm", [], expand=True)
        self.assertLessEqual(sum(len(d["text"]) for d in docs), 500)

    def test_no_encyc_collection_uses_top_k_qa_docs(self):
        bot = make_bot(None, QA_DOCS)
        docs = bot.retrieve("cúm", [], expand=True)
        self.assertEqual(len(docs), pipeline.TOP_K)
        self.assertEqual(bot.collection.calls[0]["n"], pipeline.TOP_K)


class HybridRetrievalTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(pipeline, "HYBRID_RETRIEVAL", True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.bot = make_bot(ARTICLE_A + ARTICLE_B, QA_DOCS)

    def test_hybrid_pool_then_quota(self):
        docs = self.bot.retrieve("cúm", [], expand=True)
        self.assertEqual(len(docs),
                         pipeline.HYBRID_QUOTA_ENCYC + pipeline.HYBRID_QUOTA_QA)
        self.assertEqual(self.bot.encyc.calls[0]["n"], hybrid.POOL)
        self.assertEqual(self.bot.collection.calls[0]["n"], hybrid.POOL)

    def test_hybrid_does_not_repeat_documents(self):
        docs = self.bot.retrieve("cúm", [], expand=True)
        texts = [d["text"] for d in docs]
        self.assertEqual(len(texts), len(set(texts)))

    def test_hybrid_keeps_metadata_and_order_is_fused(self):
        docs = self.bot.retrieve("cúm", [], expand=True)
        for d in docs:
            self.assertIn("question", d)
            self.assertIn("link", d)
            self.assertIn("distance", d)
            self.assertIn("source", d)
        # Hai tài liệu bách khoa đầu phải là kết quả của fuse() trên bể dense,
        # không phải thứ tự dense thuần.
        pool = pipeline._clip  # noqa: F841 - chỉ để đọc hằng số bên dưới
        encyc_pool = [d for d in (ARTICLE_A + ARTICLE_B)][:hybrid.POOL]
        expected = hybrid.fuse(
            "cúm", [d["text"] for d in encyc_pool],
            [d["distance"] for d in encyc_pool])[:pipeline.HYBRID_QUOTA_ENCYC]
        self.assertEqual([d["text"] for d in docs[:pipeline.HYBRID_QUOTA_ENCYC]],
                         [encyc_pool[i]["text"] for i in expected])

    def test_expand_flag_is_documented_as_dense_only(self):
        # Hành vi hiện tại: hybrid không dùng `expand` (xem docstring module).
        # Chốt lại để thay đổi sau này là quyết định có chủ đích.
        with_expand = self.bot.retrieve("cúm", [], expand=True)
        without = self.bot.retrieve("cúm", [], expand=False)
        self.assertEqual([d["text"] for d in with_expand],
                         [d["text"] for d in without])
        # Và không có truy vấn lọc theo link như đường dense.
        self.assertTrue(all(c["where"] is None for c in self.bot.encyc.calls))

    def test_hybrid_without_encyc(self):
        bot = make_bot(None, QA_DOCS)
        docs = bot.retrieve("cúm", [], expand=True)
        self.assertEqual(len(docs), pipeline.HYBRID_QUOTA_QA)
        self.assertEqual(bot.collection.calls[0]["n"], hybrid.POOL)

    def test_hybrid_respects_context_budget(self):
        bot = make_bot(
            [doc("A" * 500, link="a", distance=0.05)],
            [doc("Q" * 500, distance=0.1, source="hoidap")],
        )
        with mock.patch.object(pipeline, "MAX_CONTEXT_CHARS", 400):
            docs = bot.retrieve("cúm", [], expand=True)
        self.assertLessEqual(sum(len(d["text"]) for d in docs), 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)

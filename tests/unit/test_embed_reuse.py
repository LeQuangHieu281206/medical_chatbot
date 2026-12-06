"""Câu hỏi chỉ được encode một lần khi hai bước dùng chung chuỗi (hạng mục #15).

`TopicFilter.check()` encode câu hỏi để lọc chủ đề, `MedicalChatbot.retrieve()`
encode lại chính câu đó để truy xuất. Cache trong `topic_filter.encode_query`
bảo đảm chỉ encode một lần khi chuỗi giống nhau, và **không** dùng lại khi chuỗi
khác (có thực thể) hay khi khác model.

Vector trả về phải y hệt `embedder.encode([...]).tolist()`, nên cosine và ngưỡng
không đổi.
"""

from __future__ import annotations

import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services import pipeline, topic_filter  # noqa: E402


class CountingEmbedder:
    model_name_or_path = "fake-e5"

    def __init__(self, vector=None):
        self.calls: list[list[str]] = []
        self.vector = vector or [0.1, 0.2, 0.3]

    def encode(self, texts, normalize_embeddings=True):  # noqa: ARG002
        self.calls.append(list(texts))
        vec = self.vector
        return SimpleNamespace(tolist=lambda: [list(vec) for _ in texts])


class CountingCollection:
    def __init__(self, distances=(0.05,)):
        self.queries = 0
        self.distances = list(distances)

    def query(self, query_embeddings, n_results=1, where=None, include=None):  # noqa: ARG002
        self.queries += 1
        return {"distances": [self.distances[:n_results]],
                "documents": [["doc"]], "metadatas": [[{"question": "q"}]]}


class EncodeQueryTest(unittest.TestCase):
    def setUp(self):
        topic_filter.clear_query_cache()
        self.addCleanup(topic_filter.clear_query_cache)

    def test_cung_chuoi_chi_encode_mot_lan(self):
        emb = CountingEmbedder()
        first = topic_filter.encode_query(emb, "đau đầu")
        second = topic_filter.encode_query(emb, "đau đầu")
        self.assertEqual(first, second)
        self.assertEqual(len(emb.calls), 1)
        self.assertEqual(emb.calls[0], ["query: đau đầu"])

    def test_khac_chuoi_thi_encode_rieng(self):
        emb = CountingEmbedder()
        topic_filter.encode_query(emb, "đau đầu")
        topic_filter.encode_query(emb, "sốt")
        topic_filter.encode_query(emb, "đau đầu kéo dài")
        self.assertEqual(len(emb.calls), 3)

    def test_khac_model_khong_dung_chung_cache(self):
        a = CountingEmbedder(vector=[1.0, 0.0])
        b = CountingEmbedder(vector=[0.0, 1.0])
        b.model_name_or_path = "model-khac"
        self.assertEqual(topic_filter.encode_query(a, "ho"), [1.0, 0.0])
        self.assertEqual(topic_filter.encode_query(b, "ho"), [0.0, 1.0])
        self.assertEqual(len(a.calls), 1)
        self.assertEqual(len(b.calls), 1)

    def test_vector_giong_het_encode_truc_tiep(self):
        emb = CountingEmbedder(vector=[0.3, -0.4, 0.5])
        got = topic_filter.encode_query(emb, "đau bụng")
        direct = emb.encode(["query: đau bụng"], normalize_embeddings=True).tolist()[0]
        self.assertEqual(got, direct)

    def test_cache_co_gioi_han(self):
        emb = CountingEmbedder()
        for i in range(topic_filter.QUERY_CACHE_MAX + 20):
            topic_filter.encode_query(emb, f"câu {i}")
        self.assertLessEqual(len(topic_filter._query_cache),
                             topic_filter.QUERY_CACHE_MAX)

    def test_thread_an_toan(self):
        emb = CountingEmbedder()
        results: list[list[float]] = []
        errors: list[Exception] = []

        def worker():
            try:
                results.append(topic_filter.encode_query(emb, "cùng câu"))
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(5)
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 8)
        self.assertTrue(all(r == results[0] for r in results))
        self.assertLessEqual(len(emb.calls), 8, "tối đa một lần tính cho mỗi luồng")


class ReuseInPipelineTest(unittest.TestCase):
    def setUp(self):
        topic_filter.clear_query_cache()
        self.addCleanup(topic_filter.clear_query_cache)

    def _bot(self, embedder):
        bot = pipeline.MedicalChatbot.__new__(pipeline.MedicalChatbot)
        bot.embedder = embedder
        bot.encyc = None
        bot.collection = CountingCollection()
        return bot

    def test_loc_chu_de_va_truy_xuat_dung_chung_mot_lan_encode(self):
        emb = CountingEmbedder()
        bot = self._bot(emb)
        filt = topic_filter.TopicFilter.__new__(topic_filter.TopicFilter)
        filt.embedder = emb
        filt.collection = CountingCollection(distances=(0.05,))
        filt.model_mismatch = None

        self.assertTrue(filt.check("đau đầu").allowed)
        bot.retrieve("đau đầu", [], expand=False)
        self.assertEqual(len(emb.calls), 1, "cùng chuỗi thì chỉ encode một lần")

    def test_co_thuc_the_thi_chuoi_khac_nen_phai_encode_rieng(self):
        emb = CountingEmbedder()
        bot = self._bot(emb)
        filt = topic_filter.TopicFilter.__new__(topic_filter.TopicFilter)
        filt.embedder = emb
        filt.collection = CountingCollection(distances=(0.05,))
        filt.model_mismatch = None

        filt.check("đau đầu")
        bot.retrieve("đau đầu", [{"text": "đau đầu", "label": "SYMPTOM"}], expand=False)
        self.assertEqual(len(emb.calls), 2)
        self.assertEqual(emb.calls[1], ["query: đau đầu đau đầu"])

    def test_cache_khong_doi_cosine_hay_nguong(self):
        emb = CountingEmbedder(vector=[0.0, 1.0])
        filt = topic_filter.TopicFilter.__new__(topic_filter.TopicFilter)
        filt.embedder = emb
        filt.collection = CountingCollection(distances=(0.11,))
        filt.model_mismatch = None
        with mock.patch.object(topic_filter, "PASS_MAX", 0.12), \
                mock.patch.object(topic_filter, "REJECT_MIN", 0.14):
            result = filt.check("tiểu đường")
        self.assertTrue(result.allowed)
        self.assertAlmostEqual(result.distance, 0.11)


if __name__ == "__main__":
    unittest.main(verbosity=2)

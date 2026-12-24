"""Giới hạn tổng ký tự tài liệu đưa vào prompt.

Chạy:
    .venv/bin/python -m unittest tests/unit/test_fit_budget.py -v
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.services import pipeline  # noqa: E402


class FitBudgetTest(unittest.TestCase):
    def test_keeps_order_and_skips_empty_text(self):
        docs = [
            {"id": 1, "text": "abc"},
            {"id": 2, "text": ""},
            {"id": 3, "text": "def"},
        ]
        with mock.patch.object(pipeline, "MAX_CONTEXT_CHARS", 1000):
            out = pipeline.MedicalChatbot._fit_budget(docs)
        self.assertEqual([d["id"] for d in out], [1, 3])

    def test_stops_when_remaining_room_is_too_small(self):
        docs = [{"text": "a" * 200}, {"text": "b" * 200}]
        with mock.patch.object(pipeline, "MAX_CONTEXT_CHARS", 300):
            out = pipeline.MedicalChatbot._fit_budget(docs)
        self.assertEqual(len(out), 1)
        self.assertEqual(len(out[0]["text"]), 200)

    def test_clips_last_document_to_budget(self):
        docs = [{"text": "a" * 250}, {"text": "b" * 250}]
        with mock.patch.object(pipeline, "MAX_CONTEXT_CHARS", 400):
            out = pipeline.MedicalChatbot._fit_budget(docs)
        self.assertEqual(len(out), 2)
        self.assertLessEqual(sum(len(d["text"]) for d in out), 400)
        self.assertLessEqual(len(out[1]["text"]), 150)

    def test_does_not_modify_input_documents(self):
        docs = [{"text": "a" * 500}]
        with mock.patch.object(pipeline, "MAX_CONTEXT_CHARS", 200):
            out = pipeline.MedicalChatbot._fit_budget(docs)
        self.assertEqual(len(docs[0]["text"]), 500)
        self.assertLessEqual(len(out[0]["text"]), 200)


if __name__ == "__main__":
    unittest.main()

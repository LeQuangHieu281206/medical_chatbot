"""Phát hiện câu hỏi quá mơ hồ để hỏi lại thay vì đoán.

Chạy:
    .venv/bin/python -m unittest tests/unit/test_is_vague.py -v
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.services.pipeline import is_vague  # noqa: E402


class IsVagueTest(unittest.TestCase):
    CASES = [
        ("", False),
        ("tôi", False),                 # không còn từ nội dung nào
        ("ốm", True),
        ("tôi bị ốm", True),
        ("người mệt mỏi", True),
        ("tôi thấy khó chịu", True),
        ("đau đầu", False),             # đã có triệu chứng cụ thể
        ("tôi bị đau bụng", False),
        ("tôi bị ốm sốt cao", False),
        ("sốt cao", False),
        ("người mệt mỏi nhiều", False),  # quá 3 từ nội dung thì không hỏi lại
    ]

    def test_table(self):
        for question, expected in self.CASES:
            with self.subTest(question=question):
                self.assertEqual(is_vague(question), expected)


if __name__ == "__main__":
    unittest.main()

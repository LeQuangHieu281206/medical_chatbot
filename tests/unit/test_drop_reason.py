"""Lọc từng dòng câu trả lời: an toàn, liều thuốc, disclaimer.

Chạy:
    .venv/bin/python -m unittest tests/unit/test_drop_reason.py -v
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.services.pipeline import drop_reason  # noqa: E402


class DropReasonTest(unittest.TestCase):
    CASES = [
        ("", None),
        ("- Rửa vết thương dưới vòi nước sạch", None),
        ("- Uống nhiều nước", None),
        ("- Uống 2 viên mỗi ngày", "dose"),
        ("- Dùng 500 mg chia 2 lần/ngày", "dose"),
        ("- uống 10ml siro", "dose"),
        ("- Không nhét vật mềm vào miệng", "unsafe"),
        ("- Bấm huyệt cho người đang co giật", "unsafe"),
        ("- Lưu ý: thông tin này chỉ mang tính tham khảo", "disclaimer"),
        ("- Lưu ý: uống nhiều nước", None),
        ("- Liều dùng theo chỉ dẫn của bác sĩ", None),
    ]

    def test_table(self):
        for line, expected in self.CASES:
            with self.subTest(line=line):
                self.assertEqual(drop_reason(line), expected)

    def test_case_insensitive(self):
        self.assertEqual(drop_reason("- UỐNG 500 MG"), "dose")
        self.assertEqual(drop_reason("- NHÉT VẬT MỀM VÀO MIỆNG"), "unsafe")


if __name__ == "__main__":
    unittest.main()

"""Lọc câu trả lời và thêm ghi chú an toàn (co giật, liều thuốc).

Chạy:
    .venv/bin/python -m unittest tests/unit/test_sanitize_answer.py -v
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.services.pipeline import (  # noqa: E402
    DOSE_NOTE,
    SEIZURE_NOTE,
    sanitize_answer,
)


class SanitizeAnswerTest(unittest.TestCase):
    def test_drops_unsafe_and_disclaimer_lines(self):
        text = "\n".join([
            "- Rửa vết thương dưới vòi nước",
            "- Nhét vật mềm vào miệng",
            "- Lưu ý: thông tin này chỉ mang tính tham khảo",
            "- Đến cơ sở y tế gần nhất",
        ])
        out = sanitize_answer(text, "vết thương chảy máu")
        self.assertIn("- Rửa vết thương dưới vòi nước", out)
        self.assertIn("- Đến cơ sở y tế gần nhất", out)
        self.assertNotIn("Nhét vật mềm", out)
        self.assertNotIn("thông tin này chỉ mang tính", out)

    def test_dropped_dose_line_adds_dose_note_once(self):
        out = sanitize_answer("A\n- Uống 2 viên mỗi ngày\nB", "đau đầu")
        self.assertEqual(out, "A\nB\n" + DOSE_NOTE)
        self.assertEqual(out.count(DOSE_NOTE), 1)

    def test_no_dose_line_keeps_no_dose_note(self):
        out = sanitize_answer("A\nB", "đau đầu")
        self.assertNotIn(DOSE_NOTE, out)

    def test_seizure_question_adds_note(self):
        out = sanitize_answer("A\nB", "bị co giật thì làm gì")
        self.assertIn(SEIZURE_NOTE, out)
        self.assertEqual(out.count(SEIZURE_NOTE), 1)

    def test_existing_mouth_warning_is_not_repeated(self):
        text = "Không đưa vật gì vào miệng người đang co giật"
        out = sanitize_answer(text, "co giật")
        self.assertEqual(out, text)

    def test_non_seizure_question_has_no_seizure_note(self):
        out = sanitize_answer("A\nB", "đau đầu")
        self.assertNotIn(SEIZURE_NOTE, out)

    def test_empty_text(self):
        self.assertEqual(sanitize_answer("", "đau đầu"), "")


if __name__ == "__main__":
    unittest.main()

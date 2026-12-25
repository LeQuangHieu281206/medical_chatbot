"""Chốt trạng thái các script vá một lần, để không ai vô tình chạy lại.

Các script này đã được áp dụng hoặc đã bị thay thế; chúng nằm trong
`scripts/oneoff/` và chỉ được chạy khi gọi trực tiếp.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

ONEOFF_DIR = ROOT / "scripts" / "oneoff"
ONE_OFF = [
    ONEOFF_DIR / "31_patch_pipeline_normalizer.py",
    ONEOFF_DIR / "33_patch_normalizer_ambiguous_teen.py",
    ONEOFF_DIR / "36_patch_ambiguous_by_frequency.py",
]


class OneOffScriptsTest(unittest.TestCase):
    """Script vá một lần phải tự nhận mình là one-off và chỉ chạy khi gọi trực tiếp."""

    def test_deu_nam_trong_scripts_oneoff(self):
        for path in ONE_OFF:
            self.assertTrue(path.exists(), f"thiếu script one-off: {path}")
            self.assertEqual(path.parent, ONEOFF_DIR)

    def test_deu_duoc_danh_dau_va_co_guard_chay(self):
        for path in ONE_OFF:
            text = path.read_text(encoding="utf-8")
            self.assertTrue(text.startswith('"""SCRIPT VÁ MỘT LẦN'),
                            f"{path.name} chưa có docstring đánh dấu")
            self.assertIn('if __name__ == "__main__":', text,
                          f"{path.name} phải chỉ chạy khi gọi trực tiếp")
            self.assertIn("scripts/oneoff", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)

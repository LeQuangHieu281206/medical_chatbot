"""Chốt trạng thái các file legacy, để không ai vô tình dùng lại.

Không xoá file — chỉ ghi nhận bằng chứng: bản sao cũ đã được đánh dấu, không nơi
nào import, và bản đang chạy có đủ các thành phần mới mà bản cũ thiếu.
"""

from __future__ import annotations

import importlib
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

LEGACY_PIPELINE = ROOT / "app" / "services" / "pipeline.v_numctx.py"
CURRENT_PIPELINE = ROOT / "app" / "services" / "pipeline.py"


class LegacyPipelineTest(unittest.TestCase):
    def test_legacy_file_is_marked_and_has_no_runner(self):
        text = LEGACY_PIPELINE.read_text(encoding="utf-8")
        self.assertIn("BẢN SAO CŨ", text)
        self.assertIn("app/services/pipeline.py", text)
        self.assertIn("DeprecationWarning", text)
        self.assertNotIn('if __name__ == "__main__"', text,
                         "file cũ không được có đường chạy: nếu có, nó sẽ bị dùng nhầm")

    def test_legacy_is_not_importable_as_module(self):
        # Tên file có dấu chấm nên chỉ là script rời, không phải submodule.
        with self.assertRaises(ModuleNotFoundError):
            importlib.import_module("app.services.pipeline.v_numctx")

    def test_no_code_references_the_legacy_file(self):
        # Chỉ xét CODE: bỏ qua tài liệu markdown (báo cáo có nhắc tên file khi
        # liệt kê file đã sửa, không phải import) và bỏ qua chính file test này.
        hits = subprocess.run(
            ["git", "grep", "-n", "v_numctx", "--", ".",
             ":!app/services/pipeline.v_numctx.py",
             ":!tests/unit/test_legacy_files.py",
             ":!*.md"],
            cwd=ROOT, capture_output=True, text=True, check=False,
        ).stdout.strip()
        self.assertEqual(hits, "", f"còn tham chiếu tới bản cũ:\n{hits}")

    def test_current_pipeline_has_newer_pieces(self):
        legacy = LEGACY_PIPELINE.read_text(encoding="utf-8")
        current = CURRENT_PIPELINE.read_text(encoding="utf-8")
        for marker in ("class DoseIntent", "def is_vague", "def _retrieve_hybrid",
                       "GROUNDING_STRICT", "ANSWER_BULLETS"):
            self.assertIn(marker, current, f"pipeline.py thiếu {marker}")
        # Bản cũ chỉ *nhắc* các thành phần này trong docstring đánh dấu, không cài đặt.
        for definition in (r"^class DoseIntent", r"^def is_vague",
                           r"^    def _retrieve_hybrid"):
            self.assertIsNone(re.search(definition, legacy, re.M),
                              f"bản cũ không được có {definition}")
        self.assertNotIn("GROUNDING_STRICT =", legacy)
        self.assertNotIn("ANSWER_BULLETS =", legacy)


ONE_OFF = [
    ROOT / "tests" / "31_patch_pipeline_normalizer.py",
    ROOT / "tests" / "33_patch_normalizer_ambiguous_teen.py",
    ROOT / "tests" / "36_patch_ambiguous_by_frequency.py",
]


class OneOffScriptsTest(unittest.TestCase):
    """Script vá một lần phải tự nhận mình là one-off và chỉ chạy khi gọi trực tiếp."""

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

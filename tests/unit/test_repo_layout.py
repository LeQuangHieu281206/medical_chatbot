"""Bố cục repo sau khi dọn: README và một lệnh kiểm tra thống nhất (hạng mục #11, #17)."""

from __future__ import annotations

import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

README = ROOT / "README.md"
CHECK = ROOT / "scripts" / "check.sh"
SECRET_HINTS = (r"AIza[0-9A-Za-z_\-]{10,}", r"sk-[A-Za-z0-9_\-]{8,}")


class ReadmeTest(unittest.TestCase):
    def setUp(self):
        self.text = README.read_text(encoding="utf-8")

    def test_khong_con_rong_va_co_du_muc(self):
        self.assertGreater(len(self.text), 2000)
        for heading in ("## Tính năng", "## Kiến trúc", "## Cài đặt", "## Chạy backend",
                        "## Chạy frontend", "## Nạp KB an toàn", "## Kiểm tra chất lượng",
                        "## Giới hạn y tế và an toàn"):
            self.assertIn(heading, self.text)

    def test_khong_co_duong_dan_tuyet_doi_hay_bi_mat(self):
        self.assertNotIn("/home/", self.text)
        for pattern in SECRET_HINTS:
            self.assertIsNone(re.search(pattern, self.text), f"README lộ khoá: {pattern}")

    def test_chi_dan_ingestion_dung_quy_trinh_moi(self):
        self.assertIn("ingest_kb.py", self.text)
        self.assertNotIn("python app/services/ingest.py", self.text)
        self.assertNotIn("python app/services/ingest_kb_v2.py", self.text)
        self.assertNotIn("--force-legacy", self.text)
        # Hai script nạp cũ đã bị xoá khỏi repo.
        self.assertFalse((ROOT / "app" / "services" / "ingest.py").exists())
        self.assertFalse((ROOT / "app" / "services" / "ingest_kb_v2.py").exists())

    def test_lien_ket_toi_tai_lieu_chi_tiet(self):
        for link in ("data/DATA_CONTRACT.md", "docs/trien_khai_may_moi.md",
                     "frontend/README.md", "share_kb/README.md"):
            self.assertIn(link, self.text)
            self.assertTrue((ROOT / link).exists(), f"link hỏng: {link}")


class CheckScriptTest(unittest.TestCase):
    def setUp(self):
        self.text = CHECK.read_text(encoding="utf-8")

    def test_ton_tai_va_chay_duoc(self):
        self.assertTrue(CHECK.exists())
        self.assertTrue(os.access(CHECK, os.X_OK), "check.sh phải có quyền chạy")
        self.assertTrue(self.text.startswith("#!/usr/bin/env bash"))

    def test_khong_hardcode_home_va_dung_venv_tuong_doi(self):
        self.assertNotIn("/home/", self.text)
        self.assertIn('"${PYTHON:-$ROOT/.venv/bin/python}"', self.text)
        self.assertIn("set -uo pipefail", self.text)

    def test_du_cac_buoc_va_dung_ngay_khi_loi(self):
        for marker in ("compileall", "unittest discover -s tests/unit",
                       "scripts/validate_data.py", "tests/54_test_red_flags.py",
                       "npm run lint", "tsc --noEmit", "node --test tests/frontend/"):
            self.assertIn(marker, self.text, f"thiếu bước: {marker}")
        self.assertIn("THẤT BẠI ở bước", self.text)
        self.assertIn('fail "$code"', self.text, "phải dừng với exit code của bước lỗi")

    def test_bo_qua_phai_in_skipped_va_khong_bao_tat_ca_dat(self):
        self.assertIn("SKIPPED:", self.text)
        self.assertIn("ĐẠT MỘT PHẦN", self.text)
        # "TẤT CẢ ĐẠT" chỉ được in trong nhánh không có nhóm bị bỏ qua.
        tail = self.text.split("-eq 0 ]; then", 1)
        self.assertEqual(len(tail), 2, "phải rẽ nhánh theo danh sách SKIPPED")
        self.assertIn("TẤT CẢ ĐẠT", tail[1].split("exit 0", 1)[0])
        self.assertNotIn("TẤT CẢ ĐẠT", tail[1].split("exit 0", 1)[1])
        self.assertIn("CHECK_STRICT", self.text)
        self.assertIn("exit 3", self.text)
        self.assertIn("CHECK_SKIP_FRONTEND", self.text)
        # Không tự cài package, không chạy ingestion, không gọi model.
        starts = [ln.strip() for ln in self.text.splitlines()]
        for forbidden in ("npm install", "pip install", "ingest_kb.py",
                          "ingest_vimedaqa.py", "ollama ", "$PY ingest"):
            for line in starts:
                self.assertFalse(line.startswith(forbidden),
                                 f"check.sh không được chạy: {line}")


if __name__ == "__main__":
    unittest.main(verbosity=2)

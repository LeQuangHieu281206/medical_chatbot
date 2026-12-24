"""Kiểm thử schema red flag: báo lỗi kèm đúng số dòng, không tự sửa dữ liệu.

Không cần Ollama, ChromaDB hay model; chỉ đọc file JSONL.

Chạy:
    .venv/bin/python -m unittest tests/unit/test_red_flag_schema.py -v
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.services.red_flag_schema import validate_file, validate_rows  # noqa: E402

DATA = ROOT / "data/sources/red_flags.jsonl"


def _write_lines(rows) -> str:
    tmp = tempfile.NamedTemporaryFile(
        "w", suffix=".jsonl", delete=False, encoding="utf-8")
    with tmp:
        for row in rows:
            tmp.write(json.dumps(row, ensure_ascii=False) + "\n")
    return tmp.name


BASE = {
    "id": "test-group",
    "nhom": "Nhóm thử",
    "uu_tien": 1,
    "mau": ["mẫu một"],
    "loi_khuyen": ["- Lời khuyên."],
    "nguon": "WHO",
    "ngay_kiem_duyet": "2026-12-05",
}


class RedFlagSchemaTest(unittest.TestCase):
    def tearDown(self):
        for path in getattr(self, "_paths", []):
            Path(path).unlink(missing_ok=True)

    def _file(self, rows):
        path = _write_lines(rows)
        self._paths = getattr(self, "_paths", []) + [path]
        return path

    def test_real_data_is_valid(self):
        self.assertEqual(validate_file(DATA), [])

    def test_valid_minimal_row_passes(self):
        self.assertEqual(validate_rows([dict(BASE)]), [])

    def test_optional_tiered_fields_pass(self):
        row = dict(BASE, mo_dau="Mở đầu.", huong_dan="hướng dẫn hỗ trợ",
                   mau_khan_cap=["đã uống"], mo_dau_khan_cap="Cấp cứu.")
        self.assertEqual(validate_rows([row]), [])

    def test_reports_exact_line_for_bad_priority(self):
        rows = [dict(BASE), dict(BASE, id="bad", uu_tien="cao")]
        errors = validate_file(self._file(rows))
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0].line, 2)
        self.assertEqual(errors[0].field, "uu_tien")

    def test_missing_required_field_names_line(self):
        broken = dict(BASE, id="second")
        del broken["nguon"]
        errors = validate_file(self._file([dict(BASE), broken]))
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0].line, 2)
        self.assertEqual(errors[0].field, "nguon")

    def test_duplicate_id_points_to_second_line(self):
        errors = validate_file(self._file([dict(BASE), dict(BASE)]))
        dup = [e for e in errors if e.field == "id"]
        self.assertEqual(len(dup), 1)
        self.assertEqual(dup[0].line, 2)

    def test_bad_json_reports_line(self):
        path = self._file([dict(BASE)])
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("{not json}\n")
        errors = validate_file(path)
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0].line, 2)
        self.assertEqual(errors[0].field, "json")

    def test_bad_date_is_rejected(self):
        errors = validate_rows([dict(BASE, ngay_kiem_duyet="2026-13-40")])
        self.assertEqual([e.field for e in errors], ["ngay_kiem_duyet"])

    def test_khan_cap_fields_must_come_together(self):
        errors = validate_rows([dict(BASE, mau_khan_cap=["đã uống"])])
        self.assertEqual([e.field for e in errors], ["mo_dau_khan_cap"])

    def test_empty_pattern_list_is_allowed_for_optional_fields(self):
        # Một số nhóm cũ có danh sách phủ định rỗng; không được coi là lỗi.
        self.assertEqual(validate_rows([dict(BASE, khong_khop=[])]), [])


if __name__ == "__main__":
    unittest.main()

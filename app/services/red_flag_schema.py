"""Kiểm tra schema dữ liệu red flag dùng chung cho script và unit test.

Không tự sửa dữ liệu: mọi lỗi được trả về kèm số dòng JSONL để người sửa biết
chỗ nào sai. Các trường mới (`mo_dau`, `huong_dan`, `mau_khan_cap`,
`mo_dau_khan_cap`) là tuỳ chọn để tương thích dữ liệu cũ.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_STR_FIELDS = ("mo_dau", "huong_dan", "mo_dau_khan_cap")
_LIST_FIELDS = (
    "mau", "loi_khuyen", "khong_khop", "khong_khop_tru", "kem_theo",
    "khong_duoc_lam", "mau_khan_cap",
)
_REQUIRED_STR = ("id", "nhom", "nguon")


@dataclass(frozen=True)
class SchemaError:
    line: int
    field: str
    message: str

    def __str__(self) -> str:
        return f"dòng {self.line} [{self.field}]: {self.message}"


def _nonempty_str(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _string_list(value, required: bool = False) -> bool:
    if not isinstance(value, list):
        return False
    if required and not value:
        return False
    return all(_nonempty_str(x) for x in value)


def validate_rows(rows, first_line: int = 1) -> list[SchemaError]:
    """Kiểm tra các dòng đã parse. `first_line` dùng khi rows bắt đầu từ dòng khác."""
    errors: list[SchemaError] = []
    seen: dict[str, int] = {}

    for offset, row in enumerate(rows):
        line = first_line + offset
        if not isinstance(row, dict):
            errors.append(SchemaError(line, "row", "phải là một object JSON"))
            continue

        for field in _REQUIRED_STR:
            if not _nonempty_str(row.get(field)):
                errors.append(SchemaError(line, field, "phải là chuỗi không rỗng"))

        rid = row.get("id")
        if _nonempty_str(rid):
            if rid in seen:
                errors.append(SchemaError(
                    line, "id", f"trùng với dòng {seen[rid]}"))
            else:
                seen[rid] = line

        priority = row.get("uu_tien")
        if isinstance(priority, bool) or not isinstance(priority, int) or priority < 0:
            errors.append(SchemaError(
                line, "uu_tien", "phải là số nguyên không âm"))

        for field in _LIST_FIELDS:
            required = field in ("mau", "loi_khuyen")
            if required or field in row:
                if not _string_list(row.get(field), required=required):
                    errors.append(SchemaError(
                        line, field, "phải là danh sách chuỗi không rỗng"
                        if required else "nếu có phải là danh sách chuỗi"))

        for field in _STR_FIELDS:
            if field in row and not _nonempty_str(row.get(field)):
                errors.append(SchemaError(
                    line, field, "nếu có phải là chuỗi không rỗng"))

        if "mau_khan_cap" in row and "mo_dau_khan_cap" not in row:
            errors.append(SchemaError(
                line, "mo_dau_khan_cap",
                "bắt buộc khi có mau_khan_cap"))
        if "mo_dau_khan_cap" in row and "mau_khan_cap" not in row:
            errors.append(SchemaError(
                line, "mau_khan_cap",
                "bắt buộc khi có mo_dau_khan_cap"))

        day = row.get("ngay_kiem_duyet")
        if day is not None:
            ok = _nonempty_str(day) and bool(_DATE_RE.match(day))
            if ok:
                try:
                    date.fromisoformat(day)
                except ValueError:
                    ok = False
            if not ok:
                errors.append(SchemaError(
                    line, "ngay_kiem_duyet",
                    "phải là ngày hợp lệ dạng YYYY-MM-DD"))

    return errors


def validate_file(path: str | Path) -> list[SchemaError]:
    """Đọc JSONL và trả lỗi parse/schema kèm số dòng thật."""
    errors: list[SchemaError] = []
    rows, lines = [], []
    for line_no, raw in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip():
            continue
        try:
            rows.append(json.loads(raw))
            lines.append(line_no)
        except json.JSONDecodeError as exc:
            errors.append(SchemaError(line_no, "json", exc.msg))

    # validate_rows nhận first_line, nhưng dòng trống làm số dòng lệch; kiểm từng
    # dòng đã parse với số dòng thật để thông báo chính xác.
    seen: dict[str, int] = {}
    for row, line_no in zip(rows, lines):
        row_errors = validate_rows([row], first_line=line_no)
        errors.extend(row_errors)
        rid = row.get("id") if isinstance(row, dict) else None
        if _nonempty_str(rid):
            if rid in seen:
                errors.append(SchemaError(
                    line_no, "id", f"trùng với dòng {seen[rid]}"))
            else:
                seen[rid] = line_no
    errors.sort(key=lambda e: (e.line, e.field))
    return errors

#!/usr/bin/env bash
# Kiểm tra chất lượng một lệnh, từ thư mục gốc repo: ./scripts/check.sh
#
# Thứ tự: compileall → unit test → validate dữ liệu → red flag → frontend (lint,
# TypeScript, test). Không cần Ollama, không cần internet, không đụng KB thật.
# Dừng ngay ở bước bắt buộc đầu tiên thất bại và in tên bước đó.
#
# Nhóm frontend cần `frontend/node_modules` (npm install) và node/npm. Thiếu thì
# bỏ qua và in SKIPPED rõ ràng; khi đó script KHÔNG báo "tất cả đạt" mà báo
# "ĐẠT MỘT PHẦN". Đặt CHECK_STRICT=1 để coi nhóm bỏ qua là thất bại (exit 3);
# CHECK_SKIP_FRONTEND=1 để chủ động bỏ qua frontend (máy không có Node).
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY="${PYTHON:-$ROOT/.venv/bin/python}"
STRICT="${CHECK_STRICT:-0}"

PASSED=0
SKIPPED=()

STEP=""
fail() {
  echo "THẤT BẠI ở bước: ${STEP}" >&2
  exit "${1:-1}"
}

step() {
  STEP="$1"
  printf '\n=== %s ===\n' "$STEP"
}

# Bước bắt buộc: chạy, sai là dừng.
run_step() {
  step "$1"
  shift
  "$@"
  local code=$?
  if [ "$code" -ne 0 ]; then
    fail "$code"
  fi
  PASSED=$((PASSED + 1))
}

# Nhóm có thể bỏ qua: thiếu công cụ/dependency thì SKIPPED, không tính là đạt.
skip_group() {
  SKIPPED+=("$1")
  printf '\n=== %s ===\n' "$1"
  echo "SKIPPED: $2"
}

cleanup_hint() {
  echo "Gợi ý: cd frontend && npm install   (rồi chạy lại ./scripts/check.sh)" >&2
}

if [ ! -x "$PY" ]; then
  echo "Không thấy Python của venv tại $PY" >&2
  echo "Tạo bằng: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2
  exit 2
fi

run_step "1/4 compileall" "$PY" -m compileall -q app scripts tests
run_step "2/4 unit test (tests/unit)" "$PY" -m unittest discover -s tests/unit
run_step "3/4 validate dữ liệu (scripts/validate_data.py)" \
  "$PY" scripts/validate_data.py
run_step "4/4 red flag regression (tests/54)" "$PY" tests/54_test_red_flags.py

if [ "${CHECK_SKIP_FRONTEND:-0}" = "1" ]; then
  skip_group "frontend" "bị tắt bằng CHECK_SKIP_FRONTEND=1"
elif command -v npm >/dev/null 2>&1 && [ -d frontend/node_modules ] \
   && [ -x frontend/node_modules/.bin/tsc ]; then
  run_step "frontend: lint" bash -c 'cd frontend && npm run lint'
  run_step "frontend: TypeScript" bash -c 'cd frontend && ./node_modules/.bin/tsc --noEmit'
  if command -v node >/dev/null 2>&1; then
    run_step "frontend: unit test" node --test tests/frontend/*.test.mjs
  else
    skip_group "frontend: unit test" "không có node trong PATH"
  fi
else
  skip_group "frontend" "chưa có npm/node_modules (cd frontend && npm install)"
fi

printf '\n'
if [ "${#SKIPPED[@]}" -eq 0 ]; then
  echo "TẤT CẢ ĐẠT ($PASSED bước)"
  exit 0
fi

echo "ĐẠT MỘT PHẦN: $PASSED bước đạt, ${#SKIPPED[@]} nhóm bị bỏ qua:"
for name in "${SKIPPED[@]}"; do
  echo "  - SKIPPED: $name"
done
cleanup_hint
if [ "$STRICT" = "1" ]; then
  echo "CHECK_STRICT=1: nhóm bị bỏ qua được tính là thất bại." >&2
  exit 3
fi
exit 0

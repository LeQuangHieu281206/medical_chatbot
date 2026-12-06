# Trạng thái cuối sau dọn dẹp — 2026-12-06

**Repository:** `/home/quanghieu/Documents/medical_chatbot` · nhánh `LQH/test` · HEAD `d510146`
**Phạm vi:** kiểm tra sau khi xoá 10 mục được duyệt (1, 2, 4–11). Không xoá thêm, không sửa code.

## 1. Kết quả dọn dẹp (tóm tắt)

| hạng mục | kết quả |
|---|---|
| Mục đã xoá | 12 thư mục `__pycache__`, `graphify-out/cache/`, `models/ner_model.zip`, `frontend/.next/` (bản build cũ), `silver_out(1).zip`, 3 `e2_metrics_*` bản nháp, `e2_metrics_console.txt`, `e2_1_equal_quota_runs_*_101310.jsonl`, `basic_metrics.json`, `benchmark_v2_judgments_template.jsonl` |
| Dung lượng thu hồi | ≈ 1,0 GB (5,1 GB → 4,3 GB, không tính `.venv/.git/node_modules/ChromaDB`) |
| Backup trước khi xoá | `/home/quanghieu/cleanup_backup_20261206_approved_items.tar.gz` (935 MB, 982 entry, đúng 23 đường dẫn) |
| `.next` sau dọn dẹp | tái tạo bằng `next typegen` (32 KB, chỉ type) để `tsc` chạy được |

## 2. .gitignore

Đã có từ trước: `__pycache__/`, `*.pyc`, `.venv/`, `models/`, `data/{raw,processed}/`, `app/db/chroma_db*/`,
`*.zip`, `node_modules/`, `frontend/.next/`, `*.log`, `graphify-out/`, `.zcode/`, `.env`…

Đã thêm trong các bước dọn dẹp:

```gitignore
# Archive của các phần nâng cao E2.2 (giữ local, không đưa vào git)
reports/evaluation/e2_2/archive_advanced/
**/archive_advanced/
# Backup nhãn và dữ liệu đánh giá
reports/evaluation/**/backups/
*.backup
*.bak
# File tạm và rác build
pycache/
__pycache__/
*.py[cod]
.pytest_cache/
.mypy_cache/
.ruff_cache/
*.tmp
*.orig
*.rej
.DS_Store
Thumbs.db
# Pack và artifact tải về
*.tar.gz
*.zip
# Build output Next.js (mọi vị trí)
.next/
```

Không xoá dòng nào đang có; mọi thay đổi là thêm vào cuối file.

## 3. File tracked bị pattern `.zip` / `.tar.gz` bao phủ

`git ls-files | grep -E "\.(zip|tar\.gz)$"` → **0 file**. Không cần dòng ngoại lệ `!…`.
Hai file nén đang giữ trên máy (`medical_chatbot_windows.zip` 943 MB, `resolve_pack.zip` 656 KB)
là artifact local, không cần đưa vào git. Nếu sau này muốn commit `resolve_pack.zip`, thêm:

```gitignore
!reports/evaluation/e2_2/colab/resolve_pack.zip
```

## 4. `frontend/.next/`

Đã ignored: `git status --short --ignored frontend/.next` → `!! frontend/.next/`
(không phải untracked). Khớp `frontend/.gitignore:17:/.next/` và `.next/` ở `.gitignore` gốc.

## 5. File quan trọng — còn đủ

| đường dẫn | trạng thái | dung lượng |
|---|---|---:|
| `medical_chatbot_windows.zip` | còn | 943 MB |
| `share_kb/` | còn | 387 MB |
| `reports/evaluation/e2_2/archive_advanced/` | còn | 4,5 MB |
| `reports/evaluation/e2_2/colab/resolve_pack.zip` | còn | 656 KB |
| `reports/evaluation/e2_2/benchmark_v2.jsonl` | còn | 68 KB |
| `reports/evaluation/e2_2/benchmark_v2_pool.jsonl` | còn | 2,0 MB |
| `reports/evaluation/e2_2/judgments/batch_01.jsonl` | còn | 244 KB |
| `reports/evaluation/e2_2/silver_judgments/silver_adjudicated.jsonl` | còn | 1,9 MB |
| `reports/evaluation/e2_2/e2_2_basic_silver_report.md` | còn | 8 KB |
| `reports/evaluation/e2_metrics_20261206_095226.json` | còn | 32 KB |
| `reports/evaluation/e2_1_equal_quota_runs_20261206_101405.jsonl` | còn | 288 KB |
| `graphify-out/graph.json` | còn | 680 KB |

## 6. Test

| lệnh | kết quả |
|---|---|
| `.venv/bin/python -m unittest discover -s tests/unit` | `Ran 284 tests in 7.323s` → **OK** |
| `./scripts/check.sh` | **TẤT CẢ ĐẠT (7 bước)** (unit 284 OK, frontend 15 pass / 0 fail) |

## 7. Git status cuối

- 40 mục trong `git status --short` (26 modified, 13 untracked, 1 `.gitignore` sửa).
- Không có mục `D` (deleted) hay `R` (renamed).
- Không commit, không push, không stage.

## 8. Xác nhận

- Không xoá thêm file nào ngoài 10 mục đã duyệt.
- Không sửa `app/`, `frontend/src/`, `scripts/`; không chạy ingestion hay `--apply`.
- Không sửa ChromaDB (`app/db/chroma_db*`), `data/`, benchmark, judgments, `silver_adjudicated.jsonl`.
- Không chạy `git reset/clean/checkout/restore/stash/rm`, không commit/push.

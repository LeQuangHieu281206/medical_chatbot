# Rà soát dọn dẹp repository — 2026-12-06

> Báo cáo này **chỉ đề xuất**. Không file nào bị xoá, đổi tên hay di chuyển trong nhiệm vụ này.
> Thay đổi duy nhất ngoài báo cáo: `.gitignore` (thêm khối ở cuối, không xoá dòng cũ).

## 1. Mục tiêu rà soát

Tìm các file có khả năng thừa sau nhiều vòng refactor (nhóm A–D, E1, E2, E2.1, E2.2), phân loại
theo mức an toàn khi xoá, và chuẩn bị danh sách duyệt. Việc xoá sẽ làm ở nhiệm vụ riêng.

## 2. Trạng thái repository ban đầu

| mục | giá trị |
|---|---|
| Thư mục | `/home/quanghieu/Documents/medical_chatbot` |
| Nhánh | `LQH/test` (theo dõi `origin/LQH/test`) |
| HEAD | `d510146 docs: thêm hướng dẫn chạy trên Windows` |
| Số mục `git status` | **39** (26 modified, 13 untracked) |
| File tracked | 224 |
| Tiến trình đang ghi file trong repo | **không có** (không có `annotation_server`, `silver_labeling`, script evaluation nào chạy) |

Modified quan trọng (đều từ các vòng refactor trước, **không** do bước rà soát này):
`app/api/server.py`, `app/services/{grounding,ingest,ingest_kb,ingest_kb_v2,ingest_vimedaqa,ner,pipeline,prepare_ner,red_flags,topic_filter}.py`,
`frontend/src/**`, `scripts/{dedupe_kb,validate_data}.py`, `tests/{20,31,33,36}_*.py`, `README.md`, `data/DATA_CONTRACT.md`, `data/sources/red_flags.jsonl`, `docs/trien_khai_may_moi.md`.

## 3. Cấu trúc thư mục tóm tắt

| thư mục | mục đích | số file | dung lượng | loại |
|---|---|---:|---:|---|
| `app/` | backend FastAPI + retrieval + ChromaDB | 83 | 1,2 GB (chủ yếu `db/chroma_db*`) | production + dữ liệu |
| `data/` | nguồn crawl, dữ liệu đã xử lý, eval, backup | 7.428 | 1,9 GB | dữ liệu |
| `models/` | NER model (+ zip) | 6 | 1,9 GB | dữ liệu/model |
| `frontend/` | Next.js UI (+ `.next` build) | 611 | 224 MB (221 MB là `.next`) | production |
| `share_kb/` | 5 phần chia sẻ KB v3 + README | 6 | 387 MB | dữ liệu phát hành |
| `reports/` | báo cáo E1/E2/E2.1/E2.2 + tool đánh giá | 104 | 15 MB | evaluation |
| `tests/` | test + script thử nghiệm theo số | 113 | 924 KB | test |
| `scripts/` | ingest, dedupe, pack, `check.sh` | 22 | 208 KB | công cụ |
| `docs/` | tài liệu triển khai, thiết kế, PDF | 10 | 13 MB | tài liệu |
| `artifacts/` | trang HTML phụ (red-flags) | 4 | 108 KB | tài liệu |
| `graphify-out/` | knowledge graph + cache AST | 190 | 6,8 MB | công cụ (gitignore) |
| `.zcode/` | state của trợ lý | 1 | 12 KB | công cụ (gitignore) |
| `training/` | thư mục rỗng | 0 | 4 KB | — |

Tổng đã quét: **7.983 file**, ~**5,1 GB** (không tính `.venv/`, `.git/`, `node_modules/`, `.next/`, ChromaDB nhị phân).

## 4. Tổng số file đã quét

7.983 file (mọi loại trừ các vùng nêu trên). Ứng viên thừa/không cần: nhóm theo bảng dưới.

## 5. Bảng ứng viên theo bốn mức

### MỨC 1 — An toàn cao, gần như chắc chắn thừa (tổng ~6,2 MB)

| # | Đường dẫn | Loại | Dung lượng | Mức | Lý do nghi thừa | Ai phụ thuộc | Tái tạo bằng | Đề xuất |
|---|---|---|---|---|---:|---|---|---|---|
| 1 | `**/__pycache__/` (12 thư mục: `app/`, `scripts/`, `tests/`, `tests/fixtures/`, `reports/`, `reports/evaluation/`, `reports/evaluation/tools/`, `reports/evaluation/e2_2/`, `reports/evaluation/e2_2/tools/` + 3 khác) | rác build | 1,50 MB | 1 | bytecode Python sinh tự động | không (Python tự sinh lại) | chạy lại code | **Xoá** |
| 2 | `graphify-out/cache/` (cache AST) | cache công cụ | 4,72 MB | 1 | cache, không phải dữ liệu graph | không (`graph.json` nằm ngoài `cache/`) | `graphify update .` | **Xoá** |

### MỨC 2 — Nhiều khả năng thừa, cần xác nhận (tổng ~1.951 MB)

| # | Đường dẫn | Loại | Dung lượng | Mức | Lý do nghi thừa | Ai phụ thuộc | Tái tạo bằng | Đề xuất |
|---|---|---|---|---|---:|---|---|---|---|
| 3 | `medical_chatbot_windows.zip` | pack phát hành | 942,24 MB | 2 | bản build cũ (24/10), gitignore, nội dung = repo + models + data | `.gitignore` chỉ nhắc trong comment; không script nào đọc | `scripts/pack_windows.sh` | **Cần người dùng quyết định** (có thể là bản đã phát hành) |
| 4 | `models/ner_model.zip` | model nén | 785,74 MB | 2 | đã giải nén đầy đủ ở `models/ner_model/` (cùng nội dung) | không (code đọc `models/ner_model/`) | tải lại từ nguồn / nén lại thư mục | **Xoá** |
| 5 | `frontend/.next/` | build cache Next.js | 220,92 MB | 2 | build cũ; gitignore sẵn | `npm run dev`/`build` (không có process nào đang chạy) | `npm run build` | **Xoá** |
| 6 | `silver_out(1).zip` | artifact tải từ Colab | 0,64 MB | 2 | đã giải nén đầy đủ vào `reports/evaluation/e2_2/silver_judgments/` | không | chấm lại trên Colab (nếu cần) | **Xoá** |
| 7 | `reports/evaluation/e2_metrics_20261206_094935.json`, `…095008.json`, `…095037.json` | metric bản nháp | 0,09 MB (3 file) | 2 | `BAO_CAO_E1_E2_20261206.md` ghi rõ bản có thẩm quyền là `…095226.json`; 3 file này là bản nháp cùng phép tính | chỉ dẫn trong báo cáo dạng `e2_metrics_*.json` | `tools/e2_analyze.py` từ `e2_runs_*` | **Xoá** |
| 8 | `reports/evaluation/e2_1_equal_quota_runs_20261206_101310.jsonl` | kết quả chạy thô | 0,28 MB | 2 | bản chạy trước; bản dùng thật là `…_101405.jsonl` | `tools/audit_q43.py` và `retrieval_e2_1_equal_quota.md` trỏ `101405` | `tools/e2_1_equal_quota.py` | **Xoá** |
| 9 | `reports/evaluation/e2_2/silver_judgments/basic_metrics.json` | output metric | 0,05 MB | 2 | sinh tự động bởi script, tái tạo trong <1 giây | `e2_2_basic_silver_report.md` (chỉ là số liệu cùng nguồn) | `tools/calculate_basic_metrics.py` | **Xoá** |
| 10 | `reports/evaluation/e2_2/benchmark_v2_judgments_template.jsonl` | template chấm tay | 1,41 MB | 2 | sinh bởi `build_relevance_pool.py`; 6 batch thật đã tách ra | chỉ nhắc trong tool/report | `tools/build_relevance_pool.py` | **Xoá** |
| 11 | `reports/evaluation/e2_metrics_console.txt` | log console | 1,2 KB | 2 | log một lần chạy, đã có JSON cùng số liệu | không | chạy lại `e2_analyze.py` | **Xoá** |

### MỨC 3 — Không chắc, cần cân nhắc (tổng ~387,5 MB)

| # | Đường dẫn | Loại | Dung lượng | Mức | Lý do nghi thừa | Ai phụ thuộc | Tái tạo bằng | Đề xuất |
|---|---|---|---|---|---:|---|---|---|---|
| 12 | `share_kb/` (`kb_v3_part_aa…ae` + `README.md`, 6 file) | dữ liệu KB chia phần | 386,59 MB | 3 | phần chia để chia sẻ, gitignore sẵn; KB gốc vẫn còn trong `data/processed/` | `README.md`, `docs/dac_ta_3_cong_viec.md`, `share_kb/README.md`, `tests/unit/test_repo_layout.py` (chỉ kiểm tra tài liệu) | `scripts/pack_kb.py` (nếu còn) / cắt lại từ `kb_merged_v3.jsonl` | **Cần người dùng quyết định** |
| 13 | `tests/49_qwen35_4b.json`, `tests/49_results.json`, `tests/50_grounding_qwen35_08b.json`, `tests/50_grounding_qwen35_4b.json` | output thí nghiệm | 0,05 MB (4 file) | 3 | output của `49_eval_answer_quality.py` / `50_test_grounding_prompt.py` | `BAO_CAO_E1_E2_20261206.md` dẫn `tests/49_*.json`, `tests/50_*.json` là bộ đánh giá | chạy lại 2 script (cần Ollama) | **Giữ** (là bằng chứng số liệu trong báo cáo) |
| 14 | `reports/evaluation/e2_runs_dense_A_20261206_094701.jsonl`, `e2_runs_dense_B_20261206_094701.jsonl`, `e2_runs_meta_dense_20261206_094701.json` | kết quả chạy thô | 0,60 MB | 3 | bản chạy trước khi tách thời gian nhúng; bản dùng là `…_094737` | báo cáo ghi **"giữ lại để đối chiếu, không dùng trong báo cáo"** | `tools/e2_retrieval.py` | **Cần người dùng quyết định** |
| 15 | `reports/evaluation/benchmark_v1.jsonl`, `benchmark_v1_meta.json` | benchmark v1 (150 câu) | 0,18 MB | 3 | đã được `benchmark_v2` (168 câu) thay thế | `BAO_CAO_E1_E2_20261206.md` mô tả là lịch sử E2 | `tools/e2_build_benchmark.py` | **Giữ** (lịch sử, nhỏ) |
| 16 | `tests/{29_output(_v2,_v3),32_output,34_output,35_output(_v2),37_output,39_output,41_output}.txt`, `tests/24_{atorlog,atorlog_v2,cum,cum_v2}.txt` (10 file untracked) | output thử nghiệm | 22,5 KB | 3 | output rời rạc, phần lớn đã khớp pattern gitignore `tests/*_output*.txt` | không | chạy lại script tương ứng | **Thêm vào .gitignore** |
| 17 | `reports/evaluation/e2_2/tools/context_budget.py`, `context_budget_comparison.json`, `dense_k_stability.json`, `analyze_dense_stability.py`, `audit_q43.py` | công cụ/phân tích E2.1 | 0,05 MB | 3 | thuộc E2.1, không nằm trong `check.sh`, chỉ 1 báo cáo nhắc tới | `e2_2_preparation_report.md`, `BAO_CAO_E1_E2` | chạy lại với dữ liệu E2.1 | **Giữ** (bằng chứng E2.1, không đụng theo yêu cầu) |
| 18 | `reports/evaluation/e2_2/archive_advanced/` (39 file) | archive phần nâng cao | 4,50 MB | 3 | không dùng khi nộp, nhưng cần giữ để khôi phục | `README.md` của E2.2 chỉ nhắc tên | sao lưu `/home/quanghieu/backup_e2_2_20261206_183223.tar.gz` | **Thêm vào .gitignore** (đã thêm) |
| 19 | `reports/evaluation/e2_2/colab/resolve_pack.zip` | pack cho Colab | 0,64 MB | 3 | trùng nội dung 3 file đã có trong repo | cần cho bước chấm lại 326 ca (chưa chạy) | `prepare` lại từ repo | **Giữ** (đang cần) — lưu ý pattern `*.zip` mới sẽ bỏ qua file này nếu muốn commit |
| 20 | `docs/DESIGN-claude.md`, `docs/Nhóm 5 - TTNT.md`, `docs/Huong-dan-…vnras.pdf` | tài liệu | 12,9 MB | 3 | tài liệu cũ/nặng nhưng là nội dung đồ án | con người đọc | không | **Giữ** |
| 21 | `graphify-out/` (graph + wiki, trừ `cache/`) | knowledge graph | 2,1 MB | 3 | sản phẩm công cụ, gitignore sẵn | `AGENTS.md` (dùng để query code) | `graphify update .` | **Giữ** |
| 22 | `.zcode/plans/` | state trợ lý | 12 KB | 3 | gitignore sẵn | trợ lý | — | **Thêm vào .gitignore** (đã có) |
| 23 | `training/` | thư mục rỗng | 4 KB | 3 | không có file nào | không | — | **Giữ** (không có gì để xoá) |

### MỨC 4 — Tuyệt đối không xoá

| nhóm | đường dẫn |
|---|---|
| Benchmark & pool hiện hành | `reports/evaluation/e2_2/benchmark_v2.jsonl`, `benchmark_v2_pool.jsonl`, `benchmark_v2_meta.json`, `benchmark_v2_pool_meta.json`, `benchmark_v2_leakage.json` |
| Nhãn & mẫu chấm | `reports/evaluation/e2_2/judgments/batch_01..06.jsonl`, `reports/evaluation/e2_2/silver_judgments/silver_adjudicated.jsonl` |
| Báo cáo E1/E2/E2.1/E2.2 | `reports/evaluation/BAO_CAO_E1_E2_20261206.md`, `e1_audit_*.json`, `e2_runs_*_094737/094828`, `e2_metrics_*_095226.json`, `e2_1_equal_quota_runs_*_101405.jsonl`, `reports/retrieval_e2_1_equal_quota.{md,json}`, `reports/evaluation/e2_2/{README.md,e2_2_preparation_report.md,e2_2_basic_silver_report.md,benchmark_v1*.json}` |
| Notebook Colab đang dùng | `reports/evaluation/e2_2/colab/resolve_simple_colab.ipynb` |
| Dữ liệu | `data/**` (gồm `data/audit/backup/*.bak`), `app/db/chroma_db/`, `app/db/chroma_db.bak/`, `share_kb/` (nếu chưa quyết), `models/ner_model/` |
| Code production | `app/**`, `frontend/src/**`, `scripts/**` (gồm `scripts/check.sh`), `share_kb/README.md` |
| Test đang dùng | `tests/unit/**` (284 test), `tests/frontend/**`, các `tests/NN_*.py` được `check.sh`/báo cáo dùng |
| Cấu hình & tài liệu gốc | `.gitignore`, `README.md`, `AGENTS.md`, `data/DATA_CONTRACT.md`, `docs/**` |
| Bản sao lưu ngoài repo | `/home/quanghieu/backup_e2_2_20261206_183223.tar.gz` |
| Môi trường | `.venv/` (6,1 GB, không tính vào repo) |

## 6. Tổng dung lượng có thể thu hồi

| mức | dung lượng | ghi chú |
|---|---:|---|
| Mức 1 | **6,22 MB** | pycache + graphify cache |
| Mức 2 | **1.951,39 MB** | riêng `medical_chatbot_windows.zip` là 942,24 MB (mục #3 chưa quyết) |
| Mức 2 nếu giữ #3 | 1.009,15 MB | model zip + `.next` + các artifact nhỏ |
| Mức 3 | **387,47 MB** | chủ yếu `share_kb/` (386,59 MB); phần còn lại ~0,9 MB |
| **Tổng tối đa** | **≈ 2.345 MB (2,3 GB)** | nếu duyệt xoá cả Mức 1, 2 và `share_kb/` |

## 7. Danh sách tuyệt đối không xoá

Xem bảng Mức 4 ở mục 5. Tóm tắt: benchmark/pool/nhãn E2.2, 6 batch chấm tay, toàn bộ báo cáo
E1/E2/E2.1/E2.2, `data/`, `app/db/chroma_db*`, `models/ner_model/`, `app/`, `frontend/src/`,
`scripts/`, `tests/unit/`, `tests/frontend/`, `.gitignore`, `README.md`, `AGENTS.md`, backup ngoài repo.

## 8. Thay đổi .gitignore

Chỉ **thêm** khối ở cuối file (không xoá dòng nào). Nội dung đã thêm:

```gitignore
# ===== Dọn dẹp 20261206 — thêm bởi bước rà soát, không xoá dòng cũ =====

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
```

Kiểm chứng bằng `git check-ignore -v`: `archive_advanced/README.md` → khớp `**/archive_advanced/`;
`resolve_pack.zip`, `silver_out(1).zip`, `medical_chatbot_windows.zip` → khớp `*.zip`;
`__pycache__/*.pyc` → khớp `__pycache__/`.

Lưu ý: `*.zip` đã có từ trước trong `.gitignore`; khối mới chỉ bổ sung `*.tar.gz` và các pattern
còn thiếu. Không cần dòng ngoại lệ `!…` vì **không có file zip/tar.gz nào đang được git theo dõi**.

## 9. File đã tracked trùng pattern ignore

Đã kiểm tra `git ls-files` với toàn bộ pattern mới:

```
(không có file tracked nào khớp → an toàn)
```

Vì vậy `.gitignore` không che file nào đang được theo dõi; không cần `git rm --cached` (và nhiệm vụ
này cũng không chạy lệnh đó).

## 10. Kết quả test

```
./scripts/check.sh                        → TẤT CẢ ĐẠT (7 bước)
.venv/bin/python -m unittest discover -s tests/unit
  Ran 284 tests in 8.345s
  OK
```

Không sửa test nào.

## 11. Git status cuối

- Trước khi sửa `.gitignore`: **39** mục.
- Sau khi sửa: **40** mục (thêm đúng `M .gitignore`).
- Không có mục `D` (deleted) hay `R` (renamed).
- Không commit, không push, không stage.

## 12. Lệnh đề xuất cho bước xoá sau này (CHƯA chạy)

```bash
# 0) Bắt buộc: backup ngoài repo trước khi xoá
tar czf /home/quanghieu/backup_cleanup_$(date +%Y%m%d_%H%M%S).tar.gz \
    reports/evaluation reports/retrieval_e2_1_equal_quota.md share_kb models/ner_model.zip

# 1) Mức 1
find . -path ./.venv -prune -o -path ./.git -prune -o -name __pycache__ -type d -print -exec rm -rf {} +
rm -rf graphify-out/cache

# 2) Mức 2 (chỉ các mục người dùng duyệt)
rm -f models/ner_model.zip 'silver_out(1).zip' \
      reports/evaluation/e2_metrics_20261206_094935.json \
      reports/evaluation/e2_metrics_20261206_095008.json \
      reports/evaluation/e2_metrics_20261206_095037.json \
      reports/evaluation/e2_metrics_console.txt \
      reports/evaluation/e2_1_equal_quota_runs_20261206_101310.jsonl \
      reports/evaluation/e2_2/silver_judgments/basic_metrics.json \
      reports/evaluation/e2_2/benchmark_v2_judgments_template.jsonl
rm -rf frontend/.next

# 3) Mức 3 (chỉ nếu duyệt)
rm -rf share_kb
```

## 13. Xác nhận chưa xoá gì

- Không chạy `rm`, `mv`, `git rm`, `git clean`, `git reset`, `git checkout`, `git restore`, `git stash`.
- Không file nào bị xoá, đổi tên hay di chuyển.
- Chỉ 2 file được ghi: `.gitignore` (thêm khối ở cuối) và báo cáo này.
- Không chạy ingestion, không `--apply`, không sửa `app/`, ChromaDB hay retrieval runtime.
- Không commit, không push.

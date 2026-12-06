# E2.2 — Đánh giá retrieval bằng nhãn AI (bản đơn giản)

Thư mục này chứa phần đánh giá retrieval của đồ án. Bản này **chỉ giữ quy trình đơn giản**:
một benchmark, một pool ứng viên, một lượt chấm nhãn bằng AI, một validator, một script tính
metric cơ bản. Các phần nâng cao (two-pass, adjudication, kappa, bootstrap/CI, sensitivity
bounds, annotation server/UI) đã được chuyển vào `archive_advanced/` và không dùng khi nộp.

> **Lưu ý quan trọng:** nhãn relevance do **AI tạo** (qwen3.5) theo rubric trong
> `e2_2_basic_silver_report.md`. Không có bác sĩ hay chuyên gia y tế nào chấm hay xác nhận.
> Kết quả chỉ dùng để so sánh ba phương pháp retrieval trong phạm vi đồ án, **không** dùng để
> chứng minh chatbot an toàn hay đúng về y khoa.

## Trạng thái hiện tại

| hạng mục | số liệu |
|---|---|
| Câu hỏi benchmark | 168 (`benchmark_v2.jsonl`) |
| Candidate trong pool | 1.560 (`benchmark_v2_pool.jsonl`) |
| Đã có nhãn 0/1/2 | 1.234 (nhãn `ai_silver_*` trong `silver_judgments/silver_adjudicated.jsonl`) |
| Còn `null` (insufficient_context) | 326 |
| Query dùng được cho metric | 40 / 168 |

326 ca còn `null` sẽ được chấm lại **một lượt** với preview dài hơn (600 ký tự) bằng
`tools/resolve_insufficient_simple.py`; việc này đang chờ chạy trên Colab
(`colab/resolve_simple_colab.ipynb`, pack `colab/resolve_pack.zip`). Sau đó metric sẽ tính
trên nhiều query hơn.

## Cấu trúc

```
reports/evaluation/e2_2/
├── benchmark_v2.jsonl                 # 168 câu hỏi (đã kiểm tra không rò rỉ)
├── benchmark_v2_leakage.json          # kết quả kiểm tra rò rỉ
├── benchmark_v2_pool.jsonl            # 1.560 cặp (query, tài liệu) + hạng của 3 phương pháp
├── benchmark_v2_pool_meta.json
├── judgments/batch_01..06.jsonl       # mẫu chấm tay (1.560 dòng, hiện vẫn null)
├── silver_judgments/
│   ├── silver_adjudicated.jsonl       # nhãn AI silver hiện có (1.560 dòng)
│   └── basic_metrics.json             # kết quả metric
├── tools/
│   ├── prepare_benchmark.py           # tạo benchmark từ dữ liệu KB
│   ├── check_leakage.py               # kiểm tra trùng lặp/rò rỉ
│   ├── build_relevance_pool.py        # tạo pool ứng viên (union top-5)
│   ├── resolve_insufficient_simple.py # chấm lại 1 lượt các ca null, preview 600
│   ├── validate_resolved_simple.py    # validator cơ bản cho file nhãn
│   └── calculate_basic_metrics.py     # Hit@1/3/5, Precision@5, MRR
├── e2_2_basic_silver_report.md        # báo cáo kết quả cơ bản
├── e2_2_preparation_report.md         # báo cáo bước chuẩn bị benchmark/pool
├── colab/resolve_simple_colab.ipynb   # notebook chấm lại 326 ca trên Colab
└── archive_advanced/                  # phần nâng cao, KHÔNG dùng khi nộp
```

## Quy trình 5 bước

```bash
# 1) Tạo lại benchmark + kiểm tra rò rỉ (chỉ khi cần tạo mới)
.venv/bin/python reports/evaluation/e2_2/tools/prepare_benchmark.py
.venv/bin/python reports/evaluation/e2_2/tools/check_leakage.py

# 2) Tạo pool ứng viên (union top-5 của dense / expansion / hybrid)
.venv/bin/python reports/evaluation/e2_2/tools/build_relevance_pool.py

# 3) Chấm lại các ca còn null bằng preview dài hơn (1 lượt, cần Ollama)
.venv/bin/python reports/evaluation/e2_2/tools/resolve_insufficient_simple.py --dry-run
.venv/bin/python reports/evaluation/e2_2/tools/resolve_insufficient_simple.py --model qwen3.5:9b

# 4) Kiểm tra file nhãn
.venv/bin/python reports/evaluation/e2_2/tools/validate_resolved_simple.py

# 5) Tính metric cơ bản + sinh báo cáo
.venv/bin/python reports/evaluation/e2_2/tools/calculate_basic_metrics.py \
    --labels reports/evaluation/e2_2/silver_judgments/silver_resolved_simple.jsonl
```

Nếu chưa có file nhãn đã chấm lại, vẫn tính được metric trên nhãn hiện có:

```bash
.venv/bin/python reports/evaluation/e2_2/tools/calculate_basic_metrics.py \
    --labels reports/evaluation/e2_2/silver_judgments/silver_adjudicated.jsonl
```

## Cách chấm relevance

| mức | ý nghĩa | trong metric |
|---|---|---|
| 0 | Không hỗ trợ trả lời (lạc chủ đề, chỉ trùng từ khoá) | không tính là relevant |
| 1 | Hỗ trợ một phần (bối cảnh, cảnh báo, thông tin phụ) | relevant |
| 2 | Hỗ trợ trực tiếp (đủ để trả lời trọng tâm) | relevant (và tính riêng `strict`) |
| null | Preview vẫn quá ngắn để quyết định | loại query khỏi metric |

Metric: `Hit@1/3/5` (có ít nhất một tài liệu relevant trong top-k), `Precision@5`,
`MRR`. Không dùng bootstrap, không khoảng tin cậy, không kappa, không nDCG.

## Giới hạn

- Nhãn do AI tạo, không có chuyên gia y tế xác nhận.
- Chỉ đánh giá retrieval (tài liệu lấy ra có liên quan), không đánh giá câu trả lời cuối.
- Candidate chỉ là top-5 của ba phương pháp nên không kết luận được "kho tri thức không có đáp án".
- Metric hiện chỉ trên 40/168 query vì còn 326 ca `null`.

## Test

```bash
.venv/bin/python -m unittest tests.unit.test_e2_2_basic_simple
./scripts/check.sh
```

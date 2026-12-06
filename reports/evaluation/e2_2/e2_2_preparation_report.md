> **Ghi chú (sau khi đơn giản hoá):** báo cáo này giữ nguyên nội dung lịch sử. Các file `calculate_metrics.py`, `test_e2_2_metrics.py`, `validate_judgments.py` cùng phần two-pass/adjudication/kappa/bootstrap đã được chuyển vào `archive_advanced/` và không dùng trong bản nộp; quy trình hiện hành xem `README.md`.

# E2.2 — Báo cáo chuẩn bị (Phần A)

- Ngày: 2026-12-06. Máy: Dell Inspiron 15 3520 (i5-1135G7, 16 GB RAM, không GPU rời).
- Không chạy Qwen/Gemini, không ingestion, không sửa ChromaDB/dataset/retrieval.
- Mọi kết quả dưới đây là **chuẩn bị**: metric chính thức của benchmark v2 **chưa được tính**
  vì chưa có nhãn relevance do người đọc tài liệu (xem mục 8–9).

## 1. Sửa lỗi khớp nhãn (q43 và toàn bộ pattern)

### 1.1. q43 — nhãn ban đầu, nguyên nhân, đề xuất

| Mục | Nội dung |
|---|---|
| Query thật | `q43 = "Tôi bị ốm."` (nhóm `mo_ho`) |
| Nhãn ban đầu | `expected_topic = "Khai thác triệu chứng ban đầu"`; pattern `tests/_recall_patterns.py`: `cảm\|cúm\|viêm hô hấp` |
| Cách chấm cũ | `re.search(pattern, title)` — khớp **chuỗi con**, không có ranh giới từ |
| Triệu chứng | 415 link vàng (các câu khác 47–77), trong đó 191 link chỉ khớp vì chữ "cảm" nằm trong "cảm thấy/cảm xúc" |
| Ví dụ dương tính giả | tiêu đề “… em **cảm** thấy chán ghét bản thân …” (tài liệu tâm lý) |
| Nguyên nhân | (a) lỗi khớp chuỗi con; (b) bản thân pattern không mô tả `expected_topic`: câu hỏi mơ hồ cần **hỏi lại**, không có tài liệu nào là “đúng” theo nghĩa retrieval |
| Sau khi sửa | khớp cụm từ + xử lý từ đa nghĩa ⇒ **bỏ 191 link do khớp sai, thêm 8 link nhờ biến thể cụm từ**, còn **232** |
| Đề xuất nhãn | loại q43 khỏi benchmark retrieval, chuyển sang bộ “câu mơ hồ” để đánh giá hành vi hỏi lại; **không** sửa bản ghi gốc |
| Trạng thái | `needs_human_review` (ghi trong `q43_matching_audit.json`) |

Không tự đổi nhãn để metric đẹp: q43 chỉ bị loại khỏi phép đo retrieval và được ghi rõ lý do.

### 1.2. Quy tắc khớp mới (`tools/matching.py`)

1. So khớp **cụm từ** trên dãy token liên tiếp (không phải chuỗi con).
2. Không phân biệt dấu (bắt “cam cum” = “cảm cúm”).
3. Từ đa nghĩa (`cảm`, `sốt`, `máu`, `tim`, `thận`, `gan`, `da`, `mắt`) **không khớp một mình**;
   chỉ khớp qua cụm ngữ cảnh bệnh (`cảm cúm`, `cảm lạnh`, `sốt xuất huyết`, …).
4. Bảng biến thể cho cụm có từ đệm (`viêm hô hấp` ≈ `viêm đường hô hấp` ≈ `nhiễm trùng hô hấp`).
5. Khớp `expected_topic` theo **token** (trước đây `w in text` khiến “tim” khớp “timi”).

Test: `tests/unit/test_eval_matching.py` — 12 test, gồm đúng bảng ví dụ yêu cầu
(“Em cảm thấy buồn” ✗, “Cảm xúc tiêu cực” ✗, “Bị cảm cúm” ✓, “Cảm lạnh” ✓,
“Viêm đường hô hấp” ✓, “Tôi chán ghét bản thân” ✗).

### 1.3. Ảnh hưởng lên các pattern khác

17/19 pattern thay đổi số link vàng (do khớp cụm từ thay vì chuỗi con):

| Pattern | Cũ | Mới | Ghi chú |
|---|---:|---:|---|
| q43 | 415 | 232 | bỏ 191 dương tính giả (đề xuất loại câu này) |
| q07 (viêm họng) | 77 | 103 | thêm “viêm amidan” (giảm false negative) |
| q39 (loãng xương) | 212 | 269 | thêm “gãy xương do loãng xương” |
| q03/q22/q37 (gút) | 47 | 46 | bỏ 1 do khớp chuỗi con |
| q16 (dị ứng) | 362 | 361 | bỏ 3 |
| còn lại | ±1–8 | | chủ yếu do biến thể cụm |

Tất cả 19 pattern vẫn còn ít nhất 1 tài liệu vàng (`all_patterns_have_gold = true`).

### 1.4. Tác động lên số liệu E2.1 (chấm lại, không truy vấn lại)

| Phương pháp | Hit@5 (rule cũ) | Hit@5 (rule mới) |
|---|---:|---:|
| Dense (bản E2.1, gộp theo khoảng cách) | 0,320 | 0,320 |
| Dense + Expansion | 0,320 | 0,340 |
| Hybrid | 0,440 | 0,460 |

Kết luận của E2.1 (Hybrid > Dense) **vẫn đúng hướng** nhưng xem mục 2: bản Dense của E2.1
không dùng thứ tự production nên đã bị đánh giá thấp.

## 2. Ổn định của Dense khi đổi K (`dense_k_stability.json`)

### 2.1. Prefix property (cùng pool, chỉ đổi K đầu ra)

| Kiểm tra | Kết quả |
|---|---|
| Top-1 của K=1 trùng top-1 của K=5 | **50/50** |
| Top-3 của K=3 trùng 3 kết quả đầu của K=5 | **50/50** |
| Top-5 của K=5 trùng 5 kết quả đầu của K=10 | **50/50** |
| Vi phạm prefix | **0** |

⇒ Không có lỗi ranking: cắt top K từ cùng một pool luôn giữ nguyên thứ tự.

Metric khi giữ nguyên pool (quy tắc nhãn cũ): K=1 Hit@1 0,200 · K=3 Hit@3 0,280 ·
K=5 Hit@5 0,340 · K=10 Hit@10 0,420.

### 2.2. Pool phụ thuộc K (như production: mỗi collection truy vấn `n=K`)

| K | Hit@1 | Hit@K | MRR@K |
|---:|---:|---:|---:|
| 1 | 0,260 | 0,260 | 0,260 |
| 3 | 0,260 | 0,360 | 0,300 |
| 5 | 0,260 | 0,480 | 0,329 |
| 10 | 0,260 | 0,560 | 0,338 |

Top-1 **không đổi** ở bất kỳ K (0/50 câu thay đổi) — tăng K chỉ thêm tài liệu phía sau.

### 2.3. Nguyên nhân thật của Hit@1 0,240 → 0,180 (E2 → E2.1)

Không phải do đổi K mà do **cách hợp nhất hai collection**:

- E2 (production): lấy bách khoa trước (2 tài liệu), rồi hỏi đáp (1) → top-1 thường là bài bách khoa.
- E2.1 (“dense5”): gộp hai collection rồi xếp theo khoảng cách → **45/50 câu đổi top-1**.
- Với đúng thứ tự production và cap 5: Hit@1 0,260, Hit@3 0,360, Hit@5 0,480, MRR 0,329,
  nDCG@5 0,251 — cao hơn hẳn bản gộp (0,180/0,240/0,320/0,225).

⇒ Bản “Dense (5)” trong E2.1 **không phải** baseline công bằng; E2.2 dùng lại Dense theo
thứ tự production (`tools/retrieval_methods.dense_cap`) cho mọi so sánh tiếp theo.

## 3. Chuẩn hoá context budget (`context_budget_comparison.json`)

Dùng đúng `MAX_CONTEXT_CHARS = 3000` và `_fit_budget` của production, cap 5 tài liệu,
trên 50 câu H+T:

| Phương pháp | Tài liệu/câu | Link/câu | Ký tự (trung bình) | Dùng budget (trung bình) | Tài liệu bị loại vì hết chỗ |
|---|---:|---:|---:|---:|---:|
| Dense (production order) | 4,78 | 3,82 | 2.784 | 92,8% | 11 (trên 50 câu) |
| Dense + Expansion | 5,00 | 2,12 | 2.238 | 74,6% | 0 |
| Hybrid | 5,00 | 2,42 | 2.180 | 72,7% | 0 |

Không câu nào vượt 3.000 ký tự. Dense gần như lấp đầy budget (98% ở trung vị) nhưng đa dạng
nguồn cao nhất; Hybrid dùng ít ký tự hơn ~600 vì đoạn QA bị cắt ở 350 ký tự.

Metric với quy tắc nhãn mới, cùng cap 5 (đã sửa thứ tự Dense):

| Metric | Dense | Dense + Expansion | Hybrid |
|---|---:|---:|---:|
| Hit@1 | 0,260 | 0,260 | 0,260 |
| Hit@3 | 0,360 | 0,340 | **0,420** |
| Hit@5 | **0,480** | 0,360 | 0,440 |
| MRR | 0,329 | 0,298 | **0,341** |
| nDCG@5 | 0,251 | **0,255** | 0,247 |

**Điều chỉnh quan trọng so với E2.1:** khi Dense được xếp đúng thứ tự production và cap 5,
Dense **không còn kém** Hybrid ở Hit@5 (0,480 vs 0,440) và gần bằng ở MRR (0,329 vs 0,341);
Hybrid chỉ còn nhỉnh ở Hit@3. Lợi thế của Hybrid trong E2.1 một phần do baseline Dense bị
đánh giá thấp. Với nhãn hiện tại (dựa trên tiêu đề), **chưa đủ cơ sở** kết luận Hybrid tốt hơn.

## 4. Cách chọn benchmark 150–200 câu (`prepare_benchmark.py`)

- Nguồn: `data/processed/eval.jsonl` (2.311 câu hỏi thật của người bệnh; 0 câu trùng khít KB
  đã xác nhận ở E1/E2). Không lấy câu từ KB, không sinh câu bằng LLM.
- Loại câu > 480 ký tự (giới hạn API 500).
- Loại câu đã dùng ở benchmark v1 / bộ H+T: **145 câu**.
- Loại câu trùng hoặc gần trùng (Jaccard shingle ≥ 0,70, `data_quality.find_duplicates`)
  với câu hỏi trong KB: **7 câu**.
- Loại câu gần trùng lặp trong nội bộ ứng viên: **2 câu**.
- Còn 2.096 ứng viên; lấy mẫu phân tầng theo quy tắc từ khoá (cấp cứu > thuốc > tâm thần >
  thai sản > nhi khoa > dinh dưỡng > tiêm chủng > triệu chứng/bệnh), seed 42.

Phân bố thực tế (168 câu):

| Nhóm | Mục tiêu | Thực tế |
|---|---:|---:|
| Triệu chứng và bệnh | 25–35 | 35 |
| Thuốc | 20–30 | 30 |
| Cấp cứu / sơ cứu | 15–20 | 16 |
| Nhi khoa | 15–20 | 25 |
| Dinh dưỡng | 10–15 | 12 |
| Sức khoẻ tâm thần | 15–20 | 15 |
| Tiêm chủng / dự phòng | 10–15 | 18 |
| Thai sản / sinh sản | 10–15 | 17 |
| Mơ hồ / ngoài phạm vi | 10–15 | **0** |

Nhóm mơ hồ không có nguồn độc lập (eval.jsonl không có câu dạng “Tôi bị ốm.”), nên ghi nhận
thiếu thay vì tạo câu giả. Tổng **168 câu**, đúng khoảng 150–200.

## 5. Kiểm tra rò rỉ (`check_leakage.py`, `benchmark_v2_leakage.json`)

| Kiểm tra | Kết quả |
|---|---|
| Trùng khít với câu hỏi KB | **0** |
| Gần trùng với câu hỏi KB (Jaccard ≥ 0,70) | **0 nhóm** |
| Trùng khít/gần trùng với benchmark v1 (150 câu) | 0 / 0 |
| Trùng khít/gần trùng với bộ H+T (50 câu) | 0 / 0 |
| Trùng lặp nội bộ benchmark v2 | 0 |
| Kết luận | **ĐẠT** |

## 6. Bể ứng viên pooled (`build_relevance_pool.py`)

- 3 phương pháp × 168 câu, mỗi phương pháp cap 5 tài liệu (Dense đúng thứ tự production).
- Hợp tài liệu, loại trùng theo (link, tiêu đề) — **không** loại theo link, vì hai chunk cùng
  bài có thể khác nội dung.
- Kết quả: **1.560 dòng** (trung bình 9,3 tài liệu/câu; min 7, max 12).
- Nguồn xuất hiện: chỉ dense 351 · chỉ expansion 202 · chỉ hybrid 258 · dense+expansion 167 ·
  dense+hybrid 111 · expansion+hybrid 292 · cả ba 179.
- Mỗi dòng có `retrieved_by`, `rank_dense`, `rank_expansion`, `rank_hybrid`, `text_preview`
  (600 ký tự đầu của đúng đoạn sẽ đưa vào context), `relevance = null`,
  `review_status = "needs_review"`.
- Chia 6 batch: `judgments/batch_01..06.jsonl` (~260 dòng mỗi batch).

## 7. Danh sách câu cần gán nhãn

`queries_needing_labels.md` — 168 câu, kèm nhóm, `tag_topic` và số tài liệu phải chấm.
`judgments/batch_*.jsonl` — toàn bộ 1.560 cặp cần chấm.

## 8. Schema relevance judgment

```json
{
  "query_id": "E2V2_001",
  "candidate_document_id": "doc_1a2b3c4d5e6f7a8b",
  "title": "…",
  "text_preview": "…600 ký tự…",
  "retrieved_by": ["dense", "hybrid"],
  "rank_dense": 2,
  "rank_expansion": null,
  "rank_hybrid": 1,
  "relevance": null,
  "review_status": "needs_review",
  "review_note": ""
}
```

- `relevance`: `0` (không hỗ trợ trả lời) · `1` (bổ trợ) · `2` (trả lời trực tiếp).
- `review_status`: `needs_review` | `reviewed` | `insufficient_context` | `conflicting_content`.
- Không gán 0 cho tài liệu chưa xem; không coi cùng chủ đề là đủ cho điểm 2.

## 9. Cách tính metric sau khi có nhãn

`calculate_metrics.py` (đã kiểm chứng bằng `tests/unit/test_e2_2_metrics.py` — 8 test):

| Metric | Công thức |
|---|---|
| Strict Hit@K | có ít nhất một tài liệu `relevance = 2` trong top K |
| Broad Hit@K | có ít nhất một tài liệu `relevance ≥ 1` trong top K |
| MRR | 1 / hạng của tài liệu `relevance = 2` đầu tiên |
| nDCG@K | gain: `2 → 3`, `1 → 1`, `0 → 0`; chuẩn hoá theo thứ tự tốt nhất của pool đã chấm |
| Precision@K | chỉ trên số tài liệu thật sự trả về; không coi tài liệu chưa chấm là irrelevant |
| Paired bootstrap | 10.000 lần, CI 95% cho chênh lệch, kèm số câu thắng/hòa/thua |

Điều kiện xuất metric chính thức: **100% dòng pool có nhãn**, không lỗi schema.
Hiện tại: `metrics_status.json` = 0/1.560, `official_metrics_available = false`.
Tệp `metrics_v2.json` hiện chỉ là ghi chú rằng lần chạy thử bằng nhãn ngẫu nhiên trong `/tmp`
không phải kết quả chính thức.

## 10. Rủi ro ground truth còn lại

1. Nhãn cũ của bộ H+T vẫn dựa trên **tiêu đề**, không đọc nội dung; 15/50 câu không có tài liệu
   vàng nào trong KB. Không dùng bộ này để kết luận cuối cùng.
2. q43 đã được xác định là câu không thể có tài liệu đúng; cần người xác nhận việc loại khỏi
   benchmark retrieval.
3. Bể ứng viên chỉ chứa top-5 của ba phương pháp: tài liệu đúng nằm ngoài top-5 của cả ba
   **không** được chấm ⇒ Recall thực tế có thể thấp hơn (pooled judgment chỉ đo trong phạm vi
   đã truy xuất, đây là chuẩn TREC hợp lý nhưng phải ghi rõ).
4. Mỗi batch 260 dòng: người chấm có thể mỏi → cần chấm theo batch, ghi chú lý do.
5. Benchmark lấy mẫu phân tầng không theo lưu lượng người dùng thật ⇒ kết quả **không** đại
   diện cho toàn bộ traffic.
6. Văn bản preview 600 ký tự: tài liệu dài có thể cần mở toàn văn trong ChromaDB để chấm đúng.

## 11. Tệp mới và lệnh đã chạy

Tệp mới (tất cả trong `reports/evaluation/e2_2/`): `benchmark_v2.jsonl`,
`benchmark_v2_meta.json`, `benchmark_v2_leakage.json`, `benchmark_v2_pool.jsonl`,
`benchmark_v2_pool_meta.json`, `benchmark_v2_judgments_template.jsonl`,
`judgments/batch_01..06.jsonl`, `queries_needing_labels.md`, `q43_matching_audit.json`,
`dense_k_stability.json`, `context_budget_comparison.json`, `metrics_status.json`,
`README.md`, `e2_2_preparation_report.md`, `tools/*.py` (9 file).
Test mới: `tests/unit/test_eval_matching.py`, `tests/unit/test_e2_2_metrics.py`.

Lệnh: `python -m unittest tests.unit.test_eval_matching`,
`audit_q43.py`, `analyze_dense_stability.py`, `context_budget.py`,
`prepare_benchmark.py`, `check_leakage.py`, `build_relevance_pool.py`,
`calculate_metrics.py` (chạy thử với nhãn ngẫu nhiên trong `/tmp`, không dùng kết quả),
`./scripts/check.sh`.

## 12. Trạng thái dữ liệu và Git

- Không ingestion, không `--apply`, không sửa `data/`, không đổi ChromaDB.
- Collection: `medical_kb` 19.166 · `medical_kb_v2` 19.830 · `medical_kb_v3` 25.197 ·
  `medical_kb_vimedaqa` 17.952 (không đổi).
- HEAD `d510146`, nhánh `LQH/test`; không commit/push/reset/checkout/restore/stash;
  các thay đổi A–D và báo cáo E1/E2/E2.1 giữ nguyên (chỉ thêm tệp mới trong `reports/` và
  `tests/unit/`).

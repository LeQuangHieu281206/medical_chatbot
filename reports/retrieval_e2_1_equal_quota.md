# E2.1 — So sánh Retrieval với cùng giới hạn 5 tài liệu

- Ngày chạy: 2026-12-06, máy Dell Inspiron 15 3520 (i5-1135G7, 16 GB RAM, không GPU rời).
- HEAD: `d510146` (nhánh `LQH/test`), không commit/push/reset/checkout/stash, không đổi branch.
- Không chạy Qwen/Ollama/Gemini. Không đổi cấu hình production, không ingestion, không sửa ChromaDB/dataset.

## 1. Môi trường và dữ liệu

| Mục | Giá trị |
|---|---|
| KB runtime | `medical_kb_v3` — 25.197 document, nguồn cấu hình `default` |
| Kho bách khoa | `medical_kb_vimedaqa` — 17.952 document |
| Embedding | `intfloat/multilingual-e5-small` (local, CPU), 1 instance dùng chung cho cả ba phương pháp |
| Benchmark | **H+T = 50 câu** (H = 19, T = 31) — đúng bộ E2, không thêm/bớt câu nào, không sửa ground truth |
| Nhãn | H: regex bệnh đúng do người viết trong `tests/_recall_patterns.py`; T: ≥80% từ khoá nội dung của `expected_topic` (người viết trong `data/sources/eval_answers_50.jsonl`) xuất hiện trong tiêu đề tài liệu; tài liệu có link thuộc tập link vàng cũng tính là liên quan |
| Đo | Mỗi câu × 3 phương pháp, cache vector bị xoá trước mỗi lần đo; 2 vòng warm-up mỗi phương pháp trước khi đo |

Nhóm P (150 câu theo URL) **không** được dùng trong báo cáo này.

## 2. Cấu hình ba phương pháp (chỉ dùng cho thí nghiệm offline)

| Mã | Cách lấy tài liệu | Cap |
|---|---|---|
| A — `dense5` | Dense thuần trên **cùng bể ứng viên mà hybrid dùng** (`POOL=20` mỗi collection), gộp hai collection, xếp theo khoảng cách cosine tăng dần | 5 |
| B — `expand5` | Parent Expansion **nguyên logic production** (`_encyc_docs`: bài hạng 1 + tối đa 3 mục cùng `link`, ngưỡng `SECTION_MAX_DISTANCE=0,12`) trước, sau đó thêm tài liệu QA theo khoảng cách | 5 |
| C — `hybrid5` | **Nguyên `_retrieve_hybrid` của production**: dense POOL=20 + BM25 tại chỗ + RRF (`k=60`, `k1=1,5`, `b=0,75`), quota 2 bách khoa + 3 QA | 5 |

Điểm khác production duy nhất: E2 dùng quota thật (A = 2+1 = 3 tài liệu; B ≈ 3; C = 2+3 = 5). Ở đây A/B được mở rộng lên 5 vị trí **bằng chính thứ hạng của chúng** để so sánh công bằng về số lượng. Không tham số nào của fusion/RRF/quota production bị sửa (script gọi lại đúng các hàm hiện có: `_query`, `_encyc_docs`, `_retrieve_hybrid`, `_fit_budget`, `hybrid.fuse/Pool`).

## 3. Xác nhận giới hạn 5 tài liệu

- Cả ba phương pháp trả **đúng 5,00 tài liệu/câu** (đo được: `docs_mean = 5.0` cho cả ba); không phương pháp nào lấp thêm tài liệu giả.
- Số **link khác nhau** trung bình trong 5 vị trí: Dense 1,24 · Expansion 2,12 · Hybrid 2,42 (dense gom nhiều đoạn cùng một bài hơn).
- Cùng collection, cùng embed model, cùng một `MedicalChatbot` instance → cùng nguồn dữ liệu.

## 4. Metrics tổng thể (H+T, n = 50)

| Metric | A. Dense (5) | B. Dense + Expansion (5) | C. Hybrid (5) |
|---|---:|---:|---:|
| Hit@1 | 0,180 | **0,260** | **0,260** |
| Hit@3 | 0,240 | 0,320 | **0,420** |
| Hit@5 | 0,320 | 0,320 | **0,440** |
| MRR | 0,225 | 0,287 | **0,341** |
| nDCG@5 | 0,194 | **0,251** | 0,246 |
| Tài liệu/câu | 5,00 | 5,00 | 5,00 |

Khoảng tin cậy 95% (Wilson) cho chênh lệch chính:

| Phương pháp | Hit@3 | Hit@5 |
|---|---|---|
| Dense | 0,240 [0,143; 0,374] | 0,320 [0,208; 0,458] |
| Expansion | 0,320 [0,208; 0,458] | 0,320 [0,208; 0,458] |
| Hybrid | 0,420 [0,294; 0,558] | 0,440 [0,312; 0,577] |

Các khoảng này **chồng lấn**: hướng chênh lệch nhất quán với E2 nhưng với n=50 chưa đủ để khẳng định chắc chắn.

### So với E2 (quota production, số tài liệu khác nhau)

| Metric | E2 Dense (3,0) | E2 Dense+Exp (3,1) | E2 Hybrid (5,0) | E2.1 Dense (5) | E2.1 Exp (5) | E2.1 Hybrid (5) |
|---|---:|---:|---:|---:|---:|---:|
| Hit@1 | 0,240 | 0,240 | 0,220 | 0,180 | 0,260 | 0,260 |
| Hit@3 | 0,280 | 0,280 | 0,400 | 0,240 | 0,320 | 0,420 |
| Hit@5 | 0,280 | 0,280 | 0,440 | 0,320 | 0,320 | 0,440 |
| MRR | 0,257 | 0,257 | 0,311 | 0,225 | 0,287 | 0,341 |
| nDCG@10 / @5 | — / — | — / — | — / — | 0,194 | 0,251 | 0,246 |

Lưu ý: E2 Dense xếp hạng theo thứ tự production (2 bách khoa trước, 1 QA sau), E2.1 Dense gộp hai collection theo khoảng cách — nên Hit@1 giảm (0,240 → 0,180) dù Hit@5 tăng (0,280 → 0,320).

## 5. Theo tầng nhãn

| Tầng | Metric | Dense (5) | Expansion (5) | Hybrid (5) |
|---|---|---:|---:|---:|
| H (19, người viết regex) | Hit@1 | 0,211 | 0,316 | **0,368** |
| H | Hit@3 | 0,263 | 0,474 | **0,579** |
| H | Hit@5 | 0,421 | 0,474 | **0,632** |
| H | MRR | 0,274 | 0,386 | **0,475** |
| H | nDCG@5 | 0,195 | 0,263 | **0,306** |
| T (31, `expected_topic`) | Hit@1 | 0,161 | **0,226** | 0,194 |
| T | Hit@3 | 0,226 | 0,226 | **0,323** |
| T | Hit@5 | 0,258 | 0,226 | **0,323** |
| T | MRR | 0,195 | 0,226 | **0,258** |
| T | nDCG@5 | 0,193 | **0,244** | 0,210 |

## 6. Theo loại câu hỏi (số câu tìm đúng tài liệu liên quan trong top-5)

| Loại | n | Dense | Expansion | Hybrid |
|---|---:|---:|---:|---:|
| benh | 10 | 9 | 9 | 9 |
| trieu_chung | 18 | 3 | 4 | **9** |
| phong_benh | 6 | 3 | 3 | 4 |
| mo_ho | 4 | 1 | 0 | 0 |
| thuoc_dieu_tri | 8 | 0 | 0 | 0 |
| khan_cap | 4 | 0 | 0 | 0 |
| **Tổng đúng** | 50 | 16 | 16 | 22 |

Không suy luận cho `thuoc_dieu_tri` (8), `khan_cap` (4), `mo_ho` (4): mẫu quá nhỏ.

**Bao nhiêu câu thực sự có tài liệu vàng?** Quét toàn bộ tiêu đề hai collection theo đúng tiêu chí nhãn: **15/50 câu không có tài liệu nào khớp** (8 `thuoc_dieu_tri`, 3 `mo_ho`, 2 `phong_benh`, 2 `khan_cap` — q47, q48). Với 35 câu còn lại, Hit@5 là:

| Phương pháp | Hit@5 (n=35, chỉ câu có tài liệu vàng) |
|---|---:|
| Dense (5) | 0,457 (16/35) |
| Expansion (5) | 0,457 (16/35) |
| Hybrid (5) | **0,629 (22/35)** |

12 câu có tài liệu vàng nhưng **cả ba** đều trượt: q04, q05, q06, q08, q09, q11, q12, q17, q18, q21, q49, q50 — đây là lỗi truy xuất thật, không phải thiếu dữ liệu.

## 7. Latency (warm, cache vector bị xoá trước mỗi phép đo, không gồm LLM)

| Phương pháp | Retrieval median | Retrieval P95 | Encode median | Encode P95 | Tổng median |
|---|---:|---:|---:|---:|---:|
| Dense (5) | 7,1 ms | 13,5 ms | 29,3 ms | 36,2 ms | 36,5 ms |
| Expansion (5) | 22,5 ms | 29,1 ms | 28,4 ms | 36,5 ms | 50,9 ms |
| Hybrid (5) | 10,0 ms | 14,8 ms | 27,6 ms | 35,1 ms | 37,7 ms |

Encode được đo riêng (cache đã xoá) nên ba phương pháp đều trả chi phí nhúng của chính nó; retrieval không dùng lại vector nào từ lần trước. Thời gian retrieval của Expansion cao gấp ~2,2 lần Dense vì phải thêm một truy vấn `where={"link": ...}` cho các mục cùng bài.

## 8. Bảng theo từng câu

| ID | Tầng | Loại | Hạng đúng Dense | Hạng đúng Exp | Hạng đúng Hybrid | Ghi chú |
|---|---|---|---:|---:|---:|---|
| q01 | T | trieu_chung | 5 | – | 2 | khác biệt |
| q02 | H | trieu_chung | 4 | – | 1 | khác biệt |
| q03 | H | trieu_chung | 1 | 1 | 1 | cả ba đúng |
| q04 | H | trieu_chung | – | – | – | không thấy tài liệu đúng |
| q05 | H | trieu_chung | – | – | – | không thấy tài liệu đúng |
| q06 | T | trieu_chung | – | – | – | không thấy tài liệu đúng |
| q07 | H | trieu_chung | – | 1 | 1 | khác biệt |
| q08 | H | trieu_chung | – | – | – | không thấy tài liệu đúng |
| q09 | H | trieu_chung | – | – | – | không thấy tài liệu đúng |
| q10 | T | trieu_chung | – | – | 2 | chỉ hybrid đúng |
| q11 | H | trieu_chung | – | – | – | không thấy tài liệu đúng |
| q12 | H | trieu_chung | – | – | – | không thấy tài liệu đúng |
| q13 | T | trieu_chung | – | – | 2 | chỉ hybrid đúng |
| q14 | H | trieu_chung | – | 2 | 2 | khác biệt |
| q15 | H | trieu_chung | – | 1 | 2 | khác biệt |
| q16 | H | trieu_chung | – | – | 1 | chỉ hybrid đúng |
| q17 | T | trieu_chung | – | – | – | không thấy tài liệu đúng |
| q18 | T | trieu_chung | – | – | – | không thấy tài liệu đúng |
| q19 | T | benh | 1 | 1 | 1 | cả ba đúng |
| q20 | T | benh | 1 | 1 | 1 | cả ba đúng |
| q21 | T | benh | – | – | – | không thấy tài liệu đúng |
| q22 | H | benh | 1 | 3 | 3 | cả ba đúng |
| q23 | H | benh | 1 | 1 | 1 | cả ba đúng |
| q24 | T | benh | 2 | 1 | 2 | cả ba đúng |
| q25 | T | benh | 1 | 1 | 1 | cả ba đúng |
| q26 | T | benh | 1 | 1 | 1 | cả ba đúng |
| q27 | T | benh | 1 | 1 | 1 | cả ba đúng |
| q28 | H | benh | 1 | 1 | 1 | cả ba đúng |
| q29–q36 | T | thuoc_dieu_tri | – | – | – | không thấy tài liệu đúng (8 câu) |
| q37 | H | phong_benh | – | – | 5 | chỉ hybrid đúng |
| q38 | T | phong_benh | – | – | – | không thấy tài liệu đúng |
| q39 | H | phong_benh | 5 | 2 | 2 | cả ba đúng |
| q40 | H | phong_benh | 2 | 1 | 1 | cả ba đúng |
| q41 | T | phong_benh | 3 | 1 | 1 | cả ba đúng |
| q42 | T | phong_benh | – | – | – | không thấy tài liệu đúng |
| q43 | H | mo_ho | 4 | – | – | dương tính giả của nhãn (xem 9.2) |
| q44–q46 | T | mo_ho | – | – | – | không thấy tài liệu đúng |
| q47–q50 | T | khan_cap | – | – | – | không thấy tài liệu đúng |

Ca chỉ một phương pháp đúng: **chỉ Dense** = q43 (nhưng là dương tính giả của nhãn — xem 9.2, nên thực chất **không có ca nào Dense thắng Hybrid**); **chỉ Expansion** = ∅; **chỉ Hybrid** = q10, q13, q16, q37. Dense đúng mà Hybrid sai: q43. Hybrid đúng mà Dense sai: q07, q10, q13, q14, q15, q16, q37.

**Kiểm chứng q43:** tài liệu “đúng” ở hạng 4 có tiêu đề chứa cụm *“em **cảm** thấy chán ghét bản thân”*, khớp regex `cảm|cúm|viêm hô hấp` — không liên quan đến câu hỏi “Tôi bị ốm.”, và link của nó **không** nằm trong tập link vàng. Vì pattern quá chung, tập link vàng của q43 có tới **415 link** (các câu khác chỉ vài link). Đây là lỗi tiêu chí nhãn, không phải ưu thế của Dense.

## 9. Phân tích

**9.1. Dense có cải thiện khi được 5 vị trí?** Có, nhưng chỉ ở mốc 5: Hit@5 0,280 (E2, 3 tài liệu) → 0,320 (5 tài liệu); Hit@1 giảm 0,240 → 0,180 do thứ tự xếp hạng đổi (gộp hai collection theo khoảng cách thay vì ưu tiên bách khoa). Tức là thêm vị trí giúp “có tài liệu đúng” chứ không giúp xếp đúng lên đầu.

**9.2. Chất lượng ground truth có vấn đề?** q43 là ca nghi lỗi nhãn: câu hỏi “Tôi bị ốm.” thuộc nhóm `mo_ho`, nhưng `tests/_recall_patterns.py` gán pattern `cảm|cúm|viêm hô hấp`, và tài liệu được tính “đúng” ở hạng 4 là một Q&A về tâm lý, khớp nhãn **chỉ vì tiêu đề chứa cụm “em cảm thấy chán ghét bản thân”** (regex khớp chuỗi con “cảm”); link của tài liệu đó không nằm trong tập link vàng, nên đây là dương tính giả của phép khớp tiêu đề. Vì vậy “Dense đúng / Hybrid sai” ở q43 **không phải** bằng chứng Dense tốt hơn. Loại q43 (phân tích độ nhạy, n=49): Hit@1 0,184 / 0,265 / 0,265; Hit@3 0,245 / 0,327 / **0,429**; Hit@5 0,306 / 0,327 / **0,449** — kết luận không đổi, thậm chí khoảng cách Hit@5 nới rộng. Trong 12 câu 0 điểm ở `khan_cap`/`thuoc_dieu_tri`, **10 câu** (8 thuốc + q47, q48) không có tài liệu vàng nào trong KB nên 0 điểm là do thiếu dữ liệu; **q49, q50 vẫn có tài liệu vàng** và cả ba phương pháp đều trượt — đó là lỗi truy xuất thật. Tổng cộng 15/50 câu không có tài liệu vàng; 12/35 câu có vàng vẫn bị cả ba trượt.

**9.3. Hybrid còn vượt Dense khi cùng 5 tài liệu?** Có, ở các mốc quan trọng: Hit@3 +0,18, Hit@5 +0,12, MRR +0,116, nDCG@5 +0,052 so với Dense; và vượt Expansion ở Hit@3 (+0,10), Hit@5 (+0,12), MRR (+0,054) nhưng **hòa Hit@1** (0,260) và **kém hơn Expansion ở nDCG@5** (0,246 vs 0,251). Kết luận: lợi thế của hybrid **không chỉ** đến từ việc trả nhiều tài liệu hơn — khi số tài liệu bằng nhau, hybrid vẫn đưa được tài liệu đúng vào top-3/top-5 nhiều hơn. Nhưng lợi thế **không** nằm ở việc xếp tài liệu đúng lên hạng 1.

**9.4. Parent Expansion có cải thiện?** Có, rõ hơn E2: Hit@1 0,180 → 0,260, MRR 0,225 → 0,287, nDCG@5 0,194 → 0,251, nhưng Hit@5 **không đổi** (0,320). Cơ chế: expansion chiếm các vị trí đầu bằng bài chính/mục cùng bài nên cải thiện thứ hạng, đồng thời **đẩy bớt** tài liệu QA đúng ra khỏi top-5 (đó là lý do q01/q02 mất tài liệu đúng khi bật expansion).

**9.5. Hybrid cải thiện thứ hạng hay chỉ nhồi thêm tài liệu?** Cả hai nhưng chủ yếu là “đưa tài liệu đúng vào top-5”: MRR tăng +0,054 so với Expansion (thứ hạng tốt hơn một chút) trong khi Hit@5 tăng +0,12. So với Dense, MRR tăng +0,116 và Hit@5 +0,12 — tức hybrid vừa tìm thấy nhiều hơn vừa xếp cao hơn.

**9.6. Nhóm yếu:** `trieu_chung` mới là nhóm được hybrid cứu rõ nhất (3 → 9 trên 18 câu). `benh` đã bão hòa (9/10) ở cả ba. `thuoc_dieu_tri` (0/8) và `khan_cap` (0/4) không cải thiện; phần lớn là thiếu tài liệu nguồn (10/12 câu không có tài liệu vàng), riêng q49/q50 có tài liệu vàng mà vẫn trượt — đó là lỗi truy xuất thật, không phải lỗi fusion.

## 10. Giới hạn và rủi ro sai lệch

1. **n = 50** → khoảng tin cậy rộng, các CI chồng lấn; chênh lệch 0,10–0,18 chưa đủ ý nghĩa thống kê.
2. **Nhãn dựa trên tiêu đề tài liệu**, không đọc nội dung: tài liệu đúng nhưng tiêu đề không chứa từ khoá bị tính sai; ngược lại link dùng chung trang có thể tạo dương tính giả (q43).
3. **Nhóm T** dùng `expected_topic` do người viết nhưng khớp tự động (≥80% từ khoá) → một phần nhãn là suy diễn. Regex của H cũng khớp theo **chuỗi con**: q43 khớp “cảm” trong “cảm thấy”, tạo 415 link vàng và một dương tính giả. Nên chuyển sang khớp theo ranh giới từ và/hoặc kiểm tra nội dung.
4. **A/B không phải cấu hình production**: để công bằng số lượng, tài liệu được lấy tới 5 vị trí theo thứ hạng của chính phương pháp; production vẫn 2+1 (dense) và 2+3 (hybrid). Kết quả này **không** nói gì về việc tăng quota production.
5. **Cùng 5 tài liệu nhưng khác độ đa dạng nguồn**: dense trung bình 1,24 link, hybrid 2,42 link → 5 “tài liệu” không hoàn toàn tương đương về lượng thông tin.
6. **Không có Precision@K**: chưa gán nhãn cho toàn bộ tài liệu trong top-5, nên tài liệu không khớp tiêu chí không bị coi là không liên quan.
7. Latency đo trên CPU đang chạy nền (hệ điều hành + ChromaDB), chỉ so sánh tương đối giữa ba phương pháp trong cùng phiên.

## 11. Kết luận

- Không có câu nào Dense thắng Hybrid một cách thực chất: ca duy nhất (q43) là dương tính giả của tiêu chí nhãn; loại q43 thì khoảng cách còn rộng hơn (Hit@5 0,306 vs 0,449).
- Ở **cùng giới hạn 5 tài liệu**, Hybrid vẫn tốt hơn Dense về Hit@3 (0,420 vs 0,240), Hit@5 (0,440 vs 0,320) và MRR (0,341 vs 0,225), và tốt hơn Dense+Expansion ở Hit@3/5 và MRR. Vì vậy **lợi thế của hybrid không chỉ là trả nhiều tài liệu hơn**.
- Tuy nhiên lợi thế **không** thể hiện ở hạng 1 (hòa Expansion 0,260; chỉ +0,08 so với Dense) và nDCG@5 của Expansion còn nhỉnh hơn (0,251 vs 0,246). Không có bằng chứng để nói hybrid “xếp hạng tốt hơn” một cách tổng quát.
- Parent Expansion có tác dụng thật ở cấu hình 5 vị trí (Hit@1 +0,08, MRR +0,062, nDCG@5 +0,057 so với dense5) nhưng nó **thay chỗ** tài liệu QA đúng, nên Hit@5 không tăng.
- **Không nên đổi production dựa trên lần đo này**: n=50, CI chồng lấn, nhãn còn lỗi (q43), 15/50 câu không có tài liệu vàng trong KB và 12/35 câu có vàng vẫn bị cả ba trượt. Trước khi quyết định cần: (a) mở rộng ground truth lên ≥150–200 câu có nhãn đọc tay ở mức chunk, (b) sửa quy tắc khớp để không credit theo link dùng chung, (c) đo lại cùng một quy trình.
- Không thay đổi top-k, trọng số RRF, embedding model, chunking hay pipeline. Không ingestion, không sửa ChromaDB.

## 12. Tệp sinh ra và lệnh đã chạy

| Tệp | Nội dung |
|---|---|
| `reports/retrieval_e2_1_equal_quota.md` | báo cáo này |
| `reports/retrieval_e2_1_equal_quota.json` | metric + bảng từng câu + ca khác biệt + latency |
| `reports/evaluation/e2_1_equal_quota_runs_20261206_101405.jsonl` | kết quả thô từng câu × phương pháp (top-5, hạng, link, distance, thời gian) |
| `reports/evaluation/tools/e2_1_equal_quota.py` | script thí nghiệm (tái dùng `MedicalChatbot._query/_encyc_docs/_retrieve_hybrid/_fit_budget`, `hybrid.fuse`, `encode_query`) |

Lệnh: `git status --short`, `git branch --show-current`, `git log -1 --oneline`,
`.venv/bin/python reports/evaluation/tools/e2_1_equal_quota.py`.
Không sửa file nguồn nào; không chạy Qwen; không đụng `data/`, `app/db/`.

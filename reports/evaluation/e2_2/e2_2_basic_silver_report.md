# E2.2 — Kết quả cơ bản trên nhãn silver đã xử lý

- Tạo lúc: 2026-12-06T18:34:17
- Nguồn nhãn: `reports/evaluation/e2_2/silver_judgments/silver_adjudicated.jsonl` (168 query, 326 nhãn null còn lại)
- Nhãn do **AI tạo** (model `qwen3.5:9b (nhãn silver gốc)`), **không có bác sĩ/chuyên gia xác nhận**.

## 1. Dữ liệu đánh giá

- Benchmark: 168 câu hỏi tiếng Việt về sức khoẻ trẻ em/phụ nữ.
- Mỗi câu có 5–12 tài liệu ứng viên (union top-5 của 3 phương pháp).
- Ba phương pháp so sánh: Dense, Query Expansion, Hybrid.
- Đánh giá **retrieval** (tài liệu lấy ra có liên quan không), không đánh giá câu trả lời cuối.

## 2. Cách chấm relevance 0/1/2

| mức | ý nghĩa | dùng trong metric |
|---|---|---|
| 0 | Không hỗ trợ trả lời (lạc chủ đề, chỉ trùng từ khoá) | không tính là relevant |
| 1 | Hỗ trợ một phần (bối cảnh, cảnh báo, thông tin phụ) | **relevant** |
| 2 | Hỗ trợ trực tiếp (đủ để trả lời trọng tâm) | **relevant** (và tính riêng strict) |
| null | Preview vẫn quá ngắn để quyết định | loại query khỏi metric |

## 3. Các ca còn thiếu ngữ cảnh

- Hiện còn **326 candidate** chưa có nhãn (preview 320 ký tự chưa đủ để chấm).
- Chưa chấm lại: bước chấm lại một lượt với preview dài hơn đang chờ chạy trên Colab
  (script `tools/resolve_insufficient_simple.py`, notebook `colab/resolve_simple_colab.ipynb`).
- Vì vậy mọi metric dưới đây chỉ tính trên **40 query** đã có đủ nhãn; 128 query bị loại.
- Khi có nhãn mới, chạy lại đúng lệnh này với `--labels silver_judgments/silver_resolved_simple.jsonl`.


## 4. Số nhãn null trước/sau

| | trước | sau |
|---|---:|---:|
| candidate null | 326 | 326 |
| candidate đã có nhãn 0/1/2 | 1234 | 1234 |

## 5. Số query dùng được trước/sau

| | trước | sau |
|---|---:|---:|
| query dùng được (mọi candidate đã có nhãn) | 40 | 40 |
| query bị loại khỏi metric | 128 | 128 |

## 6–7. Metric cơ bản và so sánh ba phương pháp

Chỉ tính trên các query mà cả ba phương pháp đều có đủ nhãn (**40 query**).

| phương pháp | Hit@1 | Hit@3 | Hit@5 | Precision@5 | MRR | số query |
|---|---:|---:|---:|---:|---:|---:|
| Dense | 0.600 | 0.825 | 0.850 | 0.544 | 0.705 | 40 |
| Query Expansion | 0.600 | 0.950 | 1.000 | 0.710 | 0.746 | 40 |
| Hybrid | 0.575 | 0.975 | 1.000 | 0.735 | 0.744 | 40 |

Bảng trên toàn bộ query chấm được của từng phương pháp (số query có thể khác nhau):

| phương pháp | Hit@1 | Hit@3 | Hit@5 | Precision@5 | MRR | số query |
|---|---:|---:|---:|---:|---:|---:|
| Dense | 0.614 | 0.818 | 0.841 | 0.522 | 0.709 | 44 |
| Query Expansion | 0.557 | 0.957 | 0.986 | 0.657 | 0.719 | 70 |
| Hybrid | 0.482 | 0.952 | 1.000 | 0.658 | 0.679 | 83 |

Hit@5 cao nhất trên tập chung: **Query Expansion**. Chênh lệch nhỏ giữa các phương pháp không đủ để kết luận phương pháp nào tốt hơn về mặt y khoa.

Mức 2 (liên quan trực tiếp) — Hit@1 / Hit@3 / Hit@5:

| phương pháp | strict Hit@1 | strict Hit@3 | strict Hit@5 |
|---|---:|---:|---:|
| Dense | 0.200 | 0.275 | 0.350 |
| Query Expansion | 0.200 | 0.325 | 0.500 |
| Hybrid | 0.150 | 0.450 | 0.575 |

## 8. Ví dụ (phương pháp Hybrid)

**Đúng tiêu biểu** (tài liệu hạng 1 được chấm 2):

| câu hỏi | tài liệu hạng 1 | nhãn |
|---|---|---:|
| Hoa mắt chóng mặt rồi ngất, tỉnh dậy thấy đau đầu nhẹ sau có sao không | Đau đầu khi ho - Các triệu chứng thường gặp - Đau đầu thứ phát | 2 |
| tôi đang cai sữa cho bé mà bé khóc quá, có khi nào bé bị chấn động về  | Rối loạn lo âu chia ly - Làm thế nào để để cùng con bạn vượt qua giai  | 2 |
| Hạ canxi máu có chữa được không? | Điều trị hạ canxi máu - Hạ canxi máu không có triệu chứng | 2 |

**Sai tiêu biểu** (cả top-5 đều bị chấm 0):

_Không có ví dụ._

## 9. Giới hạn

- Nhãn **do AI tạo** theo rubric mô tả trong báo cáo; không phải nhãn người.
- **Không có bác sĩ/chuyên gia y tế** nào kiểm tra hay xác nhận nhãn.
- Đánh giá **không dùng để chứng minh chatbot an toàn hay chính xác về y khoa**.
- Chỉ đánh giá retrieval (tài liệu có liên quan), không đánh giá chất lượng câu trả lời cuối.
- Candidate chỉ là top-5 của ba phương pháp, nên không kết luận được "kho tri thức không có đáp án".
- 128 query còn bị loại vì có candidate null; metric chỉ trên phần chấm được.


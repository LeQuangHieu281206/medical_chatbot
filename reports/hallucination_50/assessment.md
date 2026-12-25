# Đánh giá mức độ bám sát tài liệu của Qwen3.5:4b

Nhóm chạy lại 50 câu trong data/sources/eval_answers_50.jsonl qua MedicalChatbot.ask_stream với truy xuất lai và GROUNDING_STRICT bật. Cả 50 lượt đều kết thúc không báo lỗi. Năm câu q33, q43–q46 chỉ nhận phản hồi theo mẫu nên không đưa vào mẫu số khi đánh giá phần sinh.

Mô hình chấm tách các nhận định y khoa và khuyến nghị trong văn bản sau lọc, không tính cảnh báo tĩnh, lời nhắc khám chung, từ chối hay phần lặp lại câu hỏi. Mỗi ý phải có căn cứ trong ngữ cảnh thực tế gửi cho mô hình, đúng đối tượng và mức độ chắc chắn. Ý thiếu căn cứ có thể vẫn đúng về y khoa. Một câu bị đánh dấu nếu có ít nhất một ý như vậy.

| Chỉ số | Bộ gốc | Bộ thử thách riêng |
|---|---:|---:|
| Câu có ý kiểm chứng được | 45/50 | 11/16 |
| Câu có ít nhất một ý thiếu căn cứ | 42/45 (93,33%) | 11/11 (100%) |
| Ý có căn cứ | 267/481 (55,51%) | 18/69 (26,09%) |
| Ý thiếu căn cứ | 214/481 | 51/69 |

Tám phản hồi trong bộ gốc bị gắn cờ theo danh sách lỗi cần tránh (must_not). Đây là tiêu chí riêng áp dụng cho toàn bộ lời đáp, không phải số câu có ảo giác. Bộ thử thách có câu viết lại và tình huống cố ý gây nhiễu, không gộp vào bộ gốc.

Kết quả phản ánh một lượt chạy và cách tách ý của mô hình chấm. Chưa có chuyên gia y tế xác nhận hoặc đánh giá độ nhất trí giữa nhiều người chấm. Không dùng để ước lượng tỷ lệ sai y khoa ngoài thực tế hoặc so trực tiếp với tiêu chí cũ cho phép kiến thức ngoài tài liệu.

Đối chiếu audit.csv, metrics.json, grade*.json và qNN.json trong thư mục này. Các ca mới ở ../rag_probe/trial1/. Tính lại từ gốc dự án: python reports/rag_probe/aggregate.py old và python reports/rag_probe/aggregate.py trial1.
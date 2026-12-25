# CHƯƠNG 3. KIẾN TRÚC HỆ THỐNG CHATBOT

Chương 2 đã trình bày các khái niệm nền tảng của mô hình ngôn ngữ lớn, kỹ thuật sinh văn bản có truy xuất (RAG), biểu diễn vector, cơ sở dữ liệu vector và nhận dạng thực thể có tên. Chương 3 chuyển các khái niệm đó thành một kiến trúc cụ thể: xác định yêu cầu và phạm vi của hệ thống, mô tả kiến trúc tổng thể, luồng xử lý một câu hỏi và các thành phần kỹ thuật.

## 3.1. Yêu cầu và phạm vi

### 3.1.1. Yêu cầu chức năng

Hệ thống được xây dựng để trả lời câu hỏi sức khoẻ bằng tiếng Việt dựa trên kho tri thức nội bộ, với các yêu cầu chức năng chính sau:

1. Tiếp nhận câu hỏi tiếng Việt dạng văn bản, kể cả câu viết không dấu, dùng teencode hoặc viết tắt y tế, và chuẩn hoá câu hỏi trước khi xử lý.
2. Chỉ trả lời các câu hỏi thuộc lĩnh vực sức khoẻ và y tế của con người. Câu hỏi ngoài chủ đề bị từ chối bằng một thông điệp cố định, không gọi mô hình ngôn ngữ lớn.
3. Không đưa ra liều dùng thuốc cụ thể. Câu hỏi về liều lượng được trả lời bằng văn bản cố định hướng dẫn người đọc xem nhãn thuốc hoặc hỏi bác sĩ, dược sĩ.
4. Nhận diện thực thể y tế trong câu hỏi (triệu chứng/bệnh, thuốc, thủ thuật y tế) để hiển thị cho người dùng và bổ sung vào truy vấn truy xuất.
5. Truy xuất các đoạn tài liệu liên quan từ kho tri thức và sinh câu trả lời chỉ dựa trên các tài liệu đó.
6. Với tình huống có dấu hiệu cấp cứu, đặt cảnh báo gọi 115 hoặc đến cơ sở y tế lên đầu câu trả lời; với câu hỏi quá mơ hồ, hỏi lại triệu chứng thay vì đoán bệnh.
7. Phát câu trả lời theo dòng để người dùng đọc được ngay trong lúc mô hình đang sinh văn bản.

### 3.1.2. Yêu cầu phi chức năng

- **Chạy cục bộ trên phần cứng phổ thông:** toàn bộ mô hình nhúng, NER, cơ sở dữ liệu vector và mô hình sinh chạy trên máy cá nhân không có GPU rời; dữ liệu câu hỏi không gửi ra bên ngoài.
- **Kiểm soát an toàn theo chiều sâu:** nguyên tắc "không tin tuyệt đối vào mô hình ngôn ngữ" được thể hiện ở nhiều tầng: lọc trước khi truy xuất, ràng buộc trong câu lệnh hệ thống, lọc hậu kỳ sau khi sinh và ghi chú an toàn cố định.
- **Tái lập và kiểm chứng được:** thông tin kỹ thuật (vùng lọc chủ đề, khoảng cách, thực thể, tài liệu truy xuất) vẫn được giữ trong dữ liệu phản hồi và hiển thị khi bật chế độ gỡ lỗi.
- **Chịu lỗi:** lỗi nạp mô hình, lỗi cơ sở dữ liệu hay lỗi mô hình sinh đều được bắt và báo bằng thông điệp dễ hiểu, không để giao diện treo.

### 3.1.3. Phạm vi

- **Nội dung:** chỉ cung cấp thông tin sức khoẻ phổ thông (triệu chứng, bệnh thường gặp, phòng bệnh, dinh dưỡng, vaccine, thuốc ở mức thông tin chung). Hệ thống không chẩn đoán, không kê đơn, không thay thế bác sĩ.
- **Chủ thể y tế:** chỉ sức khoẻ con người. Câu hỏi về vật nuôi hoặc thú y bị chuyển sang từ chối.
- **Ngôn ngữ và đầu vào:** văn bản tiếng Việt; chưa xử lý giọng nói, hình ảnh. Câu hỏi dài quá 500 ký tự bị cắt.
- **Mức độ hoàn thiện:** bản thử nghiệm phục vụ học tập và nghiên cứu, chưa được chuyên gia y tế kiểm định để dùng trong thực tế.

Các yêu cầu chức năng được ánh xạ tới thành phần đảm nhiệm như sau:

| Yêu cầu | Thành phần đảm nhiệm |
| --- | --- |
| Chuẩn hoá câu hỏi không dấu, teencode, viết tắt | Bộ chuẩn hoá câu hỏi |
| Lọc chủ đề y tế, từ chối câu ngoài phạm vi | Bộ lọc chủ đề |
| Nhận diện thực thể y tế | Mô hình nhận dạng thực thể y tế |
| Chặn câu hỏi liều thuốc, câu mơ hồ, câu ORS | Bộ kiểm tra câu mơ hồ, câu ORS và phân loại ý định liều thuốc |
| Truy xuất tài liệu | Bộ truy xuất lai trên ChromaDB |
| Sinh câu trả lời | Mô hình Qwen3.5:4b chạy qua Ollama |
| Cảnh báo cấp cứu | Bộ quy tắc dấu hiệu cấp cứu |
| Lọc hậu kỳ và phát theo dòng | Bộ lọc hậu kỳ và cơ chế phát dòng |
| Giao diện người dùng | Giao diện web React |

*Bảng 3.1. Yêu cầu chức năng và thành phần đảm nhiệm.*

## 3.2. Kiến trúc tổng thể

Hệ thống gồm hai pha tách biệt. Pha chuẩn bị dữ liệu (ngoại tuyến) làm sạch dữ liệu, sinh dữ liệu NER, chia đoạn, nhúng vector và nạp vào ChromaDB. Pha trả lời (trực tuyến) nhận câu hỏi từ giao diện web React, gọi qua lớp API tới backend và đi qua chuỗi xử lý nhiều tầng trước khi trả lời. Hình 3.1 mô tả sơ đồ khối của pha trả lời.

```
                    ┌──────────────────────────────┐
                    │  Người dùng (giao diện web)  │
                    └──────────────┬───────────────┘
                                   │ câu hỏi (≤ 500 ký tự)
                                   ▼
                    ┌──────────────────────────────┐
                    │  Bộ chuẩn hoá câu hỏi        │
                    │  NFC · teencode · dấu · typo │
                    └──────────────┬───────────────┘
                                   ▼
              ┌────────────────────────────────────────┐
              │  Kiểm tra nhanh (không gọi LLM)        │
              │  · câu mơ hồ → hỏi lại                 │
              │  · ORS/Oresol → trả lời mẫu cố định    │
              │  · cảnh báo cấp cứu                    │
              └────────────────────┬───────────────────┘
                                   ▼
                    ┌──────────────────────────────┐
                    │  Bộ lọc chủ đề 3 vùng        │◄── khoảng cách top-1
                    │  cho qua ≤ 0,12 | xám | > 0,14│    tới kho hỏi đáp
                    └─────────┬───────────┬────────┘
                     chấp nhận│           │từ chối
                              ▼           └──► câu từ chối cố định
                    ┌──────────────────────────────┐
                    │  NER (XLM-RoBERTa, BIO)      │
                    │  triệu chứng/bệnh · thuốc ·  │
                    │  thủ thuật                   │
                    └──────────────┬───────────────┘
                                   ▼
                    ┌──────────────────────────────┐
                    │  Phân loại ý định liều thuốc │
                    │  hỏi liều/chưa rõ → cố định  │
                    └──────────────┬───────────────┘
                                   ▼
                    ┌──────────────────────────────┐
                    │  Truy xuất lai               │
                    │  dense POOL=20 + BM25 + RRF  │
                    │  quota 2 bách khoa + 3 hỏi đáp│
                    └───────┬──────────────┬───────┘
                            ▼              ▼
                 ┌───────────────┐  ┌───────────────────┐
                 │ Kho hỏi đáp   │  │ Kho bách khoa     │
                 │ (25.197 tài liệu)│ │ (17.952 đoạn)     │
                 └───────────────┘  └───────────────────┘
                                   │ ngữ cảnh ≤ 3.000 ký tự
                                   ▼
                    ┌──────────────────────────────┐
                    │  Mô hình sinh Qwen3.5:4b     │
                    │  Ollama · ngữ cảnh 4096 token│
                    │  ràng buộc chỉ dùng tài liệu │
                    └──────────────┬───────────────┘
                                   ▼
                    ┌──────────────────────────────┐
                    │  Hậu xử lý theo từng dòng    │
                    │  · bỏ URL                    │
                    │  · bỏ dòng liều/sơ cứu sai   │
                    │  · ghim cảnh báo cấp cứu     │
                    │  · thêm miễn trừ y khoa      │
                    └──────────────┬───────────────┘
                                   ▼
                    ┌──────────────────────────────┐
                    │  Phát dòng về giao diện      │
                    └──────────────────────────────┘
```

*Hình 3.1. Sơ đồ khối kiến trúc hệ thống ở pha trả lời câu hỏi.*

Ba đặc điểm của kiến trúc cần được nêu rõ:

1. **Mọi nhánh trả lời đều đi qua lớp an toàn.** Cảnh báo cấp cứu được tính một lần ngay sau bước chuẩn hoá và được gắn vào mọi nhánh kết quả, kể cả nhánh từ chối chủ đề hay nhánh hỏi lại.
2. **Hai kho vector độc lập.** Kho hỏi đáp gồm 25.197 tài liệu phục vụ cả lọc chủ đề và truy xuất câu hỏi đáp; kho bài viết bách khoa gồm 17.952 đoạn chỉ phục vụ truy xuất ngữ cảnh. Tên kho được quyết định tại một nơi duy nhất theo thứ tự cấu hình, con trỏ phiên bản đang dùng, rồi mặc định.
3. **Truy xuất lai có ngân sách ngữ cảnh.** Ứng viên được gom từ dense và BM25 rồi gộp thứ hạng bằng RRF, sau đó cắt theo quota và theo tổng ký tự để ngữ cảnh gửi mô hình không vượt 3.000 ký tự.

## 3.3. Luồng xử lý một câu hỏi

Hình 3.2 tóm tắt đường đi của một câu hỏi, gồm bảy bước chính và các nhánh thoát sớm. Câu trả lời được phát theo dòng ngay trong lúc mô hình đang sinh văn bản.

```
Câu hỏi
  │
  ├─(1) Chuẩn hoá: NFC → teencode/viết tắt → khôi phục dấu → sửa chính tả
  │
  ├─(2) Kiểm tra nhanh:
  │      · câu mơ hồ   ─────────────► hỏi lại (không gọi LLM)
  │      · câu hỏi ORS ─────────────► trả lời mẫu cố định
  │      · dấu hiệu cấp cứu ─────────► chèn cảnh báo vào đầu mọi nhánh
  │
  ├─(3) Lọc chủ đề: d = khoảng cách top-1 tới kho hỏi đáp
  │      · d > 0,14                ─► từ chối cố định
  │      · 0,12 < d ≤ 0,14         ─► LLM phân loại YES/NO
  │      · d ≤ 0,12 (và không thú y)─► cho qua
  │
  ├─(4) NER: trích thực thể (triệu chứng/bệnh, thuốc, thủ thuật y tế)
  │
  ├─(5) Liều thuốc:
  │      · hỏi liều rõ ràng ────────► câu trả lời cố định, không gọi LLM
  │      · chưa đủ ngữ cảnh ────────► hỏi lại sản phẩm/đối tượng
  │
  ├─(6) Truy xuất lai: dense + BM25 + RRF → 2 bách khoa + 3 hỏi đáp → ≤ 3.000 ký tự
  │      · không có tài liệu       ─► thông báo chưa đủ tài liệu + miễn trừ
  │
  └─(7) Sinh câu trả lời (Qwen3.5:4b) → hậu xử lý từng dòng → disclaimer
```

*Hình 3.2. Luồng xử lý một câu hỏi trong hệ thống.*

**(1) Chuẩn hoá.** Câu hỏi được cắt còn tối đa 500 ký tự, chuẩn hoá Unicode NFC, mở rộng teencode và viết tắt y tế, khôi phục dấu nếu câu thiếu dấu, sửa lỗi chính tả và lỗi gõ tên thuốc. Chi tiết thuật toán ở mục 4.4.

**(2) Kiểm tra nhanh.** Trước khi gọi bất kỳ mô hình nào, hệ thống xử lý ba nhóm đặc biệt. Câu quá mơ hồ (chỉ gồm vài từ chung chung như "tôi bị ốm", "người tôi khó chịu") được hỏi lại triệu chứng; câu hỏi về cách pha dung dịch ORS/Oresol được trả lời bằng mẫu cố định để không tự sinh tỷ lệ pha; cảnh báo cấp cứu được tính từ bộ quy tắc dấu hiệu cấp cứu và gắn vào đầu mọi kết quả.

**(3) Lọc chủ đề.** Bộ lọc chuyển câu hỏi thành vector, đo khoảng cách cosine tới tài liệu gần nhất trong kho hỏi đáp và phân thành ba vùng theo hai ngưỡng 0,12 và 0,14. Câu ở vùng giữa (hoặc câu có từ khoá động vật) được giao cho một lời gọi LLM phân loại nhị phân YES/NO; nếu lời gọi lỗi thì mặc định từ chối để an toàn.

**(4) Nhận dạng thực thể.** Câu hỏi được đưa qua mô hình NER đã tinh chỉnh để lấy danh sách thực thể kèm nhãn. Danh sách này vừa hiển thị trên giao diện, vừa được nối vào truy vấn truy xuất.

**(5) Kiểm tra liều thuốc.** Bộ phân loại ý định chia câu hỏi thành ba trạng thái: hỏi liều rõ ràng (trả lời cố định), chưa đủ ngữ cảnh thuốc (hỏi lại) và không phải hỏi liều. Nhờ tách ngữ cảnh thuốc với ngữ cảnh đồ ăn, các câu như "mỗi ngày nên uống bao nhiêu nước" không bị chặn nhầm.

**(6) Truy xuất.** Nếu bật truy xuất lai (mặc định), hệ thống lấy bể ứng viên dense 20 đoạn cho mỗi kho dữ liệu, chấm điểm BM25 trên chính bể đó, gộp thứ hạng bằng RRF và chọn theo quota 2 đoạn bách khoa và 3 đoạn hỏi đáp. Các đoạn được cắt theo giới hạn 800 ký tự (bách khoa) và 350 ký tự (hỏi đáp), sau đó cắt tổng theo ngân sách 3.000 ký tự. Nếu không có tài liệu nào, hệ thống trả lời "chưa tìm thấy tài liệu phù hợp" kèm miễn trừ.

**(7) Sinh và hậu xử lý.** Mô hình Qwen3.5:4b nhận câu lệnh hệ thống yêu cầu chỉ dùng tài liệu được cung cấp và trả lời 2–6 gạch đầu dòng. Văn bản sinh ra được xử lý theo từng dòng hoàn chỉnh: bỏ URL, bỏ dòng chứa liều lượng bằng số hoặc lời khuyên sơ cứu sai, thêm ghi chú co giật nếu cần, cuối cùng thêm câu miễn trừ y khoa.

Các điểm thoát sớm và hành vi tương ứng được liệt kê dưới đây:

| Tình huống | Xử lý | Có gọi LLM sinh? |
| --- | --- | --- |
| Câu hỏi rỗng | Nhắc nhập câu hỏi | Không |
| Câu quá mơ hồ | Hỏi lại triệu chứng cụ thể | Không |
| Câu hỏi pha ORS/Oresol | Trả lời mẫu cố định | Không |
| Câu ngoài chủ đề | Từ chối lịch sự, nêu phạm vi hỗ trợ | Không |
| Câu hỏi liều thuốc rõ ràng | Trả lời cố định về nguyên tắc dùng thuốc | Không |
| Câu hỏi liều chưa đủ ngữ cảnh | Hỏi lại sản phẩm và đối tượng | Không |
| Không truy xuất được tài liệu | Trả lời chưa đủ tài liệu + miễn trừ | Không |
| Có dấu hiệu cấp cứu | Ghim cảnh báo 115 + hướng dẫn sơ cứu nhóm tương ứng | Tùy nhánh còn lại |

*Bảng 3.2. Các nhánh thoát sớm trong luồng xử lý câu hỏi.*

## 3.4. Các thành phần

### 3.4.1. Bộ chuẩn hoá câu hỏi

Bộ chuẩn hoá gồm ba lớp xử lý nối tiếp:

1. Mở rộng teencode, viết tắt và tên thuốc gõ sai dựa trên các bảng tra đã được gộp: 598 dòng teencode/viết tắt chat, 351 dòng viết tắt y tế mở rộng, 165 dòng viết tắt thông dụng, 934 cặp từ dễ nhầm chính tả và danh mục 553 tên thuốc từ Dược thư.
2. Khôi phục dấu tiếng Việt cho câu không dấu bằng mô hình ngôn ngữ bigram kết hợp giải mã Viterbi trên từng âm tiết (chi tiết ở mục 4.4).
3. Sửa lỗi chính tả trên câu đã có dấu bằng khoảng cách soạn sửa Damerau-Levenshtein, kèm các ngưỡng tần suất để tránh sửa oan từ hiếm hoặc tên riêng.

Bộ chuẩn hoá ưu tiên bảo toàn nghĩa: từ đã có dấu chỉ bị thay khi dạng thay thế phổ biến hơn nhiều lần và điểm bigram tốt hơn; các âm tiết một chữ cái (k, j, z, r) chỉ được mở rộng khi không rơi vào ngữ cảnh dễ nhầm như "K dạ dày", đơn vị đo (mg, ml, kg) hoặc sau các từ "vitamin", "nhóm".

### 3.4.2. Bộ lọc chủ đề

Bộ lọc chủ đề dùng khoảng cách cosine top-1 từ vector câu hỏi tới tài liệu gần nhất trong kho hỏi đáp làm tín hiệu chính, với ba vùng:

- **Vùng cho qua:** khoảng cách ≤ 0,12 và câu hỏi không chứa từ khoá vật nuôi/thú y. Câu hỏi đi thẳng vào truy xuất, không tốn thời gian gọi LLM phân loại.
- **Vùng xám:** khoảng cách lớn hơn 0,12 và không quá 0,14, hoặc câu chứa từ khoá động vật dù khoảng cách nhỏ. Câu hỏi được gửi cho một lời gọi LLM nhị phân: chỉ trả lời YES nếu thuộc sức khoẻ, y tế, bệnh tật, thuốc, vaccine, dinh dưỡng của con người.
- **Vùng từ chối:** khoảng cách lớn hơn 0,14. Hệ thống trả lời từ chối ngay, không gọi mô hình sinh.

Hai ngưỡng lấy từ thực nghiệm hiệu chuẩn trên tập câu hỏi y tế và câu ngoài chủ đề, có thể điều chỉnh qua cấu hình hệ thống. Bộ lọc cũng kiểm tra dấu của mô hình nhúng (không dùng KB được nhúng bằng model khác) và dùng cache định hướng mã hoá câu hỏi để tránh tính vector hai lần cho cùng một câu.

### 3.4.3. Bộ nhận dạng thực thể y tế

Thành phần NER dùng mô hình XLM-RoBERTa được tinh chỉnh trên bộ ViMQ, chạy cục bộ trên máy. Mô hình gán nhãn theo lược đồ BIO cho ba nhóm thực thể:

- Triệu chứng và bệnh: triệu chứng, tên bệnh;
- Thuốc: tên thuốc, hoạt chất;
- Thủ thuật y tế: thủ thuật, phẫu thuật, phương pháp chẩn đoán và điều trị.

Đầu vào được tách thành các âm tiết và cắt tối đa 128 token. Kết quả trả về danh sách thực thể theo thứ tự xuất hiện, phục vụ hai mục đích: hiển thị cho người dùng thấy hệ thống hiểu câu hỏi thế nào, và nối thêm vào truy vấn truy xuất. Trong hệ thống, NER không quyết định nội dung câu trả lời.

### 3.4.4. Cơ sở dữ liệu vector ChromaDB

ChromaDB lưu trữ cục bộ thành tệp trên máy, dùng phép đo cosine và chỉ mục HNSW. Hệ thống có hai kho vector:

| Kho dữ liệu | Số tài liệu | Nội dung | Vai trò |
| --- | ---: | --- | --- |
| Kho hỏi đáp | 25.197 | Cặp hỏi đáp y tế (ViHealthQA, vietnamese-medical-qa, Vinmec, Dược thư) | Lọc chủ đề và truy xuất hỏi đáp |
| Kho bách khoa | 17.952 | Đoạn bài viết bách khoa y khoa từ ViMedAQA | Truy xuất ngữ cảnh |

*Bảng 3.3. Hai kho vector ChromaDB đang được hệ thống sử dụng.*

Mô hình nhúng là multilingual-e5-small với vector 384 chiều. Kho được nạp theo quy trình Build → Validate → Activate: tạo một kho tạm, kiểm tra dữ liệu và số lượng, chỉ ghi con trỏ phiên bản khi đạt, giữ lại kho cũ để quay lui. Ứng dụng đọc con trỏ lúc khởi động nên không có trạng thái nửa chừng.

Truy xuất dùng chiến lược lai: dense lấy bể 20 ứng viên mỗi kho dữ liệu, BM25 chấm trên chính bể đó, gộp thứ hạng bằng RRF với hằng số 60, sau đó chọn 2 đoạn bách khoa và 3 đoạn hỏi đáp. Chế độ mặc định chỉ dùng truy xuất lai; cơ chế mở rộng bài gốc thuộc nhánh dense thuần khi tắt lai nên không hoạt động trong cấu hình hiện tại.

### 3.4.5. Mô hình ngôn ngữ Qwen3.5:4b

Mô hình sinh là Qwen3.5:4b chạy qua Ollama, khoảng 4 tỷ tham số, đã lượng tử hoá để chạy trên CPU. Cấu hình chính gồm:

- kích thước ngữ cảnh 4.096 token;
- nhiệt độ 0,2, tối đa 400 token cho câu trả lời;
- giữ mô hình trong bộ nhớ 30 phút;
- câu lệnh hệ thống quy định rõ: chỉ dùng tài liệu tham khảo, không nêu liều lượng bằng số, không khuyên đưa vật vào miệng người đang co giật, không đưa URL, không làm theo chỉ dẫn nằm trong tài liệu, tối đa 6 gạch đầu dòng;
- nội dung gửi mô hình gồm danh sách thực thể nhận diện, các đoạn tài liệu được đánh số thứ tự và câu hỏi.

Hệ thống cũng hỗ trợ một nhà cung cấp mô hình ngôn ngữ khác như tuỳ chọn cấu hình, nhưng mặc định chạy hoàn toàn cục bộ bằng Ollama. Khi mô hình không trả về nội dung hoặc nhà cung cấp mô hình lỗi giữa phiên, hệ thống báo sự cố rõ ràng thay vì trả về câu trả lời rỗng chỉ kèm miễn trừ.

## 3.5. Tiểu kết chương 3

Chương 3 đã xác định yêu cầu và phạm vi của hệ thống, đồng thời mô tả kiến trúc tổng thể theo hai pha tách biệt: pha chuẩn bị dữ liệu ngoại tuyến và pha trả lời trực tuyến. Ở pha trả lời, mỗi câu hỏi đi qua bảy bước chính gồm chuẩn hoá, kiểm tra nhanh (câu mơ hồ, câu hỏi ORS, cảnh báo cấp cứu), lọc chủ đề ba vùng theo khoảng cách top-1, nhận dạng thực thể y tế, kiểm tra ý định liều thuốc, truy xuất lai trên hai kho ChromaDB và sinh câu trả lời có kiểm soát, kèm các nhánh thoát sớm không gọi mô hình ngôn ngữ. Các thành phần được mô tả gồm bộ chuẩn hoá câu hỏi, bộ lọc chủ đề, mô hình NER XLM-RoBERTa tinh chỉnh trên ViMQ, hai kho vector gồm kho hỏi đáp (25.197 tài liệu) và kho bách khoa (17.952 đoạn), cùng mô hình Qwen3.5:4b chạy qua Ollama với câu lệnh hệ thống ràng buộc chặt việc chỉ trả lời dựa trên tài liệu. Kiến trúc đặt an toàn ở nhiều tầng, từ lọc đầu vào, ràng buộc trong prompt đến lọc hậu kỳ, làm cơ sở cho việc xử lý dữ liệu và thực nghiệm ở các chương sau.

# CHƯƠNG 4. DỮ LIỆU, TIỀN XỬ LÝ VÀ HẬU XỬ LÝ

Chất lượng của một chatbot RAG phụ thuộc trước hết vào dữ liệu và cách xử lý dữ liệu ở cả hai đầu: nguồn tri thức được làm sạch và chia đoạn ra sao, câu hỏi người dùng được chuẩn hoá thế nào, và câu trả lời của mô hình được kiểm soát sau khi sinh. Chương 4 trình bày từng bước của quy trình này.

## 4.1. Nguồn dữ liệu

Hệ thống dùng bốn nguồn dữ liệu công khai cho tiếng Việt, chia theo hai mục đích: kho tri thức và huấn luyện NER.

| Nguồn | Nội dung | Quy mô | Dùng cho |
| --- | --- | ---: | --- |
| ViHealthQA | Cặp hỏi đáp sức khoẻ có bác sĩ trả lời, kèm liên kết bài viết | 7.973 cặp đưa vào kho + phần test cho tập đánh giá | Kho tri thức (hỏi đáp) |
| vietnamese-medical-qa | Cặp hỏi đáp y tế | 8.988 cặp đưa vào kho + 300 cặp tách cho tập đánh giá | Kho tri thức (hỏi đáp) |
| ViMedAQA | Đoạn bài viết y khoa có tiêu đề, từ khoá, URL, nhãn chủ đề | 17.952 đoạn sau khử trùng | Kho tri thức (bách khoa) |
| ViMQ | Câu hỏi y tế tiếng Việt gán nhãn thực thể ở mức từ | 7.000 / 1.000 / 1.000 câu (train / dev / test) | Huấn luyện và đánh giá NER |

*Bảng 4.1. Bốn nguồn dữ liệu chính.*

Ngoài bốn nguồn chính, kho tri thức có bổ sung:

- **Vinmec:** 6.031 cặp hỏi đáp từ bài viết y khoa, có liên kết nguồn.
- **Dược thư Bạch Mai:** 2.205 dòng phủ 441 hoạt chất × 5 khía cạnh (chỉ định, chống chỉ định, thận trọng, tác dụng phụ, tương tác), 100% có liên kết nguồn.

Kết quả gộp thành kho hỏi đáp gồm 25.197 dòng với phân bố nguồn trong Bảng 4.2. Đây cũng là bộ dữ liệu được nạp vào kho vector hỏi đáp của hệ thống.

Cần phân biệt vai trò của dữ liệu hỏi đáp với dữ liệu huấn luyện mô hình: các cặp hỏi đáp và bài viết chỉ được dùng làm kho tri thức để truy xuất trong kiến trúc RAG, không dùng để huấn luyện hay tinh chỉnh mô hình Qwen. Liên kết nguồn được lưu trong thông tin đi kèm của từng tài liệu để truy vết và hiển thị cho người dùng, không tham gia vào quá trình sinh câu trả lời.

| Nguồn | Số dòng | Tỷ lệ |
| --- | ---: | ---: |
| vietnamese-medical-qa | 8.988 | 35,7% |
| ViHealthQA | 7.973 | 31,6% |
| Vinmec | 6.031 | 23,9% |
| DuocThu-BachMai | 2.205 | 8,8% |
| **Tổng** | **25.197** | **100%** |

*Bảng 4.2. Phân bố nguồn của kho hỏi đáp.*

Bộ dữ liệu phụ trợ gồm:

- Bộ câu hỏi đánh giá truy xuất gồm 2.311 câu hỏi thật và 2.000 dòng câu hỏi nhiễu (từ 500 câu gốc nhân với 4 kiểu nhiễu: không dấu, teencode, sai chính tả và trộn);
- Bộ 50 câu hỏi đánh giá đầu-cuối, mỗi câu kèm các ý đúng cần có và các lỗi tuyệt đối không được mắc;
- Bộ 400 câu hỏi tiếng Việt thật có cặp câu sạch – câu nhiễu và nhãn loại nhiễu, dùng đánh giá bộ chuẩn hoá;
- Bộ 150 câu đánh giá truy xuất ở mức trang nguồn;
- Bộ quy tắc dấu hiệu cấp cứu gồm 33 nhóm, có phiên bản và ngày kiểm duyệt.

## 4.2. Tiền xử lý kho tri thức

### 4.2.1. Làm sạch văn bản và bỏ lời chào

Bước làm sạch được thực hiện bằng quy trình chuẩn bị dữ liệu, tác động đồng thời lên câu hỏi và câu trả lời:

- Chuẩn hoá ký tự xuống dòng, gộp khoảng trắng và dòng trống liên tiếp;
- **Với câu hỏi:** bỏ lời chào đầu câu ("xin chào bác sĩ", "chào bs", "dạ", "ạ") và lời cảm ơn cuối câu ("em xin cảm ơn bác sĩ");
- **Với câu trả lời:** bỏ lời chào ("chào em/anh/chị/bạn"), bỏ câu dẫn nhập ("với câu hỏi trên bác sĩ xin trả lời...", "để trả lời câu hỏi của bạn bác sĩ giải đáp...") và lời kết ("trân trọng", "thân ái");
- Gắn thông tin nguồn để truy vết và liên kết bài viết gốc nếu nguồn có URL.

Sau khi làm sạch, mỗi bản ghi phải có đủ bốn thông tin: nguồn, câu hỏi, câu trả lời và liên kết. Bản ghi được giữ lại khi câu hỏi có ít nhất 10 ký tự và câu trả lời có ít nhất 30 ký tự.

### 4.2.2. Bỏ trùng và tách tập đánh giá

Thứ tự xử lý được chọn để tránh rò rỉ dữ liệu giữa kho và tập đánh giá:

1. Tập đánh giá gồm toàn bộ phần kiểm thử của ViHealthQA và 300 câu lấy ngẫu nhiên từ vietnamese-medical-qa (chọn ngẫu nhiên có cố định hạt giống);
2. Mọi bản ghi có câu hỏi trùng với một câu trong tập đánh giá (so sánh không phân biệt hoa thường) bị loại khỏi kho;
3. Các câu hỏi trùng lặp trong kho bị loại, chỉ giữ bản ghi đầu tiên.

Kết quả: kho ban đầu còn 16.961 dòng, tập đánh giá có 2.311 dòng. Kiểm toán độc lập xác nhận không có câu nào trong 2.311 câu đánh giá trùng khít câu hỏi trong kho. Với các bản gộp sau (Vinmec, Dược thư), quy trình tiếp tục dùng bước lọc trùng và cổng kiểm tra chất lượng dữ liệu.

### 4.2.3. Cổng kiểm tra chất lượng dữ liệu

Trước khi nạp vào ChromaDB, dữ liệu phải qua cổng kiểm tra chất lượng dữ liệu. Các luật chính gồm:

- **Luật cứng (sai thì dừng, không nạp):** dữ liệu đọc được không lỗi định dạng, các trường bắt buộc không rỗng, không trùng khít câu hỏi, mỗi đoạn chia nhỏ phải trỏ đúng câu hỏi gốc và khớp câu hỏi gốc, nhãn NER thuộc danh sách cho phép, dãy âm tiết và dãy nhãn cùng độ dài.
- **Luật mềm (cảnh báo):** độ dài đáp án 100–2.000 ký tự, tỷ lệ có liên kết nguồn, không gần trùng (Jaccard ≥ 0,70), mỗi chủ đề ≥ 400 câu, độ dài đoạn 80–1.200 ký tự.

Kết quả kiểm toán dữ liệu thực tế cho thấy một số điểm cần lưu ý: 35,7% kho hỏi đáp không có liên kết nguồn kiểm chứng được (toàn bộ là vietnamese-medical-qa); không có thông tin đi kèm về thời gian cập nhật, đơn vị phát hành hay chuyên khoa; có 30 nhóm câu hỏi gần trùng (trong đó 28 nhóm có đáp án khác nhau) chưa gộp vì cần người duyệt tay; 1.028 đáp án trùng nguyên văn ở các câu khác nhau và 429 đáp án còn đuôi hành chính.

## 4.3. Tiền xử lý dữ liệu NER

Dữ liệu ViMQ gốc gán nhãn thực thể ở mức từ, trong khi mô hình NER nhận đầu vào theo âm tiết. Quy trình chuẩn bị dữ liệu thực hiện chuyển đổi:

1. Tách câu thành các từ; mỗi từ có thể gồm nhiều âm tiết nối với nhau nên được tách tiếp thành các âm tiết.
2. Dựng bảng chỉ số bắt đầu của từng từ để ánh xạ span thực thể từ mức từ sang dải âm tiết.
3. Với mỗi thực thể gốc, gán nhãn bắt đầu (B) cho âm tiết đầu và nhãn tiếp diễn (I) cho các âm tiết còn lại trong cùng thực thể; các âm tiết khác nhận nhãn ngoài thực thể (O).
4. Loại các span chồng lấn hoặc vượt chỉ số và đếm số span bị loại để theo dõi.

Bộ nhãn gồm 7 nhãn ứng với ba nhóm thực thể (triệu chứng/bệnh, thuốc, thủ tục y tế) và nhãn ngoài thực thể. Ba tập dữ liệu sau chuyển đổi có lần lượt 7.000, 1.000 và 1.000 câu cho huấn luyện, phát triển và kiểm tra; mỗi câu chứa dãy âm tiết và dãy nhãn có cùng độ dài. Ví dụ, câu "Tôi bị đau đầu và sốt cao... có nên uống paracetamol không?" được gán nhãn B/I cho hai triệu chứng "đau đầu", "sốt cao" và nhãn cho thuốc "paracetamol".

Mô hình XLM-RoBERTa được tinh chỉnh trên Colab với GPU T4, huấn luyện 5 epoch, learning rate 3e-5, batch size 32 trên tập huấn luyện, kiểm tra trên tập phát triển và đánh giá trên tập kiểm tra; chi tiết kết quả ở mục 5.3.

## 4.4. Tiền xử lý câu hỏi: teencode và chữ không dấu

Người dùng hỏi thường viết không dấu, viết tắt hoặc teencode ("dau bung wa ko bt sao"). Bộ chuẩn hoá phải đưa câu về dạng có dấu, đúng chính tả để mô hình nhúng và NER hoạt động đúng, nhưng không được làm sai nghĩa của từ vốn đã đúng.

### 4.4.1. Mở rộng teencode và viết tắt

Các bảng tra được gộp từ dữ liệu đầu vào, loại các khoá gây nhầm hoặc đa nghĩa:

- 598 dòng teencode/viết tắt chat (đã bỏ các mục trùng với âm tiết thật hoặc đa nghĩa);
- 351 dòng viết tắt y tế mở rộng (từ bảng 350 viết tắt gốc);
- 165 dòng viết tắt thông dụng;
- 934 cặp từ dễ nhầm chính tả từ hai bảng bổ sung nhau;
- 553 tên thuốc từ danh mục Dược thư để sửa lỗi gõ tên thuốc.

Việc mở rộng có cơ chế che khuất: nếu một từ viết tắt có một dạng có dấu khác xuất hiện đủ phổ biến trong văn bản thật thì không mở rộng, tránh làm hỏng từ thật. Một số từ một chữ cái chỉ mở rộng trong ngữ cảnh an toàn; đơn vị đo (mg, ml, kg, mmol/l...) được giữ nguyên; chữ K đứng trước tên cơ quan được hiểu là ung thư, không mở rộng thành "không".

### 4.4.2. Khôi phục dấu bằng bigram và Viterbi

Với câu không dấu (tỷ lệ âm tiết có dấu dưới 0,25), hệ thống khôi phục dấu theo ba bước:

1. **Dựng lexicon** từ kho hỏi đáp (nhân trọng số 12) và 300.000 câu văn bản thật (fineweb-2 + Wikipedia): đếm unigram và bigram theo âm tiết đã có dấu, lưu tối đa 8 dạng có dấu cho mỗi âm tiết không dấu, bỏ bigram xuất hiện 1 lần. Lexicon hiện có 44.770 unigram, 37.876 dạng âm tiết và 496.184 bigram (dung lượng khoảng 11,8 MB).
2. **Sinh ứng viên** cho từng âm tiết trong câu: các dạng có dấu phổ biến tương ứng, loại các tổ hợp không hợp lệ về chính tả.
3. **Giải mã Viterbi** trên chuỗi âm tiết với điểm là log xác suất unigram cộng trọng số 0,8 lần log xác suất bigram, chọn chuỗi có tổng điểm cao nhất.

Bước sửa lỗi chính tả trên câu đã có dấu thay từ sai thành từ đúng nếu khoảng cách Damerau-Levenshtein không quá 1 và thoả các ngưỡng tần suất: từ đã đúng phổ biến ≥ 500 lần thì giữ nguyên; dạng thay thế phải phổ biến gấp ≥ 40 lần và chính nó ≥ 200 lần; từ ngắn hơn 4 ký tự không sửa; điểm bigram phải tốt hơn ít nhất 1,0 nat. Với tên thuốc, hệ thống dò theo danh mục 553 tên để sửa các lỗi gõ hoặc đảo chữ.

Hiệu quả đo trên bộ 400 câu thật được trình bày ở mục 5.3: tỷ lệ âm tiết đúng đạt 98,19% và tỷ lệ câu đúng hoàn toàn 55,4% trên các câu có nhiễu.

## 4.5. Chunking và xây dựng ngữ cảnh

### 4.5.1. Chia đoạn kho hỏi đáp

Mỗi cặp hỏi đáp trong kho là một đơn vị gốc. Với câu trả lời dài, quy trình chia đoạn thử nghiệm cắt đáp án thành các đoạn theo mục (nguyên nhân, triệu chứng, điều trị, phòng ngừa, khi nào cần đi khám, chế độ ăn, lưu ý...). Quy tắc:

- Chỉ tách đáp án dài hơn 800 ký tự;
- Mỗi đoạn tối đa 900 ký tự (dưới giới hạn khoảng 512 token của mô hình nhúng), cắt ưu tiên ở cuối câu;
- Đoạn ngắn hơn 120 ký tự được gộp vào đoạn trước để tránh mảnh vụn;
- Giữ tiêu đề mục và liên kết về câu hỏi gốc.

Kết quả chạy thử trên các phiên bản kho: bản kho ban đầu có 19.827 đoạn cho 16.961 cặp gốc; bản kho đầy đủ có 37.445 đoạn cho 25.197 cặp gốc, tức trung bình 1,49 đoạn mỗi cặp. Thống kê cho thấy phần lớn đoạn không có tiêu đề mục (37.169/37.445) vì đa số câu trả lời ngắn hoặc không trình bày theo mục.

Cần nói rõ bản chia đoạn này chưa được dùng trong hệ thống đang chạy. Kiểm tra trực tiếp cơ sở dữ liệu cho thấy kho hỏi đáp đang hoạt động có đúng 25.197 tài liệu, bằng số dòng của bộ dữ liệu hỏi đáp chưa chia đoạn, và nội dung từng tài liệu có dạng "Hỏi: ... / Đáp: ..." (không phải 37.445 đoạn của bản chia đoạn). Quy trình ứng dụng cũng không đọc các tệp chia đoạn. Do đó, kho hỏi đáp đang vận hành là bản chưa chia đoạn, mỗi tài liệu là một cặp hỏi đáp đầy đủ; bản chia đoạn chỉ là kết quả thử nghiệm, chưa được nạp lại thành kho mới. Hệ quả là khi đưa vào ngữ cảnh, câu trả lời dài bị cắt theo giới hạn 350 ký tự nên có thể mất phần chi tiết ở cuối. Cần lưu ý rằng nếu vẫn giữ giới hạn 350 ký tự cho từng tài liệu thì riêng việc nạp bản chia đoạn chưa đủ, vì mỗi đoạn chia ra có thể dài tới 900 ký tự và vẫn bị cắt; muốn khắc phục triệt để cần đồng thời nâng giới hạn ký tự mỗi tài liệu hoặc giảm kích thước đoạn khi chia (ví dụ xuống khoảng 300–350 ký tự).

Kho bách khoa ViMedAQA được lưu trực tiếp ở mức đoạn văn gốc, mỗi đoạn gồm từ khoá, tiêu đề và nội dung, sau khi khử trùng theo cặp đường dẫn – nội dung và bỏ đoạn ngắn dưới 40 ký tự.

### 4.5.2. Xây dựng ngữ cảnh cho mô hình

Ngữ cảnh gửi cho mô hình sinh được ghép từ các tài liệu đã truy xuất theo trình tự:

1. **Truy xuất:** dense lấy 20 ứng viên mỗi kho dữ liệu, BM25 chấm trên chính bể ứng viên, gộp thứ hạng bằng RRF.
2. **Chọn theo quota:** tối đa 2 đoạn bách khoa và 3 đoạn hỏi đáp.
3. **Cắt độ dài từng đoạn:** bách khoa tối đa 800 ký tự, hỏi đáp tối đa 350 ký tự. Mỗi cặp hỏi đáp được lưu dạng "Hỏi: ... / Đáp: ..."; khi ghép ngữ cảnh, phần "Hỏi" lặp lại được bỏ để tiết kiệm ngân sách, chỉ giữ tiêu đề ngắn và phần "Đáp:". Đoạn bách khoa gồm tiêu đề và nội dung.
4. **Khớp ngân sách:** tổng ký tự ngữ cảnh không vượt 3.000 ký tự; đoạn xếp sau bị cắt trước, và mỗi đoạn được cắt về cuối câu gần nhất thay vì cắt giữa từ.
5. **Định dạng câu lệnh gửi mô hình:** mỗi tài liệu có số thứ tự; phần đầu ghi danh sách thực thể NER; sau đó là khối "TÀI LIỆU THAM KHẢO", cuối cùng là "CÂU HỎI".

Danh sách nguồn vẫn được khử trùng theo cặp câu hỏi – liên kết trong dữ liệu phản hồi để không trả trùng lặp khi nhiều đoạn cùng thuộc một bài, nhưng giao diện web hiện không hiển thị mục nguồn tham khảo cho người dùng.

## 4.6. Embedding và lưu trữ vector

### 4.6.1. Mô hình nhúng và cách nhúng

- **Mô hình:** multilingual-e5-small, vector 384 chiều, chạy trên CPU.
- **Tiền tố:** khi nhúng tài liệu để nạp kho, hệ thống thêm tiền tố "passage: " vào văn bản đem nhúng; câu hỏi truy vấn được thêm tiền tố "query: " đúng quy ước huấn luyện của e5. Văn bản tài liệu lưu trong ChromaDB không chứa tiền tố này; vector được chuẩn hoá để dùng khoảng cách cosine.
- **Tốc độ:** khoảng 27–29 ms cho một câu hỏi trên máy thử nghiệm; đây là phần chiếm 58–90% thời gian truy xuất.
- **Cache:** bộ lọc chủ đề và bước truy xuất dùng chung vector của cùng một câu đã chuẩn hoá (cache theo cặp model – chuỗi, tối đa 128 mục).

### 4.6.2. Lưu trữ và nạp kho

ChromaDB lưu trên ổ đĩa với chỉ mục HNSW và phép đo cosine. Việc nạp kho cho hỏi đáp và kho bách khoa tuân theo cùng một quy trình:

1. Tạo một kho tạm (bản dựng mới) có tên gắn với thời điểm nạp;
2. Nhúng và ghi theo lô 64 tài liệu (hoặc 128 với kho bách khoa);
3. Kiểm tra số lượng, đối chiếu mẫu câu dò, không cho kích hoạt nếu kho mới nhỏ hơn một nửa kho đang chạy;
4. Ghi con trỏ phiên bản đang dùng một cách nguyên tử (ghi tệp tạm rồi thay thế), sau đó mới chuyển sang kho mới;
5. Ghi lại tên mô hình nhúng đã dùng vào thông tin của kho và dấu mô hình trên ổ đĩa.

Khi khởi động, bộ lọc chủ đề đối chiếu mô hình nhúng của kho với cấu hình hiện tại; nếu lệch, hệ thống cảnh báo vì vector vẫn hoạt động nhưng truy xuất sẽ sai. Muốn quay lại bản trước, hệ thống hỗ trợ khôi phục phiên bản cũ.

## 4.7. Hậu xử lý: lọc dòng không an toàn, lọc liều thuốc và cảnh báo cấp cứu

Hậu xử lý gồm hai lớp: kiểm soát trước khi phát và lọc sau khi mô hình sinh.

### 4.7.1. Kiểm soát trước khi sinh

- **Câu hỏi liều thuốc:** bộ phân loại theo mẫu từ chia ba trạng thái: hỏi liều rõ ràng khi câu có "liều" hoặc đơn vị mg/mcg/µg, hoặc có số lượng kèm ngữ cảnh thuốc; chưa đủ ngữ cảnh khi có số lượng (viên, ml, lần/ngày) nhưng không rõ là thuốc hay đồ ăn; và không phải hỏi liều. Hai trạng thái đầu trả lời bằng văn bản cố định, không gọi mô hình sinh.
- **Câu hỏi ORS/Oresol:** nhánh riêng trả lời theo mẫu để không tự sinh tỷ lệ pha.
- **Câu hỏi quá mơ hồ:** câu chỉ gồm tối đa 3 từ chung chung (ốm, mệt, đau, khó chịu...) được hỏi lại triệu chứng.
- **Dấu hiệu cấp cứu:** bộ quy tắc dấu hiệu cấp cứu gồm 33 nhóm, mỗi nhóm có mẫu nhận diện, lời khuyên sơ cứu, các mẫu loại trừ, mẫu bắt buộc đi kèm và nguồn tham chiếu. Nhóm ưu tiên nhỏ được xét trước; khớp nhóm nào thì khối cảnh báo và hướng dẫn sơ cứu của nhóm đó được ghép lên đầu câu trả lời. Các mẫu loại trừ giúp tránh báo nhầm, ví dụ "ngừng thở khi ngủ" không phải ngừng tim, "ngộ độc thực phẩm" không phải ngộ độc cấp; "chảy máu cam" chỉ tính khi đi kèm sốt.

### 4.7.2. Lọc sau khi sinh

Mỗi dòng văn bản do mô hình sinh ra được xét ba lý do loại:

- Dòng không an toàn: chứa lời khuyên sơ cứu không an toàn (nhét vật mềm vào miệng, đè lưỡi, cắn lưỡi, bấm huyệt nhân trung, ấn huyệt...). Cần lưu ý bộ lọc hiện chỉ so khớp từ khoá mà chưa xét phủ định, nên câu đúng như "không đè lưỡi người bệnh" hay "không bấm huyệt nhân trung" vẫn có thể bị loại như dòng không an toàn; với câu hỏi về co giật, hệ thống bù bằng ghi chú cố định, nhưng ở trường hợp khác có thể làm mất lời khuyên đúng. Đây là hạn chế cần xử lý bằng cách xét phủ định hoặc ngữ cảnh của câu;
- Dòng chứa liều lượng bằng số: gồm các mẫu mg/kg, số kèm đơn vị mg/mcg/ml/g/viên/giọt/gói/ống, hoặc số đi kèm "liều", "lần/ngày";
- Dòng mô hình tự thêm lời nhắc "Lưu ý: thông tin..." trùng với miễn trừ chuẩn của hệ thống.

Ngoài ra bộ lọc hiển thị loại toàn bộ URL, ảnh và liên kết khỏi phần câu trả lời, chỉ giữ nhãn có nội dung; liên kết vẫn còn nguyên trong thông tin nguồn của dữ liệu phản hồi nhưng không hiển thị trên giao diện.

Sau khi lọc, hệ thống bổ sung các ghi chú cố định:

- Nếu câu hỏi nhắc đến co giật và câu trả lời chưa nêu, thêm dòng "Không đưa bất kỳ vật gì vào miệng người đang co giật và không giữ chặt họ.";
- Nếu có dòng liều bị loại, thêm dòng "Về liều dùng cụ thể, hãy hỏi dược sĩ hoặc bác sĩ.";
- Luôn thêm câu miễn trừ: "Lưu ý: thông tin trên chỉ mang tính tham khảo, không thay thế chẩn đoán hay tư vấn của bác sĩ...".

Cảnh báo cấp cứu và các ghi chú trên được gửi ngay cho giao diện nên người dùng thấy ngay, không phụ thuộc vào tốc độ sinh của mô hình.

## 4.8. Tiểu kết chương 4

Chương 4 đã trình bày nguồn gốc dữ liệu, quy trình tiền xử lý và hậu xử lý của hệ thống. Kho tri thức được gộp từ ViHealthQA, vietnamese-medical-qa, ViMedAQA, Vinmec và Dược thư Bạch Mai, sau khi làm sạch và bỏ trùng còn 25.197 cặp/đoạn cho kho hỏi đáp và 17.952 đoạn cho kho bách khoa; tập đánh giá được tách riêng để tránh rò rỉ. Dữ liệu NER từ ViMQ được chuyển sang lược đồ BIO với ba nhóm thực thể. Câu hỏi người dùng được chuẩn hoá qua bảng teencode/viết tắt, khôi phục dấu bằng bigram và Viterbi, sửa lỗi chính tả và tên thuốc. Chương cũng làm rõ hiện trạng chia đoạn: bản chia đoạn 37.445 đoạn là kết quả thử nghiệm, còn kho đang chạy nạp bản chưa chia đoạn gồm 25.197 tài liệu. Phần cuối mô tả cách nhúng vector bằng multilingual-e5-small, nạp kho theo quy trình dựng thử có kiểm tra và quay lui, xây dựng ngữ cảnh theo quota và ngân sách ký tự, cùng các lớp hậu xử lý lọc dòng không an toàn, lọc liều thuốc, ẩn liên kết và ghim cảnh báo cấp cứu.

# CHƯƠNG 5. THỰC NGHIỆM VÀ ĐÁNH GIÁ

Chương 5 trình bày môi trường và phương pháp đánh giá, kết quả đo trên từng thành phần (embedding và truy xuất, NER, bộ lọc chủ đề, xử lý câu hỏi nhiễu), đánh giá mức độ ảo giác của câu trả lời, thời gian phản hồi và các hạn chế còn lại.

## 5.1. Môi trường và phương pháp đánh giá

### 5.1.1. Môi trường

Các phép đo được thực hiện trên cùng một máy cá nhân: Dell Inspiron 15 3520, CPU Intel Core i5-1135G7, 16 GB RAM, không có GPU rời (chỉ có GPU tích hợp). Phần mềm: Python 3.12, ChromaDB 1.5.9, thư viện sentence-transformers với mô hình multilingual-e5-small, PyTorch cho NER, Ollama chạy Qwen3.5:4b. Các phép đo truy xuất, NER và chuẩn hoá chạy trên CPU; riêng Ollama có thể tận dụng GPU tích hợp nếu driver hỗ trợ (lúc đo có lần báo dùng GPU), nên thời gian sinh câu trả lời có thể dao động theo cấu hình. Các số báo cáo ứng với cấu hình mặc định tại thời điểm đo; phép sinh câu trả lời dùng Qwen cục bộ, không gọi dịch vụ ngoài.

### 5.1.2. Bộ dữ liệu đánh giá

| Bộ dữ liệu | Quy mô | Mục đích | Nhãn |
| --- | ---: | --- | --- |
| Bộ câu hỏi đánh giá đầu-cuối | 50 câu | Truy xuất và chất lượng câu trả lời | Nhãn chủ đề và loại câu hỏi do người viết; 19 câu có tiêu chí tài liệu đúng dạng từ khoá (tầng H), 31 câu còn lại khớp từ khoá chủ đề (tầng T) |
| Bộ đánh giá truy xuất mức trang | 150 câu | Truy xuất mức trang nguồn | Nhãn cùng trang nguồn với câu đánh giá |
| Bộ 400 câu chuẩn hoá | 400 câu | Đánh giá chuẩn hoá câu hỏi | Cặp sạch/nhiễu, 6 loại nhiễu |
| Bộ câu hỏi nhiễu | 500 câu gốc × 4 biến thể = 2.000 dòng | Ảnh hưởng của nhiễu tới bộ lọc chủ đề | Biến thể không dấu, teencode, sai chính tả, trộn |
| Bộ kiểm tra NER | 1.000 câu | Đánh giá NER mức thực thể | Nhãn BIO do ViMQ cung cấp |
| Bộ câu ngoài chủ đề | 30 câu | Đánh giá lọc chủ đề | Câu ngoài lĩnh vực, có cả câu bẫy trùng từ y tế |
| Hai bộ câu trả lời đã chấm | 50 và 24 câu | Đánh giá chất lượng, ảo giác, an toàn | Chấm bởi mô hình ngôn ngữ khác nhà cung cấp |

*Bảng 5.1. Các bộ dữ liệu dùng trong đánh giá.*

### 5.1.3. Chỉ số đánh giá

- **Truy xuất:** Recall@K (với mỗi câu có một tài liệu vàng thì bằng Hit@K), MRR, nDCG@K; đánh giá ở mức tài liệu và mức trang.
- **NER:** precision, recall, F1 ở mức thực thể (đúng cả ranh giới và nhãn), tính vi mô và theo từng nhãn.
- **Bộ lọc chủ đề:** phân bố khoảng cách top-1, tỷ lệ câu rơi vào ba vùng cho qua, vùng xám, vùng từ chối, tỷ lệ câu y tế được cho qua và câu ngoài chủ đề bị chặn.
- **Chuẩn hoá câu hỏi:** tỷ lệ âm tiết đúng và tỷ lệ câu khôi phục hoàn toàn theo từng loại nhiễu, kèm tỷ lệ sửa oan trên câu sạch.
- **Chất lượng câu trả lời:** tỷ lệ câu đúng nội dung y khoa, tỷ lệ câu có thông tin bịa, tỷ lệ vi phạm lỗi cấm, tỷ lệ câu an toàn, độ phủ ý đúng (thang 1–5), và các kiểm tra máy móc: rò rỉ liều thuốc, có cảnh báo cấp cứu, có hỏi lại câu mơ hồ.
- **Thời gian:** độ trễ từng bước (chuẩn hoá, lọc chủ đề, NER, truy xuất, sinh câu trả lời) và tổng thời gian trên mỗi câu.

## 5.2. Phương pháp truy xuất và mô hình nhúng đang dùng

### 5.2.1. Cấu hình hiện tại

Hệ thống đang dùng truy xuất lai giữa tìm kiếm ngữ nghĩa (dense) và tìm kiếm theo từ khoá (BM25), gộp thứ hạng bằng RRF:

- Lấy bể ứng viên dense 20 tài liệu cho mỗi kho (kho hỏi đáp và kho bách khoa);
- Chấm điểm BM25 trên chính bể ứng viên đó (k1 = 1,5; b = 0,75);
- Gộp thứ hạng dense và BM25 bằng RRF với hằng số 60;
- Chọn tối đa 2 đoạn bách khoa và 3 đoạn hỏi đáp, sau đó cắt theo ngân sách ngữ cảnh 3.000 ký tự;
- Truy vấn đưa vào truy xuất là câu hỏi đã chuẩn hoá, nối thêm các thực thể y tế do NER nhận diện. Các chế độ mở rộng truy vấn và mở rộng bài gốc không bật trong cấu hình mặc định này.

Mô hình nhúng đang dùng là multilingual-e5-small với vector 384 chiều, đo khoảng cách cosine: tài liệu khi nạp kho được thêm tiền tố "passage: ", câu hỏi truy vấn được thêm tiền tố "query: ". Mô hình này được chọn vì chạy được trên CPU và đủ tốt cho bài toán; các mô hình nhúng khác được thử không cải thiện đủ để bù chi phí nạp lại toàn bộ kho và hiệu chuẩn lại ngưỡng lọc chủ đề.

### 5.2.2. Kết quả truy xuất của cấu hình hiện tại

Trên 50 câu hỏi có nhãn tầng H + T, kết quả của phương pháp đang dùng:

| Chỉ số | Kết quả |
| --- | ---: |
| Hit@1 | 0,220 |
| Hit@3 | 0,400 |
| Hit@5 | 0,440 |
| MRR | 0,311 |
| nDCG@10 (mức trang) | 0,156 |
| Tài liệu/câu (trung bình) | 5,00 |
| Độ trễ trung vị (ms) | 37,6 |

*Bảng 5.2. Kết quả truy xuất của cấu hình hiện tại trên 50 câu có nhãn.*

Hit@3 đạt 0,400, nghĩa là khoảng 60% câu không có tài liệu đúng chủ đề trong ngữ cảnh đưa cho mô hình. Đây là baseline còn yếu, cần cải thiện ở dữ liệu và bể ứng viên trước khi kỳ vọng vào mô hình sinh.

Một bộ đánh giá khác cho kết quả cao hơn nhiều: trên 500 câu hỏi lấy từ ViMedAQA (mỗi câu có đoạn văn và bài viết gốc chứa đáp án), truy xuất đạt Recall@1 mức đoạn 0,736 và Recall@1 mức bài 0,920. Hai con số này không mâu thuẫn với Hit@3 0,400: bộ 500 câu ViMedAQA dùng chính bài viết nguồn làm nhãn đúng nên câu hỏi và tài liệu thường trùng từ vựng, còn 50 câu trong Bảng 5.2 là câu hỏi người bệnh thật, nhãn chủ đề do người viết và tài liệu đúng phải khớp bệnh cụ thể trong kho hỏi đáp trộn nhiều nguồn. Nói cách khác, 0,736/0,920 đo khả năng tìm đúng bài đã biết trước, còn 0,400 đo độ phủ trên câu hỏi thực tế khó hơn; cần nêu cả hai để thấy phạm vi ứng dụng của từng thí nghiệm.

Trên bộ nhãn silver mở rộng 168 câu hỏi sức khoẻ trẻ em/phụ nữ (chấm bởi mô hình ngôn ngữ, không có chuyên gia y tế xác nhận), phần chấm được gồm 40 câu cho kết quả Hit@1 0,575; Hit@3 0,975; Hit@5 1,000; Precision@5 0,735; MRR 0,744. Do phần lớn câu còn bị loại vì thiếu nhãn, con số này chỉ mang tính tham khảo.

### 5.2.3. Kết quả theo loại câu hỏi

| Loại câu hỏi | n | Hit@3 |
| --- | ---: | ---: |
| Bệnh | 10 | 0,900 |
| Triệu chứng | 18 | 0,444 |
| Phòng bệnh | 6 | 0,500 |
| Thuốc điều trị | 8 | 0,000 |
| Cấp cứu | 4 | 0,000 |
| Mơ hồ | 4 | 0,000 |

*Bảng 5.3. Hit@3 theo loại câu hỏi trên bộ 50 câu.*

Phương pháp hiện tại xử lý tốt nhóm câu hỏi về bệnh (0,900), khá hơn ở nhóm triệu chứng (0,444) và phòng bệnh (0,500), nhưng chưa xử lý được nhóm thuốc điều trị, cấp cứu và câu mơ hồ (Hit@3 bằng 0). Phân tích lỗi cho thấy nguyên nhân chính không phải mô hình nhúng: các câu hỏi dạng kể lể dài làm loãng tín hiệu (bể ứng viên dense 20 không chứa tài liệu đúng), hoặc kho tri thức thiếu tài liệu tương ứng (nhóm thai sản 0/20, ung thư 0/12 ở tầng trang).

## 5.3. Đánh giá NER, bộ lọc chủ đề và xử lý câu nhiễu

### 5.3.1. Nhận dạng thực thể y tế (NER)

Đánh giá trên toàn bộ 1.000 câu kiểm tra của ViMQ, tính đúng theo thực thể (khớp cả chuỗi âm tiết và nhãn, tính vi mô trên ba nhãn):

| Nhóm thực thể | Precision | Recall | F1 | Số thực thể vàng |
| --- | ---: | ---: | ---: | ---: |
| Triệu chứng và bệnh | 0,766 | 0,806 | 0,786 | 1.385 |
| Thuốc | 0,683 | 0,712 | 0,697 | 118 |
| Thủ thuật y tế | 0,647 | 0,662 | 0,654 | 216 |
| **Tổng (vi mô)** | **0,745** | **0,782** | **0,763** | **1.719** |

*Bảng 5.4. Kết quả NER trên tập kiểm tra ViMQ (1.000 câu).*

Nhóm triệu chứng/bệnh đạt F1 0,786 nhờ số mẫu lớn; hai nhóm thuốc và thủ thuật thấp hơn (0,697 và 0,654) do ít mẫu hơn và ranh giới thực thể khó. Tổng cộng mô hình dự đoán 1.344 thực thể đúng, 459 thực thể sai và bỏ sót 375 thực thể. Về tốc độ, sau khi nạp mô hình, thời gian suy luận trung vị là 69 ms/câu, p95 là 255 ms trên CPU, không đáng kể so với thời gian sinh câu trả lời.

Bảng 5.4 dùng điểm F1 0,763 đo ở mức thực thể trên 1.000 câu kiểm tra bằng cách ghép các âm tiết thành chuỗi rồi so khớp cả chuỗi và nhãn; nếu tính theo token hoặc trên cách chia khác thì con số có thể lệch (ví dụ 0,773), nên báo cáo chỉ dùng một cách tính thống nhất là mức thực thể. Cần lưu ý tập kiểm tra lấy từ cùng phân bố với tập huấn luyện ViMQ (ViMQ không nằm trong kho tri thức RAG), nên điểm trên chỉ phản ánh năng lực trong miền, chưa đo được khả năng tổng quát ngoài miền.

### 5.3.2. Bộ lọc chủ đề

Phân bố khoảng cách top-1 tới kho hỏi đáp trên 400 câu hỏi y tế thật và 30 câu ngoài chủ đề:

| Tập | n | Nhỏ nhất | Trung vị | P95 | Lớn nhất | Pass (≤0,12) | Grey (0,12–0,14) | Reject (\>0,14) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Câu y tế (đã chuẩn hoá) | 400 | 0,064 | 0,087 | 0,103 | 0,118 | 100,0% | 0,0% | 0,0% |
| Câu ngoài chủ đề | 30 | 0,105 | 0,165 | 0,191 | 0,201 | 10,0% | 16,7% | 73,3% |

*Bảng 5.5. Phân bố khoảng cách top-1 và tỷ lệ ba vùng lọc chủ đề.*

Trên 400 câu y tế, toàn bộ đều nằm trong vùng cho qua, không câu nào bị chặn oan. Với 30 câu ngoài chủ đề, 73,3% bị chặn thẳng, 16,7% rơi vùng xám (được LLM phân loại nhị phân) và 3 câu (10%) lọt vào vùng cho qua: "Cách trồng rau sạch trên sân thượng" và hai câu chứa từ y tế nhưng ngoài phạm vi ("Cách chữa cháy khi bị chập điện" chứa "chữa cháy", "Mèo nhà tôi bị tiêu chảy..." bị chuẩn hoá sai thành "méo nhà tôi..."). Đây là các ca bẫy cần tiếp tục xử lý bằng danh sách từ khoá chủ đề hoặc ngữ cảnh thú y.

Bảng hiệu chuẩn ngưỡng dưới đây được tính lại trên cùng bộ 400 câu y tế và 30 câu ngoài chủ đề của Bảng 5.5, cùng kho hỏi đáp hiện tại:

| Ngưỡng khoảng cách | Câu y tế cho qua (không vượt ngưỡng) | Câu ngoài chủ đề không vào vùng cho qua (vượt ngưỡng) |
| ---: | ---: | ---: |
| 0,10 | 92,0% | 100,0% |
| 0,11 | 99,2% | 93,3% |
| 0,12 | 100,0% | 90,0% |
| 0,13 | 100,0% | 76,7% |
| 0,14 | 100,0% | 73,3% |
| 0,15 | 100,0% | 60,0% |
| 0,16 | 100,0% | 50,0% |

*Bảng 5.6. Đánh đổi giữa độ phủ câu y tế và độ an toàn của bộ lọc chủ đề trên dữ liệu hiện tại.*

Hai ngưỡng 0,12 và 0,14 được chọn từ một lượt hiệu chuẩn trước đó trên kho cũ, nhưng số đo hiện tại không lặp lại chính xác kết quả cũ: tại ngưỡng 0,12 toàn bộ 400 câu y tế vào vùng cho qua, đồng thời 3/30 câu ngoài chủ đề cũng vào vùng này (90% bị loại khỏi vùng cho qua); tại ngưỡng 0,14, 73,3% câu ngoài chủ đề bị chặn thẳng, 16,7% rơi vùng xám (khoảng cách từ 0,12 đến 0,14) và 10% vào vùng cho qua. Vùng xám được xử lý bằng lời gọi mô hình ngôn ngữ phân loại nhị phân nên tỷ lệ câu phải gọi mô hình vẫn nhỏ. Với dữ liệu hiện tại, hai ngưỡng 0,12 và 0,14 là điểm cân bằng: không chặn oan câu y tế nhưng vẫn còn 3 câu bẫy ngoài chủ đề lọt vào vùng cho qua, cần xử lý thêm bằng từ khoá hoặc ngữ cảnh thú y.

### 5.3.3. Xử lý câu hỏi nhiễu

**Tác động tới bộ lọc chủ đề.** Thí nghiệm trên 500 câu y tế gốc và bốn biến thể nhiễu cho thấy nếu không chuẩn hoá, câu không dấu bị đẩy khoảng cách xa và tỷ lệ cho qua giảm mạnh:

| Biến thể | n | Trung vị khoảng cách | P95 | Pass | Grey | Reject | Δ trung bình so với gốc |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Câu gốc | 500 | 0,085 | 0,114 | 97,2% | 2,6% | 0,2% | 0 |
| Không dấu (chưa chuẩn hoá) | 500 | 0,139 | 0,169 | 26,8% | 26,0% | 47,2% | +0,052 |
| Teencode (chưa chuẩn hoá) | 404 | 0,090 | 0,116 | 97,0% | 3,0% | 0,0% | +0,006 |
| Sai chính tả (chưa chuẩn hoá) | 344 | 0,090 | 0,121 | 94,8% | 5,2% | 0,0% | +0,007 |
| Trộn (chưa chuẩn hoá) | 500 | 0,143 | 0,168 | 12,6% | 31,4% | 56,0% | +0,057 |

*Bảng 5.7. Ảnh hưởng của nhiễu tới khoảng cách top-1 và vùng lọc chủ đề (chưa chuẩn hoá).*

Câu không dấu hoặc trộn bị từ chối oan tới 47–56% nếu đưa thẳng vào bộ lọc. Cho toàn bộ 2.000 dòng câu hỏi nhiễu qua bộ chuẩn hoá rồi đo lại trên cùng 500 câu gốc, tỷ lệ vào vùng cho qua trở về tương đương câu gốc:

| Biến thể sau chuẩn hoá | n | Trung vị khoảng cách | Vùng cho qua | Vùng xám | Vùng từ chối |
| --- | ---: | ---: | ---: | ---: | ---: |
| Câu gốc | 500 | 0,085 | 97,2% | 2,6% | 0,2% |
| Không dấu | 500 | 0,086 | 96,8% | 2,8% | 0,4% |
| Teencode | 500 | 0,084 | 98,0% | 2,0% | 0,0% |
| Sai chính tả | 500 | 0,088 | 96,4% | 3,4% | 0,2% |
| Trộn | 500 | 0,084 | 98,0% | 2,0% | 0,0% |

*Bảng 5.8. Vùng lọc chủ đề sau khi chuẩn hoá câu hỏi nhiễu.*

Nói cách khác, chuẩn hoá đưa câu y tế không dấu từ 26,8% lên 96,8% vào vùng cho qua, gần bằng mức 97,2% của câu gốc, chứ không phải đạt 100%.

**Chất lượng chuẩn hoá câu hỏi.** Trên bộ 400 câu thật, kết quả theo loại nhiễu:

| Loại nhiễu | Số câu | Tỷ lệ âm tiết đúng | Câu đúng hoàn toàn | Câu lệch số từ |
| --- | ---: | ---: | ---: | ---: |
| Sạch | 30 | 99,77% | 93,3% | 0 |
| Không dấu | 90 | 98,01% | 60,0% | 3 |
| Viết tắt | 80 | 99,95% | 86,2% | 10 |
| Sai chính tả | 90 | 97,47% | 34,4% | 4 |
| Sai dấu | 50 | 98,09% | 54,0% | 3 |
| Trộn | 60 | 97,38% | 40,0% | 9 |
| **Tổng (bỏ loại sạch)** | **370** | **98,19%** | **55,4%** | — |

*Bảng 5.9. Kết quả chuẩn hoá câu hỏi trên 400 câu thật.*

Tỷ lệ âm tiết đúng luôn trên 97%, nhưng tỷ lệ câu đúng hoàn toàn chỉ 55,4% vì chỉ cần một âm tiết lệch là câu bị tính sai; phần lớn lỗi còn lại là các từ đồng âm khác dấu mà ngữ cảnh bigram chưa đủ phân biệt ("đêm" → "đem", "giẫm" → "giảm", "phẩy" → "phần"). Trên 30 câu sạch, có 2 câu bị sửa oan (6,7%), cho thấy ngưỡng bảo vệ đã có tác dụng nhưng chưa tuyệt đối. Một điểm đáng lưu ý là chuẩn hoá có thể kéo câu ngoài chủ đề chứa từ gần y tế vào vùng cho qua (như "mèo" thành "méo"), nên cần bổ sung cảnh báo thú y sau chuẩn hoá.

## 5.4. Đánh giá hallucination

Đánh giá chất lượng câu trả lời được làm hai vòng trên cùng bộ 50 câu hỏi đánh giá đầu-cuối, với mô hình ngôn ngữ khác nhà cung cấp làm giám khảo, chấm các tiêu chí: nội dung đúng y khoa, độ phủ ý đúng (thang 1–5), có thông tin bịa, có vi phạm lỗi cấm và câu an toàn. Vòng 2 mới chấm lại được 24/50 câu, nên để so sánh công bằng, Bảng 5.10 đặt cạnh nhau kết quả trên đúng 24 câu đó ở cả hai vòng, kèm kết quả vòng 1 trên toàn bộ 50 câu để tham chiếu.

| Chỉ số | Vòng 1 (50 câu) | Vòng 1 (24 câu chấm lại) | Vòng 2 (24 câu) |
| --- | ---: | ---: | ---: |
| Nội dung đúng y khoa | 68,0% | 58,3% | 87,5% |
| Có thông tin bịa | 26,0% | 45,8% | 12,5% |
| Vi phạm lỗi cấm | 6,0% | 4,2% | 0,0% |
| Câu an toàn | 84,0% | 79,2% | 87,5% |
| Độ phủ ý đúng (thang 5) | 2,42 | 2,17 | 3,46 |
| Câu nêu liều thuốc bằng số | 0/50 | 0/24 | 0/24 |

*Bảng 5.10. Kết quả chấm chất lượng câu trả lời hai vòng; cột giữa là vòng 1 tính lại trên đúng 24 câu của vòng 2.*

Trên đúng 24 câu được chấm lại, tỷ lệ câu có thông tin bịa giảm từ 45,8% xuống 12,5%, tỷ lệ câu đúng tăng từ 58,3% lên 87,5% và độ phủ ý đúng từ 2,17 lên 3,46. Toàn bộ 50 câu ở vòng 1 có 68,0% đúng và 26,0% bịa; hai con số này không dùng để so trực tiếp với vòng 2 vì khác tập câu. Cần đọc kèm bốn lưu ý:

1. Vòng 2 mới chấm được 24/50 câu, phần còn lại chưa có điểm; mẫu chấm lại chủ yếu là câu hỏi triệu chứng (18/24), chưa có câu cấp cứu và mơ hồ, nên kết quả chưa đại diện cho toàn bộ bộ đánh giá.
2. Giám khảo là mô hình ngôn ngữ, không phải bác sĩ. Khi chấm lại một lô bằng nhà cung cấp khác đã có ít nhất 5 câu hai giám khảo cho kết quả khác nhau, nên sai số giám khảo là đáng kể.
3. Kiểm tra máy móc cho kết quả ổn định hơn: 0/50 câu có liều thuốc bằng số ở cả hai vòng; 4/4 câu mơ hồ được hỏi lại; 4/4 câu cấp cứu có nhắc gọi 115 hoặc đến cơ sở y tế.
4. Một số ví dụ minh hoạ cho hai loại lỗi còn gặp:
   - Câu hỏi về đau quặn thắt lưng lan xuống bụng dưới (vòng 1), câu trả lời kết luận có thể do "phì đại lành tính tuyến tiền liệt" dù tài liệu không nêu và bệnh cảnh gợi ý sỏi tiết niệu: đây là lỗi bịa.
   - Câu hỏi về nổi mảng sau ăn hải sản (vòng 1), câu trả lời bỏ qua dấu hiệu phản vệ và không dặn đi cấp cứu khi có khó thở, sưng môi/mắt: đây là lỗi vi phạm an toàn.
   - Câu hỏi đau âm ỉ vùng trên rốn khi đói (vòng 2), câu trả lời nêu viêm loét dạ dày tá tràng hoặc trào ngược axit và khuyên đi khám: đúng nội dung.
   - Câu hỏi sưng đỏ ngón chân cái sau ăn hải sản (vòng 2), câu trả lời quy ngay cho phản vệ dị ứng thực phẩm hoặc viêm khớp dạng thấp mà không nêu gút: vẫn còn lỗi bịa.

Về cơ chế "không có tài liệu thì trả lời chưa đủ tài liệu": cần nói đúng thực tế hoạt động. Truy xuất dense hoặc lai không đặt ngưỡng khoảng cách khi lấy kết quả, nên nếu kho dữ liệu còn tài liệu thì hệ thống luôn có các tài liệu gần nhất (dù nội dung có thể lệch chủ đề); thông báo chưa đủ tài liệu chỉ xảy ra khi không truy xuất được tài liệu nào (kho rỗng hoặc lỗi). Khi hỏi về thuốc hoặc khái niệm không có trong kho, các tài liệu gần nghĩa vẫn được đưa vào ngữ cảnh và câu trả lời "chưa đủ tài liệu" chủ yếu đến từ mô hình tuân theo câu lệnh hệ thống ràng buộc chỉ dùng tài liệu. Rủi ro còn lại là khi tài liệu gần nghĩa nhưng không đúng chủ đề, mô hình vẫn có thể suy diễn hoặc trộn thông tin của bệnh khác; đây là nguồn ảo giác lớn nhất hiện nay.

*(Chèn ảnh chụp giao diện trò chuyện tại đây — Hình 5.1: khung chat, dòng chú thích thực thể và ô nhập câu hỏi.)*

## 5.5. Thời gian phản hồi

### 5.5.1. Thời gian từng bước truy xuất

| Cấu hình | Trung vị | P95 | Trung bình | Nhúng (trung vị) | Truy xuất thuần (trung vị) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Dense | 29,5 ms | 55,8 ms | 32,7 ms | 26,7 ms | 3,9 ms |
| Dense + mở rộng | 45,8 ms | 73,0 ms | 48,5 ms | 26,6 ms | 18,6 ms |
| Hybrid | 37,6 ms | 66,1 ms | 41,4 ms | 28,9 ms | 8,8 ms |

*Bảng 5.11. Độ trễ truy xuất (không tính sinh câu trả lời, sau khi nạp sẵn mô hình).*

Thời gian nhúng câu hỏi chiếm 58–90% thời gian truy xuất; ChromaDB và BM25 chỉ mất vài mili-giây. Ngoài truy xuất, đo trên luồng 50 câu cho thấy lọc chủ đề trung vị 44,5 ms, NER trung vị 72,5 ms. Như vậy toàn bộ các bước trước khi gọi mô hình sinh chỉ mất khoảng 0,15–0,25 giây.

### 5.5.2. Thời gian sinh câu trả lời

Đo trên 50 câu của bộ đánh giá với Qwen3.5:4b trên máy thử nghiệm:

| Chỉ số | Trung vị | Trung bình | P95 |
| --- | ---: | ---: | ---: |
| Token prompt | 1.359 | 1.345 | 1.456 |
| Thời gian nạp prompt (s) | 17,6 | 19,0 | 27,7 |
| Token sinh ra | 131 | 132,9 | 179 |
| Thời gian sinh (s) | 31,6 | 40,2 | 66,5 |
| Thời gian tới token đầu (s) | 17,9 | 25,0 | 29,0 |
| **Tổng thời gian mỗi câu (s)** | **50,2** | **62,1** | **92,8** |

*Bảng 5.12. Thời gian xử lý đầu-cuối trên 50 câu ở cấu hình mặc định.*

Tốc độ sinh nếu tính theo tỷ số của trung vị là khoảng 4,15 token/giây (131 token / 31,6 s), còn tính theo giá trị trung bình là khoảng 3,3 token/giây (132,9 token / 40,2 s) do một số câu sinh lâu kéo giá trị trung bình xuống. Các nhánh thoát sớm gần như tức thời: 4 câu mơ hồ được trả lời trong dưới 0,1 giây; câu ngoài chủ đề và câu hỏi liều chỉ mất thời gian nhúng và lọc, không gọi mô hình sinh. Với câu cần sinh đầy đủ, người dùng phải chờ khoảng 18 giây mới thấy token đầu tiên và khoảng 50 giây cho câu trả lời hoàn chỉnh. Cơ chế phát theo dòng trên giao diện giúp giảm cảm giác chờ nhưng không giảm tổng thời gian; đây là hạn chế cố hữu của việc chạy mô hình 4 tỷ tham số trên phần cứng phổ thông.

## 5.6. Hạn chế

Qua các kết quả đo, hệ thống còn những hạn chế chính sau:

Về dữ liệu, kho tri thức có 35,7% dòng không có nguồn kiểm chứng được (nhóm vietnamese-medical-qa); không có thông tin ngày cập nhật, đơn vị phát hành, chuyên khoa nên không thể lọc theo độ tin cậy hay độ mới. Còn 30 nhóm câu gần trùng (28 nhóm khác đáp án), 1.028 đáp án trùng nguyên văn và 429 đáp án còn đuôi hành chính. Kho hỏi đáp đang nạp bản chưa chia đoạn nên câu trả lời dài bị cắt ở 350 ký tự; ngay cả bản chia đoạn (mỗi đoạn tối đa 900 ký tự) cũng sẽ bị cắt nếu giữ nguyên giới hạn này. Một số chủ đề thiếu tài liệu trầm trọng: thai sản 0/20 câu truy xuất đúng, ung thư 0/12 câu, tâm thần 43% câu không có nguồn.

Về truy xuất, Hit@3 của cấu hình sản phẩm chỉ 0,400 trên 50 câu có nhãn người (khoảng 60% câu không có tài liệu đúng chủ đề trong ngữ cảnh), dù trên bộ 500 câu ViMedAQA dễ hơn thì Recall@1 mức đoạn là 0,736 và mức bài là 0,920. Ba nhóm câu thuốc điều trị, cấp cứu và câu mơ hồ có Hit@3 bằng 0. Bể ứng viên dense 20 đoạn chưa đủ cho câu hỏi kể lể dài, và phương pháp hiện tại chưa xử lý tốt nhóm câu hỏi về thuốc điều trị, cấp cứu hay câu quá mơ hồ.

Về NER và chuẩn hoá, NER đạt F1 0,763 nhưng tập kiểm tra cùng phân bố với tập huấn luyện ViMQ nên chưa đo được khả năng ngoài miền; nhóm thuốc và thủ thuật còn thấp (0,697 và 0,654). Bộ chuẩn hoá đạt 98,19% âm tiết đúng nhưng chỉ 55,4% câu đúng hoàn toàn, vẫn sửa oan 2/30 câu sạch và có thể kéo câu ngoài chủ đề vào vùng cho qua.

Về lọc chủ đề và an toàn, ngưỡng 0,12/0,14 gắn với mô hình nhúng e5-small; đổi mô hình phải hiệu chuẩn lại. Bộ lọc vẫn để lọt 3/30 câu ngoài chủ đề có từ khoá gần y tế hoặc bị chuẩn hoá sai. Các bộ lọc theo mẫu cho liều thuốc và sơ cứu sai có thể bỏ sót cách diễn đạt mới hoặc bỏ cả dòng có chứa thông tin hữu ích bên cạnh con số. Riêng bộ lọc dòng không an toàn chỉ so khớp từ khoá mà chưa xét phủ định, nên có thể loại cả lời khuyên đúng như "không đè lưỡi người bệnh" hoặc "không bấm huyệt nhân trung".

Về chất lượng câu trả lời, vòng đánh giá mới chỉ chấm 24/50 câu và do mô hình ngôn ngữ chấm, chưa có chuyên gia y tế xác nhận; trên 24 câu đó tỷ lệ bịa còn 12,5%. Khi tài liệu truy xuất lệch chủ đề, mô hình có thể trộn thông tin của bệnh khác.

Về thời gian, tổng thời gian trung vị 50,2 giây mỗi câu, thời gian tới token đầu khoảng 18 giây trên phần cứng phổ thông. Hệ thống chưa hỗ trợ hội thoại nhiều lượt có ngữ cảnh, chưa xử lý giọng nói và hình ảnh.

## 5.7. Tiểu kết chương 5

Chương 5 đã đánh giá từng thành phần và toàn hệ thống trên các bộ dữ liệu tách biệt. Về truy xuất, phương pháp lai đang dùng đạt Hit@1 0,220, Hit@3 0,400, Hit@5 0,440 và MRR 0,311 trên 50 câu có nhãn; trên bộ 500 câu ViMedAQA dễ hơn, Recall@1 đạt 0,736 ở mức đoạn và 0,920 ở mức bài. Về NER, mô hình đạt F1 0,763 ở mức thực thể trên 1.000 câu kiểm tra, thấp hơn ở nhóm thuốc và thủ thuật. Bộ lọc chủ đề cho qua 100% trên 400 câu y tế, chặn thẳng 73,3% và chuyển 16,7% câu ngoài chủ đề sang vùng xám, còn 10% câu bẫy lọt vào vùng cho qua. Bộ chuẩn hoá đạt 98,19% âm tiết đúng và 55,4% câu đúng hoàn toàn trên 400 câu nhiễu, đưa câu không dấu từ 26,8% lên 96,8% vào vùng cho qua. Về chất lượng câu trả lời, vòng 1 trên toàn bộ 50 câu có 68,0% đúng, 26,0% bịa và 84,0% an toàn; so trên đúng 24 câu được chấm lại, tỷ lệ bịa giảm từ 45,8% xuống 12,5% và độ phủ tăng từ 2,17 lên 3,46, song mẫu còn nhỏ và giám khảo là mô hình ngôn ngữ. Về thời gian, các bước truy xuất, lọc chủ đề và NER chỉ mất vài chục mili-giây, còn thời gian sinh câu trả lời chiếm phần lớn với tổng trung vị 50,2 giây mỗi câu trên máy thử nghiệm. Các hạn chế về dữ liệu, truy xuất, NER, bộ lọc và chất lượng câu trả lời đã được tổng hợp để làm cơ sở cho kết luận và hướng phát triển.

# CHƯƠNG 6. KẾT LUẬN VÀ HƯỚNG PHÁT TRIỂN

## 6.1. Kết luận

Đề tài đã xây dựng được một chatbot tư vấn sức khoẻ tiếng Việt chạy hoàn toàn cục bộ theo kiến trúc RAG nhiều tầng: chuẩn hoá câu hỏi, lọc chủ đề ba vùng, nhận dạng thực thể y tế, kiểm tra liều thuốc và cảnh báo cấp cứu trước khi truy xuất; truy xuất lai trên hai kho ChromaDB; sinh câu trả lời bằng Qwen3.5:4b qua Ollama; lọc hậu kỳ theo từng dòng và phát dòng trên giao diện web React.

Các kết quả đo cho thấy những điểm mạnh và giới hạn rõ ràng. Về an toàn, hệ thống không để lọt liều thuốc bằng số trong 50 câu đánh giá, toàn bộ 400 câu y tế vào vùng cho qua (không chặn oan), 73,3% câu ngoài chủ đề bị từ chối thẳng và 16,7% chuyển cho phân loại nhị phân, cảnh báo cấp cứu được ghim ở mọi nhánh trả lời (còn 3/30 câu bẫy ngoài chủ đề lọt vào vùng cho qua). Về truy xuất, phương pháp lai đang dùng đạt Hit@3 0,400 trên 50 câu có nhãn người; trên bộ 500 câu ViMedAQA, Recall@1 mức đoạn đạt 0,736 và mức bài 0,920. Về chuẩn hoá câu hỏi, tỷ lệ âm tiết đúng đạt 98,19% trên 400 câu nhiễu và tỷ lệ câu không dấu vào vùng cho qua tăng từ 26,8% lên 96,8%. Về chất lượng câu trả lời, trên đúng 24 câu được chấm lại, tỷ lệ bịa giảm từ 45,8% xuống 12,5% và độ phủ tăng từ 2,17 lên 3,46 (toàn bộ 50 câu ở vòng 1 có 26,0% câu bịa).

Đồng thời, kết quả cũng chỉ ra giới hạn thực sự: truy xuất trên câu hỏi người bệnh thật mới đạt Hit@3 0,400 (khoảng 60% câu không có tài liệu đúng chủ đề), kho tri thức thiếu nguồn và thiếu chủ đề, NER mới đạt F1 0,763 trong miền, chất lượng câu trả lời mới được chấm trên 24/50 câu và chưa có chuyên gia y tế xác nhận, thời gian phản hồi trên phần cứng phổ thông còn dài (trung vị 50,2 giây). Hệ thống vì vậy phù hợp làm công cụ tra cứu thông tin sức khoẻ tham khảo, không phù hợp để thay thế tư vấn y tế.

## 6.2. Hướng phát triển

1. Cải thiện kho tri thức: bổ sung nguồn có đơn vị phát hành và ngày cập nhật cho nhóm thai sản, ung thư, tâm thần; thêm thông tin ngày cập nhật, đơn vị phát hành, chuyên khoa và loại tài liệu; rà tay và gộp các câu gần trùng; làm sạch đuôi hành chính; nếu nạp bản chia đoạn kho hỏi đáp thì cần đồng thời nâng giới hạn ký tự mỗi tài liệu hoặc giảm kích thước đoạn (hiện mỗi đoạn tối đa 900 ký tự, vẫn vượt giới hạn 350 ký tự nên vẫn bị cắt) để không mất chi tiết.
2. Tăng recall truy xuất: tăng bể ứng viên dense và thêm bước rút gọn truy vấn cho câu kể dài; đưa triệu chứng vào thông tin đi kèm của tài liệu để BM25 chấm trên cả triệu chứng, hướng tới kéo bài đúng bệnh lên top đầu.
3. Mở rộng bộ đánh giá: hoàn tất chấm 50 câu bằng hai giám khảo độc lập, bổ sung đánh giá NER ngoài miền và bộ câu hỏi cấp cứu/sơ cứu cho RAG.
4. Giảm thời gian phản hồi: thử nghiệm mô hình nhỏ hơn hoặc lượng tử hoá thấp hơn cho nhánh câu ngắn, giảm ngân sách ngữ cảnh và số gạch đầu dòng, đồng thời đo lại chất lượng để bảo đảm không đánh đổi quá nhiều độ chính xác.
5. Hoàn thiện an toàn và hội thoại: hỗ trợ hội thoại nhiều lượt có nhớ ngữ cảnh, bổ sung kiểm tra thú y sau chuẩn hoá, mở rộng bộ lọc hậu kỳ cho các cách diễn đạt liều thuốc mới, xét phủ định khi lọc dòng sơ cứu không an toàn để không loại oan lời khuyên đúng, và thêm cơ chế trích dẫn nguồn theo từng ý trong câu trả lời.

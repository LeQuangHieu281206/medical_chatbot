# Trợ lý Y tế — chatbot RAG tiếng Việt

Chatbot hỏi đáp sức khoẻ chạy trên máy: truy xuất tài liệu y khoa tiếng Việt từ
ChromaDB, nhận diện thực thể bằng NER, rồi để Qwen (qua Ollama) viết câu trả lời
**chỉ dựa trên tài liệu truy xuất được**. Có bộ lọc chủ đề, cảnh báo cấp cứu và
các nhánh trả lời cố định cho câu hỏi về liều thuốc / oresol.

> Thông tin chỉ mang tính tham khảo, **không thay thế** bác sĩ. Không dùng để tự
> chẩn đoán hay tự điều trị.

## Tính năng

- Truy xuất lai (dense + BM25-RRF), parent expansion cho bài bách khoa.
- Lọc chủ đề: từ chối câu hỏi ngoài y tế, kể cả câu viết không dấu.
- Cảnh báo cấp cứu theo nhóm (đau ngực, đột quỵ, tự hại…) trước mọi câu trả lời.
- Câu hỏi về **liều thuốc** và **cách pha oresol** trả lời cố định, không để model
  bịa con số.
- Chuẩn hoá câu hỏi: teencode, thiếu dấu, viết tắt y tế.
- Nạp KB an toàn: Build → Validate → Activate → Rollback, có collection staging.
- Hai giao diện: Next.js (`frontend/`) và Streamlit (`app/ui.py`).
- API có trạng thái sẵn sàng rõ ràng (`/health`, `/ready`), trả 503 thay vì treo
  khi model chưa nạp được.

## Kiến trúc

```
frontend (Next.js)  ──/api/chat──▶  FastAPI (app/api/server.py)
                                        │
                                        ▼
                              MedicalChatbot (app/services/pipeline.py)
                    ┌───────────────────┼────────────────────┐
                    ▼                   ▼                    ▼
            TopicFilter          NER (ViMQ)           Retrieval hybrid
        (app/services/          (app/services/       (pipeline + hybrid.py)
         topic_filter.py)        ner.py)                     │
                    │                                        ▼
                    └──────────────▶  ChromaDB  ◀── kb_store.py (chọn collection)
                                          │
                                          ▼
                                   Qwen qua Ollama (app/services/llm.py)
```

Chi tiết dữ liệu, schema và quy trình nạp: [`data/DATA_CONTRACT.md`](data/DATA_CONTRACT.md).
Triển khai máy mới: [`docs/trien_khai_may_moi.md`](docs/trien_khai_may_moi.md).

## Công nghệ

Python 3.12 · FastAPI + Uvicorn · ChromaDB 1.5.9 · sentence-transformers
(`intfloat/multilingual-e5-small`) · Ollama + Qwen (`qwen3.5:4b`) · Gemini (tuỳ
chọn) · Next.js 16 + TypeScript + Tailwind CSS 4 · Streamlit (bản UI phụ).

## Yêu cầu môi trường

- Linux/macOS/Windows, Python 3.11+ (đang chạy 3.12), ~8 GB RAM trở lên cho Qwen 4B.
- [Ollama](https://ollama.com) chạy nền (chỉ khi dùng provider `ollama`/`auto`).
- Node.js 20+ và npm (cho giao diện Next.js).
- Dung lượng: KB ChromaDB ~0,7 GB, model nhúng ~0,5 GB, model Ollama vài GB.

## Cài đặt

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cd frontend && npm install && cd ..
```

## Cấu hình `.env`

```bash
cp .env.example .env      # KHÔNG commit .env
```

Biến chính (đầy đủ trong `.env.example` và `docs/trien_khai_may_moi.md`):

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `LLM_PROVIDER` | `ollama` | `ollama` \| `gemini` \| `auto` |
| `OLLAMA_MODEL` | `qwen3.5:4b` | model sinh câu trả lời |
| `GEMINI_API_KEY` | — | chỉ cần khi dùng Gemini; **để trống trong repo** |
| `KB_COLLECTION` | theo `kb_store` | ép collection kho hỏi đáp (thắng con trỏ active) |
| `KB_ENCY_COLLECTION` | theo `kb_store` | ép collection kho bách khoa |
| `EMBED_MODEL` | `intfloat/multilingual-e5-small` | phải khớp model đã nhúng KB |
| `HYBRID_RETRIEVAL` | `1` | dense + BM25-RRF |
| `WARMUP_RETRY_SECONDS` | `30` | chờ trước khi thử nạp model lại sau lỗi |

`.env.example` chỉ có placeholder; đừng commit khoá thật.

## Cài Ollama và Qwen

```bash
# Cài Ollama theo hướng dẫn trên ollama.com, rồi:
ollama serve            # hoặc để dịch vụ hệ thống tự chạy
ollama pull qwen3.5:4b
ollama list             # kiểm tra đã có model
```

Máy không có GPU NVIDIA vẫn chạy được (CPU, chậm hơn); giữ `num_ctx=4096` như
cấu hình mặc định để không tràn RAM.

## Chạy backend

```bash
.venv/bin/python -m uvicorn app.api.server:app --host 127.0.0.1 --port 8000
curl -s localhost:8000/health   # {"ok":true,...} — tiến trình còn sống
curl -s localhost:8000/ready    # 200 khi sẵn sàng, 503 kèm lý do khi chưa
```

Lần đầu mất ~15–30 giây để nạp model nhúng + NER. Nếu Ollama lỗi, API vẫn sống và
`/ready` giải thích; `/chat` trả 503 thay vì treo.

UI Streamlit (tuỳ chọn): `.venv/bin/python -m streamlit run app/ui.py`

## Chạy frontend

```bash
cd frontend
npm run dev            # http://localhost:3000
```

Frontend gọi `/api/chat` và chuyển tiếp sang backend ở cổng 8000. Chi tiết:
[`frontend/README.md`](frontend/README.md).

## Chuẩn bị ChromaDB (KB)

Repo **không chứa** vector DB. Hai cách:

1. **Tải KB dựng sẵn** (nhanh, không cần internet lâu): xem
   [`share_kb/README.md`](share_kb/README.md) rồi chép vào `app/db/chroma_db/`.
2. **Nạp từ dữ liệu đã xử lý** — xem mục dưới.

## Nạp KB an toàn

`app/services/ingest_kb.py` tạo collection **staging**, kiểm tra rồi mới ghi con
trỏ `app/db/active_kb.json`. Collection đang chạy không bị chạm tới.

```bash
# KB hỏi đáp (cần data/processed/kb_merged_v3.jsonl — xem data/DATA_CONTRACT.md)
.venv/bin/python app/services/ingest_kb.py \
    --kb data/processed/kb_merged_v3.jsonl --collection medical_kb_v3

# Kho bách khoa (tự tải ViMedAQA từ HuggingFace, cần internet)
.venv/bin/python app/services/ingest_vimedaqa.py

# Trạng thái, quay lui
.venv/bin/python app/services/ingest_kb.py --status
.venv/bin/python app/services/ingest_kb.py --rollback
```

- `--append`: sao chép KB đang chạy sang staging rồi thêm dữ liệu mới — vẫn
  rollback được (cần chỗ trống đĩa ~1 collection).
- Activate xong phải **khởi động lại server** để đọc cấu hình mới.
- Nếu `KB_COLLECTION` đang được đặt, biến đó vẫn thắng con trỏ: script sẽ cảnh
  báo, `--status` hiện dòng `runtime đọc: ... (nguồn: ENV)`.
- **Không dùng** `app/services/ingest.py` và `app/services/ingest_kb_v2.py`: hai
  script cũ xoá collection trước khi nhúng. Chúng chỉ chạy khi có
  `--force-legacy`, và luôn từ chối khi collection đích đang được dùng.

## Kiểm tra chất lượng

```bash
./scripts/check.sh                       # compileall → unit test → validate → red flag → frontend
CHECK_SKIP_FRONTEND=1 ./scripts/check.sh # máy không có Node: bỏ qua frontend (in SKIPPED)
CHECK_STRICT=1 ./scripts/check.sh        # coi nhóm bị bỏ qua là thất bại (exit 3)
```

Script in `SKIPPED` và kết luận `ĐẠT MỘT PHẦN` khi có nhóm chưa chạy được — không
bao giờ báo "tất cả đạt" nếu còn phần bị bỏ qua. Bước bắt buộc lỗi thì dừng ngay
với exit code của bước đó.

Riêng lẻ:

```bash
.venv/bin/python -m compileall -q app scripts tests
.venv/bin/python -m unittest discover -s tests/unit -v
.venv/bin/python scripts/validate_data.py
.venv/bin/python tests/54_test_red_flags.py
node --test tests/frontend/*.test.mjs
cd frontend && npm run lint && npx tsc --noEmit
```

Không cần Ollama, không cần internet, không đụng KB thật cho các bước trên.
Các script trong `tests/` đánh số (07, 20, 49, 50…) là công cụ đo thủ công, cần
model/KB thật nên không nằm trong `check.sh`.

## Giới hạn y tế và an toàn

- Không chẩn đoán, không kê đơn, không đưa liều cụ thể; câu hỏi về liều nhận câu
  trả lời cố định kèm lời khuyên hỏi dược sĩ/bác sĩ.
- Câu hỏi liên quan cấp cứu (đau ngực, khó thở, đột quỵ, co giật, tự hại…) được
  chèn cảnh báo **trước** câu trả lời: gọi **115**; bạo lực gia đình **113**;
  bảo vệ trẻ em **111**.
- Câu trả lời chỉ dựa trên tài liệu trong KB; thiếu tài liệu thì từ chối trả lời
  thay vì suy đoán.
- Dữ liệu KB có nguồn và giấy phép riêng trong `data/sources/` — xem
  `data/DATA_CONTRACT.md` trước khi dùng lại.
- Không nhập thông tin định danh cá nhân của người bệnh vào chat.

## Cấu trúc thư mục

```
app/api/server.py        FastAPI bridge (health/ready/chat/models)
app/services/pipeline.py Luồng trả lời: lọc chủ đề → NER → truy xuất → sinh
app/services/topic_filter.py, hybrid.py, red_flags.py, ors.py, ner.py
app/services/ingest_kb.py, ingest_vimedaqa.py, kb_store.py  (nạp KB an toàn)
app/services/grounding.py  công cụ đo offline (chưa nối vào pipeline)
scripts/                 công cụ dữ liệu + check.sh
tests/unit/              unit test (không cần model)
tests/frontend/          test frontend bằng node --test
frontend/                giao diện Next.js
data/DATA_CONTRACT.md    hợp đồng dữ liệu + quy trình thêm dữ liệu
```

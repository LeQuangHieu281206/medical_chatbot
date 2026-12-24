# Medical Chatbot — trợ lý hỏi đáp y tế tiếng Việt (RAG)

Chatbot hỏi đáp sức khoẻ có thể chạy **hoàn toàn trên máy**: câu hỏi tiếng Việt được chuẩn hoá,
lọc chủ đề, nhận diện thực thể y tế, truy xuất tài liệu liên quan từ knowledge base nội bộ
(ChromaDB), rồi để LLM (Qwen qua Ollama hoặc API Gemini/ShopDonk) viết câu trả lời **chỉ dựa trên tài liệu
truy xuất được**. Câu hỏi ngoài phạm vi y tế bị từ chối; câu hỏi nguy hiểm được chèn cảnh
báo cấp cứu trước khi trả lời.

Dự án phục vụ **học tập và nghiên cứu cá nhân** (đồ án sinh viên): mục tiêu là hiểu và đo
được ảnh hưởng của các phương pháp truy xuất trong một pipeline RAG, không phải tạo sản
phẩm y tế.

> ⚠️ Thông tin chỉ mang tính tham khảo, **không thay thế bác sĩ**. Hệ thống không chẩn
> đoán, không kê đơn, không đưa liều thuốc cụ thể và chưa được chuyên gia y tế kiểm định.

## Tính năng

- Hỏi đáp tiếng Việt theo ngữ cảnh y tế (kể cả câu không dấu, teencode, viết tắt y tế).
- Truy xuất từ knowledge base nội bộ bằng **ChromaDB** + embedding
  `intfloat/multilingual-e5-small`.
- So sánh ba phương pháp truy xuất: **Dense**, **Query Expansion**, **Hybrid** (dense + BM25-RRF).
- Nhận diện thực thể y tế (NER, fine-tune từ ViMQ) để cải thiện truy vấn.
- Cảnh báo cấp cứu theo nhóm triệu chứng (đau ngực, đột quỵ, co giật, tự hại…).
- Câu hỏi về **liều thuốc** và **cách pha oresol** trả lời theo mẫu cố định, không để model bịa số.
- Backend **FastAPI** (`/chat` dạng SSE, `/health`, `/ready`, `/models`), giao diện **Next.js**.
- Chạy LLM local qua **Ollama** (không gửi dữ liệu ra ngoài; Gemini/ShopDonk chỉ khi tự cấu hình).
- **Docker Compose** cho Windows: backend + frontend, dữ liệu lớn mount từ máy host.
- Bộ **unit test + frontend test** và **báo cáo đánh giá retrieval** có số liệu tái lập được.

## Chạy nhanh bằng Docker trên Windows

Cần: Windows 10/11 + [Docker Desktop](https://www.docker.com/products/docker-desktop/)
(WSL2 backend), ~10 GB đĩa trống, [Ollama cho Windows](https://ollama.com/download/windows) nếu chọn Qwen local,
8 GB RAM trở lên.

**1. Clone repository**

```powershell
git clone -b LQH/test https://github.com/LeQuangHieu281206/medical_chatbot.git
cd medical_chatbot
```

> Bản có Docker + FastAPI + Next.js đang nằm trên nhánh **`LQH/test`**; nhánh `main` là bản
> trước đó (chưa có `docker-compose.yml`). Vì vậy cần `-b LQH/test` như trên.

Repo **không chứa** dữ liệu lớn (model NER, ChromaDB, data runtime) — các phần đó nằm trong
GitHub Release.

**2. Tải runtime data từ GitHub Release**

Vào thẳng trang Release:
<https://github.com/LeQuangHieu281206/medical_chatbot/releases/tag/v0.1.0-demo>

tải **cả hai** asset:

| Asset | Dung lượng | Nội dung |
|---|---:|---|
| `medical-chatbot-runtime-data-v0.1.0-part1-ner.zip` | 786 MiB | `models/ner_model/` |
| `medical-chatbot-runtime-data-v0.1.0-part2-chroma-data.zip` | 373 MiB | `app/db/chroma_db/`, `app/db/embed_model.txt`, `data/processed/` (8 file runtime), `data/sources/red_flags.jsonl` |

SHA-256 để kiểm tra sau khi tải:

```
cd1b52858b70e801eb3ec3a6ce33bab5b7c5fb02d9d65e9a775fc3ce34475fa3  part1-ner.zip
b3696206eb53f3979b91072da43e116df316fae973f9f1d78475a8e92a0128ab  part2-chroma-data.zip
```

**3. Giải nén vào thư mục gốc repo** (nơi có `docker-compose.yml`)

```powershell
Expand-Archive .\medical-chatbot-runtime-data-v0.1.0-part1-ner.zip -DestinationPath .
Expand-Archive .\medical-chatbot-runtime-data-v0.1.0-part2-chroma-data.zip -DestinationPath .
Test-Path .\models\ner_model\config.json        # phải True
Test-Path .\app\db\chroma_db\chroma.sqlite3     # phải True
Test-Path .\app\db\embed_model.txt              # phải True
```

Sau khi giải nén **cả hai** asset, thư mục repo phải có đúng các đường dẫn sau:

```
models/ner_model/
app/db/chroma_db/
app/db/embed_model.txt
data/processed/
data/sources/red_flags.jsonl
```

**4. Chọn LLM**

**Dùng ShopDonk (không cần Ollama)**: nếu chưa có `.env`, sao chép `.env.example`
thành `.env`, sau đó điền/sửa mỗi biến đúng một lần:

```ini
LLM_PROVIDER=shopdonk
SHOPDONK_API_KEY=YOUR_API_KEY
SHOPDONK_BASE_URL=https://api.shopdonk.com/v1
SHOPDONK_MODEL=YOUR_MODEL_ID
```

Thay hai placeholder bằng key và ID model được cấp quyền tại ShopDonk. Chọn model
text hỗ trợ Chat Completions và streaming; dự án dùng giới hạn token nhỏ cho phân loại,
nên ưu tiên model không suy luận dài. Xem [tài liệu ShopDonk](https://shopdonk.com/docs/openai-format).
Không commit `.env`. Câu hỏi và ngữ cảnh RAG có thể được gửi ra API bên thứ ba;
chỉ thử với dữ liệu giả lập/không định danh. Model NER và ChromaDB vẫn cần thiết.

**Nếu muốn sử dụng Qwen local**, giữ `LLM_PROVIDER=ollama` rồi cài Ollama:

```powershell
ollama pull qwen3.5:4b          # ~2,5 GB
ollama list                     # phải thấy qwen3.5:4b
setx OLLAMA_HOST "0.0.0.0:11434"    # bắt buộc: mặc định Ollama chỉ nghe 127.0.0.1
```

Sau `setx`, **Quit** Ollama ở khay hệ thống rồi mở lại. Kiểm tra từ trong Docker:

```powershell
docker run --rm curlimages/curl -s http://host.docker.internal:11434/api/tags
```

**5. Chạy Docker Compose**

```powershell
docker compose up --build
```

Lần đầu: build 2 ảnh ~8–12 phút; backend tải model embedding `e5-small` (~470 MB, cần internet).

**6. Mở giao diện**

- Giao diện: <http://localhost:3000>
- Kiểm tra backend: <http://localhost:8000/health> và <http://localhost:8000/ready>

Kiểm tra danh sách model: <http://localhost:8000/models> và <http://localhost:3000/api/models>.
ShopDonk phải xuất hiện trong cả hai; `ready: true` chỉ nghĩa là đã có cấu hình, không xác thực key.

Lần đầu `/ready` có thể mất 1–2 phút (nạp NER + embedding). Chi tiết từng bước và bảng lỗi:
[`HUONG_DAN_DOCKER_WINDOWS.md`](HUONG_DAN_DOCKER_WINDOWS.md).

## Kiến trúc

```
frontend/ (Next.js :3000)
  └─ /api/chat, /api/models  (route handler, proxy server-side)
        │  MEDBOT_API_URL=http://backend:8000
        ▼
backend (FastAPI :8000)  app/api/server.py
        ▼
MedicalChatbot  app/services/pipeline.py
   ├─ chuẩn hoá câu hỏi      normalizer.py
   ├─ lọc chủ đề             topic_filter.py
   ├─ NER                    ner.py            (models/ner_model)
   ├─ truy xuất              hybrid.py, rerank.py  → ChromaDB (app/db/chroma_db)
   └─ sinh câu trả lời       llm.py            → Ollama / Gemini / ShopDonk
```

| Thành phần | Công nghệ | Cổng |
|---|---|---|
| Backend | Python 3.12, FastAPI + Uvicorn, ChromaDB 1.5.9, sentence-transformers, torch (CPU) | 8000 |
| Frontend | Next.js 16, React 19, TypeScript, Tailwind CSS 4 | 3000 |
| LLM | Ollama + Qwen `qwen3.5:4b` (tuỳ chọn Gemini/ShopDonk) | 11434 (host) |
| NER | `models/ner_model/` (fine-tune từ ViMQ) | — |
| Dữ liệu | ChromaDB `medical_kb_v3` (25.197 chunk) + `medical_kb_vimedaqa` (17.952) | — |

Trong Docker: `models/ner_model/` và `data/` mount **read-only**; `app/db/chroma_db/` mount
**đọc-ghi** vì SQLite cần tạo file WAL (backend chỉ `query`, không ingest).

## Cài đặt

Chạy trực tiếp không cần Docker (Linux/macOS, hoặc Windows có Python):

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                    # KHÔNG commit .env
cd frontend && npm install && cd ..
```

Biến môi trường chính (`LLM_PROVIDER`, `OLLAMA_MODEL`, `KB_COLLECTION`, `EMBED_MODEL`…):
xem [`.env.example`](.env.example) và [`docs/trien_khai_may_moi.md`](docs/trien_khai_may_moi.md).
Ghi chú riêng cho Windows: [`docs/windows.md`](docs/windows.md).

## Chạy backend

```bash
.venv/bin/python -m uvicorn app.api.server:app --host 127.0.0.1 --port 8000
curl -s localhost:8000/health   # {"ok":true,...} — tiến trình còn sống
curl -s localhost:8000/ready    # 200 khi sẵn sàng, 503 kèm lý do khi chưa
```

Lần đầu mất 15–30 giây để nạp embedding + NER. Nếu Ollama lỗi, API vẫn sống và `/ready`
giải thích; `/chat` trả 503 thay vì treo. UI phụ bằng Streamlit:
`.venv/bin/python -m streamlit run app/ui.py`.

## Chạy frontend

```bash
cd frontend
npm run dev            # http://localhost:3000
```

Frontend gọi `/api/chat`, `/api/models` rồi chuyển tiếp sang backend ở cổng 8000
(biến `MEDBOT_API_URL`). Chi tiết: [`frontend/README.md`](frontend/README.md).

## Nạp KB an toàn

Repo không chứa vector DB; lấy từ Release (mục 2) hoặc nạp lại. Nếu có gói chia sẻ KB dựng
sẵn, xem [`share_kb/README.md`](share_kb/README.md) (gói này chỉ để local, không nằm trong git).

`app/services/ingest_kb.py` tạo collection **staging**, kiểm tra rồi mới ghi con trỏ
`app/db/active_kb.json` — collection đang chạy không bị chạm tới:

```bash
.venv/bin/python app/services/ingest_kb.py \
    --kb data/processed/kb_merged_v3.jsonl --collection medical_kb_v3
.venv/bin/python app/services/ingest_kb.py --status      # trạng thái collection
.venv/bin/python app/services/ingest_kb.py --rollback    # quay lui
```

- `--append`: sao KB đang chạy sang staging rồi thêm dữ liệu mới (vẫn rollback được).
- Activate xong phải **khởi động lại server** để đọc con trỏ mới.
- Hai script cũ `app/services/ingest.py` và `app/services/ingest_kb_v2.py` **không dùng nữa**
  (chúng xoá collection trước khi nhúng); chỉ chạy khi có cờ `--force-legacy` và luôn từ chối
  nếu collection đích đang được dùng.
- Chi tiết dữ liệu/nguồn: [`data/DATA_CONTRACT.md`](data/DATA_CONTRACT.md).

## Kiểm tra chất lượng

```bash
./scripts/check.sh                        # 7 bước: compileall → unit test → validate data
                                          # → red-flag regression → frontend lint/tsc/test
.venv/bin/python -m unittest discover -s tests/unit      # 284 test
node --test tests/frontend/*.test.mjs                    # 15 test frontend
```

Không cần Ollama, không cần internet, không đụng KB thật. Máy không có Node:
`CHECK_SKIP_FRONTEND=1 ./scripts/check.sh` — script in `SKIPPED` và kết luận `ĐẠT MỘT PHẦN`,
không bao giờ báo "tất cả đạt" khi còn phần bị bỏ qua. Các script đánh số trong `tests/`
(07, 20, 49, 50…) là công cụ đo thủ công, cần model/KB thật nên không nằm trong `check.sh`.

## Đánh giá retrieval đã làm

| Giai đoạn | Nội dung | Tài liệu |
|---|---|---|
| E1 | Audit kho tri thức: phủ chủ đề, nguồn còn thiếu | `reports/evaluation/e1_audit_20261206_094319.json` |
| E2 | Benchmark 150 câu, so sánh dense / hybrid theo tầng | [`BAO_CAO_E1_E2_20261206.md`](reports/evaluation/BAO_CAO_E1_E2_20261206.md) |
| E2.1 | Chia đều quota top-5 giữa các phương pháp, tách ảnh hưởng thứ tự encyc-first | [`retrieval_e2_1_equal_quota.md`](reports/retrieval_e2_1_equal_quota.md) |
| E2.2 | Benchmark 168 câu, pool 1.560 cặp, nhãn **AI silver** (2 lượt + phân xử), metric cơ bản | [`e2_2_basic_silver_report.md`](reports/evaluation/e2_2/e2_2_basic_silver_report.md) |

Kết quả E2.2 (relevant = relevance ≥ 1, chỉ 40/168 query đủ nhãn):

| Phương pháp | Hit@1 | Hit@3 | Hit@5 | Precision@5 | MRR |
|---|---:|---:|---:|---:|---:|
| Dense | 0,600 | 0,825 | 0,850 | 0,544 | 0,705 |
| Query Expansion | 0,600 | 0,950 | 1,000 | 0,710 | 0,746 |
| Hybrid | 0,575 | 0,975 | 1,000 | 0,735 | 0,744 |

Đọc con số này cho đúng: nhãn do **AI tạo** (chưa có chuyên gia xác nhận), 326/1.560 cặp còn
`insufficient_context`, mẫu nhỏ nên **không** kết luận phương pháp nào tốt hơn về mặt y khoa.
Cách chấm, cách chạy lại và giới hạn: [`reports/evaluation/e2_2/README.md`](reports/evaluation/e2_2/README.md).

## Giới hạn y tế và an toàn

- **Không phải công cụ y tế**: không chẩn đoán, không kê đơn, không đưa liều cá nhân hoá.
- Trả lời **chỉ từ tài liệu truy xuất được**; thiếu tài liệu thì từ chối thay vì suy đoán.
- Cảnh báo cấp cứu chèn trước câu trả lời: gọi **115**; bạo lực gia đình **113**; trẻ em **111**.
- Đánh giá hiện tại đo **retrieval**, chưa đo chất lượng câu trả lời cuối; nhãn là AI silver.
- Model local chạy CPU chậm hơn (vài giây/câu); `qwen3.5:4b` cần ~8 GB RAM.
- Nội dung KB lấy từ nguồn công khai (`data/sources/`); **xem điều kiện của từng nguồn** trong
  [`data/DATA_CONTRACT.md`](data/DATA_CONTRACT.md) trước khi dùng lại hoặc phát hành lại.
- Không nhập thông tin định danh cá nhân của người bệnh vào chat.

## Lỗi thường gặp

| Hiện tượng | Nguyên nhân | Cách sửa |
|---|---|---|
| Giao diện báo "Không kết nối được dịch vụ trợ lý" | backend chưa lên/không healthy | `docker compose ps`, `docker compose logs --tail 50 backend` |
| `/ready` 503, log ghi *"Ollama chưa chạy trên Windows"* | Ollama tắt hoặc chỉ nghe `127.0.0.1` | `setx OLLAMA_HOST "0.0.0.0:11434"` rồi mở lại Ollama |
| Log ghi *"Chưa có model qwen3.5:4b"* | chưa pull model | `ollama pull qwen3.5:4b` |
| Log ghi *"Không thấy model NER tại /app/models/ner_model"* | chưa giải nén part1 | làm mục 2, bước 3 |
| Log ghi *"Không thấy ChromaDB tại /app/app/db/chroma_db"* | chưa giải nén part2 | làm mục 2, bước 3 |
| `port is already allocated` | cổng 3000/8000 đang bận | đổi `ports` trong `docker-compose.yml` |
| Trả lời rất chậm | chạy CPU | bình thường; hoặc `OLLAMA_MODEL=qwen3.5:2b` |

Chi tiết đầy đủ: [`HUONG_DAN_DOCKER_WINDOWS.md`](HUONG_DAN_DOCKER_WINDOWS.md).

## Tài liệu chi tiết

| Tài liệu | Nội dung |
|---|---|
| [`HUONG_DAN_DOCKER_WINDOWS.md`](HUONG_DAN_DOCKER_WINDOWS.md) | Cài Docker/Ollama trên Windows, xử lý lỗi |
| [`docs/trien_khai_may_moi.md`](docs/trien_khai_may_moi.md) | Triển khai máy mới, biến môi trường, nạp KB |
| [`docs/windows.md`](docs/windows.md) | Ghi chú chạy trực tiếp trên Windows (không Docker) |
| [`data/DATA_CONTRACT.md`](data/DATA_CONTRACT.md) | Hợp đồng dữ liệu, nguồn, quy trình thêm dữ liệu |
| [`frontend/README.md`](frontend/README.md) | Kiến trúc giao diện Next.js |
| [`reports/evaluation/BAO_CAO_E1_E2_20261206.md`](reports/evaluation/BAO_CAO_E1_E2_20261206.md) | Báo cáo audit kho + benchmark E2 |
| [`reports/retrieval_e2_1_equal_quota.md`](reports/retrieval_e2_1_equal_quota.md) | Phân tích E2.1 (quota đều, ảnh hưởng thứ tự encyc-first) |
| [`reports/evaluation/e2_2/README.md`](reports/evaluation/e2_2/README.md) | Quy trình E2.2 + cách chạy lại đánh giá |
| [`reports/cleanup_review_20261206.md`](reports/cleanup_review_20261206.md) | Rà soát dọn dẹp repo (mức an toàn khi xoá) |

## Cấu trúc thư mục

```
app/api/server.py         FastAPI: /chat (SSE), /health, /ready, /models
app/services/pipeline.py  Luồng trả lời: chuẩn hoá → lọc chủ đề → NER → truy xuất → sinh
app/services/             kb_store, hybrid, topic_filter, red_flags, ors, llm, ner, grounding…
frontend/                 Giao diện Next.js (route handler proxy sang backend)
scripts/check.sh          7 bước kiểm tra (compile, unit, validate, red-flag, frontend)
tests/unit/               284 unit test (không cần model)
tests/frontend/           15 test frontend (node --test)
reports/                  Báo cáo E1/E2/E2.1/E2.2 + công cụ đánh giá
Dockerfile.backend        Ảnh backend FastAPI
frontend/Dockerfile       Ảnh giao diện Next.js
docker-compose.yml        backend (:8000) + frontend (:3000)
```

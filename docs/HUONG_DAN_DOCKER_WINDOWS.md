# Hướng dẫn chạy chatbot bằng Docker trên Windows

Dành cho máy Windows của đồng nghiệp. Kiến trúc: **backend FastAPI + giao diện Next.js trong Docker**,
**Ollama cài trực tiếp trên Windows** (không nằm trong Docker, để dùng GPU và không phải tải lại model).

```
Windows host                              Docker
┌────────────────────────────┐     ┌──────────────────────┐   ┌────────────────────────┐
│ Ollama :11434 (qwen3.5:4b) │◀────│ backend (FastAPI)    │◀──│ frontend (Next.js)     │
│ models/ner_model/  (ro)    │     │ :8000                │   │ :3000                  │
│ app/db/chroma_db/  (rw)    │     │ python 3.12 + torch  │   │ node 22                │
│ data/              (ro)    │     └──────────────────────┘   └────────────────────────┘
└────────────────────────────┘        http://localhost:3000  ← mở bằng trình duyệt
```

Trình duyệt **chỉ** nói chuyện với `localhost:3000`. Next.js có route handler
(`frontend/src/app/api/chat`, `.../api/models`) chuyển tiếp sang backend `http://backend:8000`
trong cùng network Docker — nên không cần cấu hình CORS và không cần biến `NEXT_PUBLIC_*`.

## 1. Cài Docker Desktop

1. Tải: <https://www.docker.com/products/docker-desktop/> → **Download for Windows**.
2. Chạy file cài, chọn **Use WSL 2 instead of Hyper-V** (mặc định).
3. Khởi động lại máy nếu được yêu cầu, mở Docker Desktop, chờ **Engine running**.

Kiểm tra trong PowerShell:

```powershell
docker --version
docker compose version
```

## 2. Bật WSL2 backend (nếu cần)

Nếu Docker báo *"WSL 2 installation is incomplete"*:

```powershell
wsl --install
wsl --update
wsl --set-default-version 2
```

Mở Docker Desktop → **Settings → General → Use the WSL 2 based engine** → Apply & restart.
Kiểm tra ảo hoá: **Task Manager → Performance → CPU → Virtualization: Enabled**; nếu tắt, bật
Intel VT-x / AMD-V trong BIOS.

## 3. Cài Ollama trên Windows

1. Tải: <https://ollama.com/download/windows> → chạy `OllamaSetup.exe`.
2. Ollama chạy nền ở khay hệ thống, mặc định chỉ nghe `http://127.0.0.1:11434`.

**Quan trọng — cho container truy cập được Ollama.** Mặc định Ollama chỉ nghe `127.0.0.1`
nên container gọi `host.docker.internal` sẽ bị từ chối:

```powershell
setx OLLAMA_HOST "0.0.0.0:11434"
```

Sau đó **Quit** Ollama ở khay hệ thống rồi mở lại từ Start Menu.

## 4. Chạy Ollama (nếu cần xem log)

Bản cài Windows tự chạy server. Nếu muốn chạy tay:

```powershell
ollama serve
```

## 5. Tải model

```powershell
ollama pull qwen3.5:4b
```

Model ~2,5 GB. Máy yếu RAM/VRAM có thể dùng model nhỏ hơn (xem mục 10).

## 6. Kiểm tra

```powershell
ollama list
curl http://127.0.0.1:11434/api/tags
```

Kiểm tra **từ trong Docker** (đây chính là đường backend sẽ đi):

```powershell
docker run --rm curlimages/curl -s http://host.docker.internal:11434/api/tags
```

Nếu lỗi `Connection refused` → quay lại mục 3 (`OLLAMA_HOST=0.0.0.0:11434`).

## 7. Lấy mã nguồn

Cách A — clone:

```powershell
git clone https://github.com/LeQuangHieu281206/medical_chatbot.git
cd medical_chatbot
```

Cách B — nhận file nén từ nhóm, giải nén ra ví dụ `D:\medical_chatbot`, rồi `cd` vào đó.

Cần có: `Dockerfile.backend`, `docker-compose.yml`, `.dockerignore`, `requirements.txt`,
thư mục `app/` và `frontend/`.

## 8. Kiểm tra model NER là **thư mục**, không phải file zip

```powershell
Test-Path .\models\ner_model\config.json      # phải True
```

Nếu chỉ có `models\ner_model.zip` thì giải nén trước (Docker **không** tự giải nén):

```powershell
Expand-Archive .\models\ner_model.zip -DestinationPath .\models\ner_model
Test-Path .\models\ner_model\config.json      # True
```

## 9. Kiểm tra ChromaDB và data

```powershell
Test-Path .\app\db\chroma_db\chroma.sqlite3   # phải True
Test-Path .\data\sources\red_flags.jsonl      # phải True
Test-Path .\data\processed\diacritics_lexicon.json
```

Nếu thiếu `app/db/chroma_db`, chép từ máy đã ingest (không chạy ingest trên máy đồng nghiệp).

## 10. Chạy app

```powershell
docker compose up --build
```

- Lần đầu: build 2 ảnh ~8–12 phút (backend tải torch/transformers; frontend `npm ci` + `next build`).
- Lần đầu chạy: backend tải model embedding `intfloat/multilingual-e5-small` (~470 MB) — cần internet,
  cache giữ trong volume `hf-cache`.
- Frontend chỉ khởi động **sau khi** backend healthy (`depends_on: service_healthy`).
- Chạy nền: `docker compose up -d --build`; xem log: `docker compose logs -f backend`.
- Đổi model Ollama: `$env:OLLAMA_MODEL="qwen3.5:2b"; docker compose up -d --build backend`.

Kiểm tra nhanh backend:

```powershell
curl http://127.0.0.1:8000/health     # {"ok":true,"state":"ready",...}
curl http://127.0.0.1:8000/ready      # ready=true, tên collection đang dùng
```

## 11. Mở giao diện

Trình duyệt: <http://localhost:3000>

Tin nhắn đầu tiên có thể chậm hơn (backend đang nạp NER + embedding).

## 12. Lỗi thường gặp

| Hiện tượng | Nguyên nhân | Cách sửa |
|---|---|---|
| Giao diện báo *"Không kết nối được dịch vụ trợ lý"* | Backend chưa chạy/ chưa healthy | `docker compose ps` (backend phải **healthy**), `docker compose logs --tail 50 backend` |
| `/health` trả `"state":"failed"`, `/ready` 503 | Ollama không tới được hoặc thiếu model | Kiểm tra mục 3 và 6; xem log backend để đọc thông báo cụ thể |
| Log backend: *"Ollama chưa chạy trên Windows (đang gọi http://host.docker.internal:11434)"* | Ollama tắt hoặc chỉ nghe `127.0.0.1` | Chạy Ollama; `setx OLLAMA_HOST "0.0.0.0:11434"` rồi mở lại; kiểm tra bằng `docker run --rm curlimages/curl -s http://host.docker.internal:11434/api/tags` |
| Log backend: *"Chưa có model qwen3.5:4b"* | Chưa pull model | `ollama pull qwen3.5:4b`, kiểm tra `ollama list` |
| Log backend: *"Không thấy model NER tại /app/models/ner_model"* | Chưa giải nén / sai vị trí | Làm mục 8 |
| Log backend: *"Không thấy ChromaDB tại /app/app/db/chroma_db"* | Thiếu thư mục DB | Làm mục 9 |
| `port is already allocated` (3000 hoặc 8000) | Cổng đang bị dùng | Sửa `ports` trong `docker-compose.yml`, ví dụ `"3001:3000"`, rồi mở `http://localhost:3001` |
| `frontend` không lên dù backend chạy | `next build` lỗi (thiếu RAM/TypeScript) | `docker compose build frontend` xem log |
| Build chậm ở `pip install` / `npm ci` | Mạng chậm | Chờ; chạy lại `docker compose build` (dùng cache) |
| Trả lời rất chậm | Chạy CPU với model 4b | Bình thường; hoặc dùng `qwen3.5:2b` |
| `container name "/medbot-backend" is already in use` | Container cũ còn | `docker compose down` rồi chạy lại |
| `WSL 2 installation is incomplete` | Thiếu/cũ WSL | `wsl --update`, bật WSL2 backend (mục 2) |

## Lệnh hữu ích

```powershell
docker compose up -d --build      # chạy nền
docker compose ps                 # trạng thái + health
docker compose logs -f backend    # log backend
docker compose logs -f frontend   # log frontend
docker compose down               # dừng và xoá container
docker compose build --no-cache   # build lại từ đầu
docker system df                  # dung lượng ảnh/volume
```

## Ghi chú kỹ thuật

- Ảnh Docker **không chứa** model NER, ChromaDB, `data/`; cả ba mount từ máy host.
  `models/ner_model` và `data/` mount **read-only**; `app/db/chroma_db` phải mount **đọc-ghi**
  vì SQLite cần tạo file WAL/journal khi mở — backend chỉ query, không ingest.
- Ollama **không** nằm trong Docker; backend gọi qua `host.docker.internal:11434`
  (biến `OLLAMA_BASE_URL`). Trong container, `OLLAMA_BASE_URL` được ánh xạ sang `OLLAMA_HOST`
  trước khi import thư viện `ollama`.
- Frontend gọi backend qua `MEDBOT_API_URL=http://backend:8000` (tên service trong network Docker).
  Không có biến `NEXT_PUBLIC_*` trong code, nên không cần build arg cho URL API.
- Streamlit (`app/ui.py`) vẫn còn trong repo như đường chạy phụ, **không** dùng trong bản Docker này.
- Không cần Python, không cần Node, không cần venv trên máy đồng nghiệp.

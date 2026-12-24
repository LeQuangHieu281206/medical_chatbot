# Cập nhật Medical Chatbot – ShopDonk

Bản ZIP là **bản cập nhật chèn vào project hiện tại**, không phải bộ cài mới.
File RAR đã có provider ShopDonk trong `llm.py` và biến Docker, nhưng thiếu
`frontend/src/app/api/models/route.ts`. Do đó trình duyệt không lấy được danh sách
AI từ FastAPI và model-picker cũ tự hiển thị Qwen/Gemini dự phòng.

## 1. Cập nhật các file

Sao lưu source code hiện tại hoặc commit các thay đổi (không commit file .env).
Mở PowerShell tại thư mục có `docker-compose.yml`. Tải file ZIP cập nhật vào
thư mục này và chạy:

```powershell
Expand-Archive .\MedicalChatbot-ShopDonk-patch.zip -DestinationPath . -Force
```

ZIP chỉ chứa source/config mẫu và test; không chứa .env, dữ liệu ChromaDB, NER,
runtime ZIP hay API Key. Không xóa bất kỳ dữ liệu đã giải nén nào của project.
Kiểm tra file mới:

```powershell
Test-Path .\frontend\src\app\api\models\route.ts
```

## 2. Cấu hình .env (ở thư mục gốc, không phải frontend)

Nếu chưa có:

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

Giữ các biến khác. Sửa hoặc thêm mỗi biến đúng một lần:

```ini
LLM_PROVIDER=shopdonk
SHOPDONK_API_KEY=YOUR_API_KEY
SHOPDONK_BASE_URL=https://api.shopdonk.com/v1
SHOPDONK_MODEL=YOUR_MODEL_ID
```

Thay YOUR_API_KEY và YOUR_MODEL_ID bằng giá trị thật từ ShopDonk. Không gửi key
qua chat, commit lên Git hoặc lưu trong biến NEXT_PUBLIC_. Chọn model text được
key cấp quyền, hỗ trợ Chat Completions và SSE streaming. Ưu tiên model không
suy luận dài vì bộ lọc chủ đề chỉ yêu cầu ít token. Tài liệu:
https://shopdonk.com/docs/openai-format

## 3. Build lại cả backend và frontend

Đảm bảo Docker Desktop đã chạy. Từ thư mục gốc:

```powershell
docker compose config --quiet
docker compose up -d --build --force-recreate
docker compose ps
```

Bước này phải build frontend do bổ sung route API; không cần --no-cache nếu
Docker nhận ra file thay đổi. Nếu cần kiểm tra lỗi:

```powershell
docker compose logs --tail=100 backend frontend
```

## 4. Kiểm tra

```powershell
Invoke-RestMethod http://localhost:8000/models | ConvertTo-Json -Depth 5
Invoke-RestMethod http://localhost:3000/api/models | ConvertTo-Json -Depth 5
```

Cả hai cần có provider id=shopdonk và default=shopdonk, ready=true (đã có cấu hình,
chưa xác thực key). Nếu ready=false thì xem lại .env và chạy lại compose. Nếu
proxy không có danh sách, kiểm tra container frontend và route mới.

Kiểm tra backend không in API key:

```powershell
docker compose exec backend python -c "from app.services import llm; print(llm.PROVIDER, llm.SHOPDONK_MODEL, llm.shopdonk_ready())"
```

Gọi API thật (có thể phát sinh phí token, chỉ dữ liệu giả lập):

```powershell
docker compose exec backend python -c "from app.services.llm import chat; print(chat([{'role':'user','content':'Tra loi mot tu: OK'}], provider='shopdonk'))"
```

Mở http://localhost:3000 và Ctrl+F5. Chọn ShopDonk từ menu; thử câu hỏi y tế giả lập,
chờ /ready (http://localhost:8000/ready) trở thành HTTP 200 nếu NER/embedding đang nạp.

## 5. Lưu ý

- Ollama và Gemini vẫn được duy trì. Nếu chỉ sử dụng ShopDonk mặc định thì không
  cần chạy Ollama; Qwen local chỉ trả lời được nếu Ollama đang chạy và có model.
- Bộ lọc cục bộ, NER, ChromaDB và các nhánh trả lời an toàn vẫn giữ nguyên. Khi
  cần LLM phân loại chủ đề, dùng provider được chọn (tránh chọn Qwen nhưng vẫn gửi
  câu hỏi sang ShopDonk). Không gửi thông tin định danh bệnh nhân thật đến API.
- Lỗi 401: kiểm tra key. 403: quyền model. 404: URL hoặc Model ID. 429: giới hạn.
  Model trả rỗng có thể do model không phù hợp hoặc token suy luận chiếm ngân sách.
- Nếu API trả lời chuỗi bình thường nhưng chatbot y tế chưa trả lời, hãy kiểm tra
  /ready, dữ liệu runtime và log. Không bỏ qua bộ lọc y tế để thử.
- Bản cập nhật không chứa key thật và không tự thay đổi .env.

## 6. Phạm vi kiểm thử

- Python: 10 kiểm thử giả lập FastAPI, provider, missing key, routing, SSE, lỗi giữa
  stream và vùng phân loại chủ đề.
- Node: 3 kiểm thử route proxy /api/models bằng fetch/NextResponse giả lập.
- Cú pháp Python: compileall. Docker Compose: đọc YAML/kiểm tra biến.
- Chưa build Docker/Next.js thực tế và chưa gọi API ShopDonk thật, vì môi trường
  kiểm thử không có Docker, node_modules và key. Cần chạy bước 3–4 trên máy bạn.

Chạy lại riêng các test sau khi cài thư viện Python/Node:
```powershell
python -m unittest discover -s tests/shopdonk -v
node --test tests/shopdonk/models-proxy.test.mjs
```

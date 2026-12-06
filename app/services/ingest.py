"""NẠP CŨ — KHÔNG DÙNG NỮA (deprecated).

Script này là bản nạp đầu tiên: đọc mọi file `.txt`/`.md` trong `data/raw/`,
tự tách đoạn rồi **xoá collection `medical_kb` trước khi nhúng lại**. Nếu
collection đó đang là bản pipeline đọc (hoặc bị trỏ tới bởi `KB_COLLECTION`),
chạy script là mất KB đang phục vụ cho tới khi nhúng xong (hàng chục phút).

Thay bằng quy trình có staging, kiểm tra và rollback:

    .venv/bin/python app/services/ingest_kb.py \\
        --kb data/processed/kb_merged_v3.jsonl --collection medical_kb_v3
    .venv/bin/python app/services/ingest_kb.py --status
    .venv/bin/python app/services/ingest_kb.py --rollback

Script vẫn được giữ để tham khảo (nó xử lý định dạng .txt/.md thô mà
`ingest_kb.py` không nhận), nhưng sẽ từ chối chạy nếu không có `--force-legacy`,
và luôn từ chối khi collection đích đang là collection runtime.
"""

import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.services import kb_store  # noqa: E402

DATA_DIR = Path("data/raw")
DB_DIR = "app/db/chroma_db"
COLLECTION = "medical_kb"
EMBED_MODEL = "intfloat/multilingual-e5-small"
CHUNK_SIZE = 800   # số ký tự tối đa mỗi đoạn
OVERLAP = 100      # chỉ dùng khi một đoạn văn dài hơn CHUNK_SIZE

LEGACY_WARNING = (
    "CẢNH BÁO: ingest.py là script NẠP CŨ đã ngừng dùng.\n"
    "Nó XOÁ toàn bộ collection đích trước khi nhúng lại, không có staging và\n"
    "không rollback được. Dùng app/services/ingest_kb.py thay thế.\n"
    "Nếu thật sự cần chạy bản cũ, thêm --force-legacy."
)


def split_text(text, size=CHUNK_SIZE, overlap=OVERLAP):
    """Gộp các đoạn văn liền kề cho đến khi gần đủ size."""
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks, current = [], ""
    for p in paragraphs:
        if len(current) + len(p) + 2 <= size:
            current = f"{current}\n\n{p}" if current else p
        else:
            if current:
                chunks.append(current)
            while len(p) > size:
                chunks.append(p[:size])
                p = p[size - overlap:]
            current = p
    if current:
        chunks.append(current)
    return chunks


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--force-legacy" not in argv:
        print(LEGACY_WARNING)
        return 2
    if kb_store.is_active_name(COLLECTION):
        print(
            f"DỪNG: '{COLLECTION}' đang là collection runtime "
            f"(KB_COLLECTION hoặc con trỏ active). Script cũ sẽ xoá nó trước khi "
            f"nhúng lại. Đổi tên collection trong script hoặc dùng ingest_kb.py."
        )
        return 3

    files = sorted(list(DATA_DIR.glob("*.txt")) + list(DATA_DIR.glob("*.md")))
    if not files:
        print("Không tìm thấy file .txt hoặc .md trong thư mục data/")
        return 1

    documents, ids, metadatas = [], [], []
    for f in files:
        chunks = split_text(f.read_text(encoding="utf-8"))
        for i, chunk in enumerate(chunks):
            documents.append(chunk)
            ids.append(f"{f.stem}-{i}")
            metadatas.append({"source": f.name, "chunk": i})
        print(f"{f.name}: {len(chunks)} đoạn")

    # Import nặng đặt trong main() để kiểm tra guard không phải nạp torch.
    import chromadb
    from sentence_transformers import SentenceTransformer

    print("Đang nạp model embedding (lần đầu sẽ tải về khoảng 470 MB)...")
    model = SentenceTransformer(EMBED_MODEL)
    # model e5 yêu cầu tiền tố "passage: " cho tài liệu
    embeddings = model.encode(
        [f"passage: {d}" for d in documents],
        normalize_embeddings=True,
        show_progress_bar=True,
    ).tolist()

    client = chromadb.PersistentClient(path=DB_DIR)
    # xoá collection cũ để chạy lại ingest không bị trùng (đã chặn ở trên nếu
    # collection này đang được pipeline dùng)
    try:
        client.delete_collection(COLLECTION)
    except Exception:
        pass
    collection = client.create_collection(
        COLLECTION, metadata={"hnsw:space": "cosine"}
    )
    collection.add(
        ids=ids,
        documents=documents,
        embeddings=embeddings,
        metadatas=metadatas,
    )
    print(f"Xong. Đã lưu {collection.count()} đoạn vào {DB_DIR}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

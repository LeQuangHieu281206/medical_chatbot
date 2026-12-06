"""NẠP CŨ — KHÔNG DÙNG NỮA (deprecated).

Nạp KB đã tách chunk (`data/processed/kb_chunked.jsonl`) vào collection
`medical_kb_v2`. Đây là bước thử nghiệm để so sánh cách tách chunk; quy trình
chính thức hiện nay là `app/services/ingest_kb.py` (Build → Validate → Activate
→ Rollback, có staging và con trỏ active).

Script vẫn **xoá collection đích trước khi nhúng lại**, nên nếu ai đó đặt
`medical_kb_v2` làm collection runtime thì chạy script sẽ làm mất KB đang chạy.
Vì vậy script từ chối chạy nếu không có `--force-legacy`, và luôn từ chối khi
collection đích đang là collection runtime (KB hoặc bách khoa).

Chạy (chỉ khi thật cần): .venv/bin/python app/services/ingest_kb_v2.py --force-legacy
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.services import kb_store
from app.services.topic_filter import DB_PATH, EMBED_MODEL

SRC = Path("data/processed/kb_chunked.jsonl")
NEW_COLLECTION = "medical_kb_v2"
BATCH = 64

LEGACY_WARNING = (
    "CẢNH BÁO: ingest_kb_v2.py là script NẠP CŨ đã ngừng dùng.\n"
    "Nó XOÁ collection đích trước khi nhúng lại, không có staging và không\n"
    "rollback được. Dùng app/services/ingest_kb.py thay thế.\n"
    "Nếu thật sự cần chạy bản cũ, thêm --force-legacy."
)


def embed_text(r: dict) -> str:
    """Chuỗi đem đi embed: có tiêu đề mục để câu "X là gì" khớp đúng đoạn định nghĩa."""
    head = f"{r['question']}"
    if r.get("section"):
        head += f" — {r['section'][:60]}"
    return f"passage: {head}\n{r['text']}"


def doc_text(r: dict) -> str:
    """Chuỗi hiển thị/đưa vào prompt; giữ dạng 'Hỏi:/Đáp:' để pipeline._qa_text cắt được."""
    return f"Hỏi: {r['question']}\nĐáp: {r['text']}"


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--force-legacy" not in argv:
        print(LEGACY_WARNING)
        return 2
    if kb_store.is_active_name(NEW_COLLECTION):
        print(
            f"DỪNG: '{NEW_COLLECTION}' đang là collection runtime "
            f"(KB_COLLECTION hoặc con trỏ active). Script cũ sẽ xoá nó trước khi "
            f"nhúng lại. Dùng ingest_kb.py --rollback hoặc đổi tên collection."
        )
        return 3

    # Import nặng đặt trong main() để kiểm tra guard không phải nạp torch.
    import chromadb
    from sentence_transformers import SentenceTransformer
    from tqdm import tqdm

    rows = [json.loads(l) for l in SRC.open(encoding="utf-8") if l.strip()]
    print(f"Đọc {len(rows)} chunk từ {SRC}")
    if not rows:
        print("File rỗng, dừng.")
        return 1

    model = SentenceTransformer(EMBED_MODEL)
    model.max_seq_length = 512

    client = chromadb.PersistentClient(path=DB_PATH)
    try:
        client.delete_collection(NEW_COLLECTION)
        print(f"Đã xoá collection cũ {NEW_COLLECTION} (nếu có)")
    except Exception:
        pass
    col = client.create_collection(NEW_COLLECTION, metadata={"hnsw:space": "cosine"})

    t0 = time.perf_counter()
    for i in tqdm(range(0, len(rows), BATCH), desc="Nạp medical_kb_v2"):
        batch = rows[i:i + BATCH]
        embs = model.encode([embed_text(r) for r in batch], batch_size=BATCH,
                            normalize_embeddings=True, show_progress_bar=False).tolist()
        col.add(
            ids=[f"kb2_{r['parent_id']}_{j}" for j, r in enumerate(batch)],
            embeddings=embs,
            documents=[doc_text(r) for r in batch],
            metadatas=[{
                "source": r["source"],
                "question": r["question"],
                "link": r.get("link", ""),
                "section": r.get("section", "") or "",
                "parent_id": int(r["parent_id"]),
            } for r in batch],
        )
    elapsed = time.perf_counter() - t0
    print(f"\n{ NEW_COLLECTION }: {col.count()} document | {elapsed:.0f}s "
          f"({len(rows) / elapsed:.1f} chunk/s)")

    old = client.get_collection("medical_kb")
    print(f"medical_kb (cũ, không đổi): {old.count()} document")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

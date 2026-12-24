"""Nạp kho bách khoa ViMedAQA (bài viết y khoa) vào ChromaDB.

Ghi vào **cùng collection mà pipeline đọc** (`kb_store` quyết định, mặc định
`medical_kb_vimedaqa`), không tự ghép tên bằng hậu tố. Trước đây script tạo
`f"{COLLECTION}_vimedaqa"` nên khi `KB_COLLECTION=medical_kb_v3` thì dữ liệu nạp
vào `medical_kb_v3_vimedaqa` còn pipeline đọc `medical_kb_vimedaqa` — nạp xong
không thấy gì.

Dùng lại đúng quy trình Build → Validate → Activate của `ingest_kb.py`: tạo
collection staging, kiểm tra, rồi mới ghi con trỏ `app/db/active_ency.json`.
Collection cũ không bị xoá.

Chạy:
    .venv/bin/python app/services/ingest_vimedaqa.py            # build + activate
    .venv/bin/python app/services/ingest_vimedaqa.py --limit 2000
    .venv/bin/python app/services/ingest_vimedaqa.py --no-activate
"""
import argparse
import hashlib
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tqdm import tqdm  # noqa: E402

from app.services import ingest_kb, kb_store  # noqa: E402

BATCH = 128
TOPIC = {"0": "body-part", "1": "disease", "2": "drug", "3": "medicine"}
PROBE_QUESTIONS = ["Khi nào cần đi khám khi bị cúm?",
                   "Bệnh cúm là gì?", "Paracetamol là thuốc gì?"]


def load_rows(limit: int | None = None, log=print) -> tuple[list[dict], int]:
    """Tải ViMedAQA, khử trùng lặp theo (url, context); giữ nguyên như bản cũ."""
    from datasets import load_dataset

    log("Đang tải bộ dữ liệu (cấu hình all)...")
    ds = load_dataset("tmnam20/ViMedAQA", "all")
    seen, rows, skipped = set(), [], 0
    for split in ds:
        for r in ds[split]:
            ctx = (r["context"] or "").strip()
            if len(ctx) < 40:
                continue
            key = (r["article_url"], ctx)
            if key in seen:
                continue
            title = (r["title"] or "").strip()
            keyword = (r["keyword"] or "").strip()
            if not (title or keyword):
                # Không có tiêu đề/từ khoá thì metadata question rỗng: không nạp.
                skipped += 1
                continue
            seen.add(key)
            rows.append({
                "id": "vm_" + hashlib.sha1(
                    f"{r['article_url']}|{ctx}".encode("utf-8")).hexdigest()[:16],
                "title": title,
                "keyword": keyword,
                "context": ctx,
                "url": r["article_url"] or "",
                "topic": TOPIC.get(str(r["topic"]), "unknown"),
            })
    log(f"Đoạn văn duy nhất sau khi khử trùng lặp: {len(rows)} "
        f"(bỏ {skipped} đoạn thiếu tiêu đề và từ khoá)")
    if limit:
        rows = rows[:limit]
        log(f"Chế độ chạy thử: chỉ nạp {len(rows)} đoạn")
    return rows, skipped


def _embed_text(row: dict) -> str:
    return f"passage: {row['keyword']} - {row['title']}\n{row['context']}"


def _document(row: dict) -> str:
    return f"{row['keyword']} - {row['title']}\n{row['context']}"


def _metadata(row: dict) -> dict:
    return {"source": "ViMedAQA", "question": row["title"] or row["keyword"],
            "link": row["url"], "topic": row["topic"], "keyword": row["keyword"]}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Nạp kho bách khoa ViMedAQA")
    parser.add_argument("--limit", type=int, default=None,
                        help="chỉ nạp N đoạn đầu (chạy thử)")
    parser.add_argument("--batch", type=int, default=BATCH)
    parser.add_argument("--db", default=kb_store.DB_PATH)
    parser.add_argument("--no-activate", action="store_true",
                        help="chỉ build + kiểm tra, không đổi collection đang dùng")
    args = parser.parse_args(argv)

    import chromadb

    rows, _ = load_rows(args.limit)
    if not rows:
        print(f"LỖI: không có đoạn nào để nạp", file=sys.stderr)
        return 1

    base = kb_store.active_base("ency")
    client = chromadb.PersistentClient(path=args.db)
    with ingest_kb.ingestion_lock():
        embedder = ingest_kb.load_embedder()
        name = ingest_kb.unique_build_name(client, base)
        print(f"Staging   : '{name}' (collection đang chạy không bị chạm tới)")
        started = time.perf_counter()
        written = ingest_kb.build(
            client, embedder, rows, name, batch=args.batch, id_of=lambda i, r: r["id"],
            embed_text=_embed_text, document=_document, metadata=_metadata)
        elapsed = time.perf_counter() - started
        rate = written / elapsed if elapsed else 0
        print(f"Đã ghi    : {written} đoạn trong {elapsed:.0f}s ({rate:.1f} đoạn/giây)")

        problems = ingest_kb.validate(client, name, embedder, expected=written)
        if problems:
            print(f"KIỂM TRA KHÔNG ĐẠT ({len(problems)} lỗi) — không activate:")
            for problem in problems:
                print(f"  - {problem}")
            print(f"Collection staging '{name}' được giữ lại; kho bách khoa đang "
                  f"chạy vẫn nguyên vẹn.")
            return 1

        for question in PROBE_QUESTIONS:
            vector = embedder.encode(
                [f"query: {question}"], normalize_embeddings=True).tolist()
            res = client.get_collection(name).query(
                query_embeddings=vector, n_results=3,
                include=["metadatas", "distances"])
            print("\nHỏi:", question)
            for meta, dist in zip(res["metadatas"][0], res["distances"][0]):
                print(f"  d={dist:.3f} | {meta['topic']:9s} | {meta['question'][:70]}")

        if args.no_activate:
            print(f"Đã build và kiểm tra xong '{name}'; chưa đổi collection đang dùng.")
            return 0

        ingest_kb.activate("ency", name, {
            "rows": written,
            "source": "tmnam20/ViMedAQA",
            "embed_model": kb_store.EMBED_MODEL,
            "dimension": embedder.get_sentence_embedding_dimension(),
        })
    return 0


if __name__ == "__main__":
    sys.exit(main())

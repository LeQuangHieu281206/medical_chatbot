"""E2.2-E — Tạo bể ứng viên (pooled relevance) cho benchmark v2.

Với mỗi câu: chạy Dense (thứ tự production, cap 5), Dense+Parent Expansion (cap 5),
Hybrid (cap 5); lấy **hợp** tài liệu, loại trùng theo (link, tiêu đề), giữ lại
tài liệu xuất hiện trong phương pháp nào và ở hạng nào. Không điền relevance.

Ghi (trong reports/evaluation/e2_2/):
    benchmark_v2_pool.jsonl              — toàn bộ tài liệu ứng viên
    benchmark_v2_judgments_template.jsonl — phiếu để người đánh giá điền
    judgments/batch_XX.jsonl             — chia nhỏ để duyệt dần
    benchmark_v2_pool_meta.json          — thống kê pool

Chạy:
    .venv/bin/python reports/evaluation/e2_2/tools/build_relevance_pool.py
"""
from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "reports/evaluation/e2_2/tools"))

OUT = ROOT / "reports/evaluation/e2_2"
METHOD_FIELD = {"A_dense5": "dense", "B_expand5": "expansion", "C_hybrid5": "hybrid"}
PREVIEW = 600
BATCHES = 6


def doc_id_of(key: tuple) -> str:
    return "doc_" + hashlib.sha1(("|".join(key)).encode("utf-8")).hexdigest()[:16]


def main() -> int:
    from app.services import kb_store, pipeline
    from app.services.topic_filter import clear_query_cache, encode_query
    from retrieval_methods import METHODS, doc_key

    bench = [json.loads(l) for l in
             (OUT / "benchmark_v2.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    bot = pipeline.MedicalChatbot()
    print(f"{len(bench)} câu | KB={bot.collection.name} ({bot.collection.count()}) | "
          f"ENCY={bot.encyc.name if bot.encyc else '-'} | embed={kb_store.EMBED_MODEL}", flush=True)

    rows = []
    per_query = {}
    for n, item in enumerate(bench, 1):
        docs = {}
        for method, fn in METHODS.items():
            clear_query_cache()
            emb = [encode_query(bot.embedder, item["query"])]
            for rank, d in enumerate(fn(bot, item["query"], emb), 1):
                key = doc_key(d)
                if not key[0] and not key[1]:
                    continue
                entry = docs.setdefault(key, {
                    "doc_id": doc_id_of(key),
                    "link": key[0],
                    "title": (d.get("question") or "").strip()[:200],
                    "source": d.get("source") or "",
                    "distance": round(float(d.get("distance") or 0.0), 5),
                    "text": d.get("text") or "",
                    "retrieved_by": [],
                    "rank_dense": None, "rank_expansion": None, "rank_hybrid": None,
                })
                entry["retrieved_by"].append(METHOD_FIELD[method])
                entry[f"rank_{METHOD_FIELD[method]}"] = rank
                if len(d.get("text") or "") > len(entry["text"]):
                    entry["text"] = d.get("text") or ""
        per_query[item["query_id"]] = len(docs)
        for entry in docs.values():
            rows.append({
                "query_id": item["query_id"],
                "query": item["query"],
                "stratum": item["stratum"],
                "tag_topic": item["tag_topic"],
                "candidate_document_id": entry["doc_id"],
                "source_id": entry["link"] or f"{entry['source']}::{entry['title'][:80]}",
                "title": entry["title"],
                "source": entry["source"],
                "text_preview": entry["text"][:PREVIEW],
                "text_chars": len(entry["text"]),
                "retrieved_by": sorted(set(entry["retrieved_by"])),
                "rank_dense": entry["rank_dense"],
                "rank_expansion": entry["rank_expansion"],
                "rank_hybrid": entry["rank_hybrid"],
                "relevance": None,
                "review_status": "needs_review",
                "review_note": "",
            })
        if n % 25 == 0:
            print(f"  {n}/{len(bench)}", flush=True)

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "benchmark_v2_pool.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")

    template = [{
        "query_id": r["query_id"],
        "candidate_document_id": r["candidate_document_id"],
        "title": r["title"],
        "text_preview": r["text_preview"],
        "retrieved_by": r["retrieved_by"],
        "rank_dense": r["rank_dense"],
        "rank_expansion": r["rank_expansion"],
        "rank_hybrid": r["rank_hybrid"],
        "relevance": None,
        "review_status": "needs_review",
        "review_note": "",
    } for r in rows]
    (OUT / "benchmark_v2_judgments_template.jsonl").write_text(
        "".join(json.dumps(t, ensure_ascii=False) + "\n" for t in template), encoding="utf-8")

    jdir = OUT / "judgments"
    jdir.mkdir(exist_ok=True)
    per_batch = max(1, (len(template) + BATCHES - 1) // BATCHES)
    files = []
    for i in range(0, len(template), per_batch):
        b = i // per_batch + 1
        p = jdir / f"batch_{b:02d}.jsonl"
        p.write_text("".join(json.dumps(t, ensure_ascii=False) + "\n"
                             for t in template[i:i + per_batch]), encoding="utf-8")
        files.append({"file": str(p.relative_to(ROOT)), "rows": len(template[i:i + per_batch])})

    sizes = list(per_query.values())
    meta = {
        "benchmark": "benchmark_v2",
        "queries": len(bench),
        "pool_rows": len(rows),
        "docs_per_query": {
            "min": min(sizes), "max": max(sizes),
            "mean": sum(sizes) / len(sizes),
            "median": sorted(sizes)[len(sizes) // 2],
        },
        "retrieved_by_counts": dict(Counter("+".join(r["retrieved_by"]) for r in rows)),
        "batches": files,
        "instructions": {
            "scale": {"0": "không liên quan/không hỗ trợ trả lời",
                      "1": "liên quan một phần, thông tin bổ trợ",
                      "2": "liên quan trực tiếp, có thể dùng để trả lời"},
            "extra_status": ["needs_review", "insufficient_context", "conflicting_content"],
            "rule": "đọc text_preview (và tài liệu gốc nếu cần), không chấm theo "
                    "tiêu đề/URL, không coi cùng chủ đề là đủ để cho điểm 2",
            "where_to_fill": "relevance + review_status + review_note trong batch_XX.jsonl",
        },
        "generated_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
    }
    (OUT / "benchmark_v2_pool_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"pool: {len(rows)} dòng cho {len(bench)} câu "
          f"(min {min(sizes)}, max {max(sizes)}, trung bình {sum(sizes)/len(sizes):.1f})")
    print("số tài liệu mỗi câu theo nguồn phương pháp:",
          dict(Counter("+".join(r["retrieved_by"]) for r in rows)))
    print(f"đã ghi pool + template + {len(files)} batch trong {jdir.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""E2 — Mẫu kiểm tra tay nhãn relevance (đọc nội dung, không dùng LLM).

Với mỗi câu được chọn, in câu hỏi benchmark, câu hỏi KB cùng link nguồn (chọn bản
giống nhất), và 240 ký tự đầu đáp án KB để người đọc tự đánh giá. Kết quả đọc tay
được ghi vào reports/evaluation/benchmark_v1_manual.jsonl (cột verdict do người
đọc điền; script này chỉ in ra màn hình, KHÔNG tự gán nhãn).

Chạy:
    .venv/bin/python reports/evaluation/tools/e2_manual_check.py --n 12
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from app.services.data_quality import norm, shingles  # noqa: E402

OUT = ROOT / "reports/evaluation"
BENCH = OUT / "benchmark_v1.jsonl"


def jaccard(a: str, b: str) -> float:
    sa, sb = shingles(a), shingles(b)
    return len(sa & sb) / len(sa | sb) if sa and sb else 0.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=12)
    args = ap.parse_args()

    import chromadb
    from app.services import kb_store

    bench = [json.loads(l) for l in BENCH.read_text(encoding="utf-8").splitlines() if l.strip()]
    client = chromadb.PersistentClient(path=kb_store.DB_PATH)
    col = client.get_collection(kb_store.active_name("kb"))

    step = max(1, len(bench) // args.n)
    sample = bench[::step][:args.n]
    for b in sample:
        link = b["relevant_links"][0]
        got = col.get(where={"link": link}, include=["documents", "metadatas"])
        docs = got.get("documents") or []
        metas = got.get("metadatas") or []
        best = max(range(len(docs)), key=lambda i: jaccard(b["query"], metas[i].get("question", "")))
        meta = metas[best]
        print(f"\n=== {b['query_id']} [{b['category']}] ===")
        print(f"Q : {b['query']}")
        print(f"NG: {link}")
        print(f"KB ({len(docs)} bản ghi cùng link, chọn bản giống nhất, "
              f"J={jaccard(b['query'], meta.get('question', '')):.2f}):")
        print(f"   key: {meta.get('question', '')[:120]}")
        print(f"   ans: {norm(b['reference_answer'])[:0]}{docs[best][:240]}".replace("\n", " "))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

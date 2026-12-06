"""E2 — Chạy benchmark retrieval trên 3 cấu hình (chỉ đọc, không sửa pipeline).

    A  dense            : HYBRID_RETRIEVAL=0, expand=False
    B  dense + expand   : HYBRID_RETRIEVAL=0, expand=True  (parent expansion)
    C  hybrid           : HYBRID_RETRIEVAL=1, expand bị bỏ qua (thiết kế hiện tại)

Chạy (mỗi lần một tiến trình để HYBRID_RETRIEVAL được đọc đúng lúc import):

    .venv/bin/python reports/evaluation/tools/e2_retrieval.py --mode dense   --limit 150
    .venv/bin/python reports/evaluation/tools/e2_retrieval.py --mode hybrid  --limit 150

Kết quả: reports/evaluation/e2_runs_<mode>_<stamp>.jsonl (mỗi dòng một kết quả truy vấn).
Không gọi LLM, không ghi collection.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

OUT = ROOT / "reports/evaluation"


def load_bench() -> list[dict]:
    """Gộp 3 tầng ground truth thành danh sách query (không trùng câu)."""
    import json as _json

    items: list[dict] = []
    seen: set[str] = set()

    # Tầng 2: 50 câu có expected_topic do người viết (khớp tiêu đề tài liệu).
    from _recall_patterns import PATTERNS
    from app.services.data_quality import norm

    ev50 = [_json.loads(l) for l in
            (ROOT / "data/sources/eval_answers_50.jsonl").read_text(encoding="utf-8").splitlines()
            if l.strip()]
    for r in ev50:
        q = r["question"].strip()
        if norm(q) in seen:
            continue
        seen.add(norm(q))
        tier = "H" if r["id"] in PATTERNS else "T"
        items.append({
            "query_id": r["id"],
            "tier": tier,
            "query": q,
            "category": r.get("type", ""),
            "expected_topic": r["expected_topic"],
            "pattern": PATTERNS.get(r["id"], ""),
            "relevant_links": [],
        })

    # Tầng 3: 150 câu từ eval.jsonl, nhãn mức trang (link nguồn).
    bench_path = OUT / "benchmark_v1.jsonl"
    if bench_path.exists():
        for b in (_json.loads(l) for l in bench_path.read_text(encoding="utf-8").splitlines() if l.strip()):
            if norm(b["query"]) in seen:
                continue
            seen.add(norm(b["query"]))
            items.append({
                "query_id": b["query_id"],
                "tier": "P",
                "query": b["query"],
                "category": b.get("category", ""),
                "expected_topic": "",
                "pattern": "",
                "relevant_links": b["relevant_links"],
            })
    return items


def main() -> int:
    mode = ""
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["dense", "hybrid"], required=True)
    ap.add_argument("--limit", type=int, default=150, help="số câu tầng P (tầng H/T luôn đủ)")
    args = ap.parse_args()
    mode = args.mode

    # Cấu hình phải đặt TRƯỚC khi import pipeline (module đọc biến lúc import).
    os.environ["HYBRID_RETRIEVAL"] = "1" if mode == "hybrid" else "0"
    os.environ.setdefault("QUERY_EXPAND", "0")

    from app.services import kb_store, pipeline
    from app.services.topic_filter import clear_query_cache, encode_query

    bench = load_bench()
    p_items = [b for b in bench if b["tier"] == "P"][:args.limit]
    items = [b for b in bench if b["tier"] != "P"] + p_items

    bot = pipeline.MedicalChatbot()
    emb_model = kb_store.EMBED_MODEL
    print(f"mode={mode} | hybrid={pipeline.HYBRID_RETRIEVAL} | queries={len(items)} | "
          f"collection={bot.collection.name} | encyc={bot.encyc.name if bot.encyc else 'None'} | "
          f"embed={emb_model}", flush=True)

    configs = [("A", "dense", False), ("B", "dense_expand", True)] if mode == "dense" \
        else [("C", "hybrid", False)]

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    paths = {key: OUT / f"e2_runs_{mode}_{key}_{stamp}.jsonl" for key, _n, _e in configs}
    handles = {k: p.open("w", encoding="utf-8") for k, p in paths.items()}

    # Cold start: đo riêng lần gọi đầu tiên, không trộn vào phân bố warm.
    cold = []
    for key, _name, expand in configs:
        clear_query_cache()
        t0 = time.perf_counter()
        bot.retrieve("đau đầu kéo dài", [], use_entities=False, expand=expand)
        cold.append({"config": key, "cold_start_s": round(time.perf_counter() - t0, 4)})
    print("cold:", cold, flush=True)

    try:
        for n, item in enumerate(items, 1):
            for key, name, expand in configs:
                # Xoá cache vector giữa các cấu hình để cả ba đều trả chi phí nhúng
                # của chính nó (nếu không, cấu hình chạy sau được hưởng cache).
                clear_query_cache()
                t0 = time.perf_counter()
                encode_query(bot.embedder, item["query"])
                embed_s = time.perf_counter() - t0
                clear_query_cache()
                t0 = time.perf_counter()
                docs = bot.retrieve(item["query"], [], use_entities=False, expand=expand)
                dt = time.perf_counter() - t0
                row = {
                    "config": key,
                    "mode_name": name,
                    "query_id": item["query_id"],
                    "tier": item["tier"],
                    "category": item["category"],
                    "query": item["query"],
                    "expected_topic": item["expected_topic"],
                    "pattern": item["pattern"],
                    "relevant_links": item["relevant_links"],
                    "collection": bot.collection.name,
                    "encyc": bot.encyc.name if bot.encyc else "",
                    "embed_model": emb_model,
                    "hybrid": pipeline.HYBRID_RETRIEVAL,
                    "parent_expansion": bool(expand and not pipeline.HYBRID_RETRIEVAL),
                    "n_docs": len(docs),
                    "n_unique_links": len({d.get("link") for d in docs if d.get("link")}),
                    "latency_s": round(dt, 5),
                    "embed_s": round(embed_s, 5),
                    "retrieval_s": round(max(dt - embed_s, 0.0), 5),
                    "docs": [{
                        "rank": i + 1,
                        "title": (d.get("question") or "")[:200],
                        "link": d.get("link") or "",
                        "source": d.get("source") or "",
                        "distance": round(float(d.get("distance") or 0.0), 5),
                        "chars": len(d.get("text") or ""),
                    } for i, d in enumerate(docs)],
                }
                handles[key].write(json.dumps(row, ensure_ascii=False) + "\n")
            if n % 20 == 0:
                print(f"  {n}/{len(items)}", flush=True)
    finally:
        for h in handles.values():
            h.close()

    for key, p in paths.items():
        lat = [json.loads(l)["latency_s"] for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
        if lat:
            lat_sorted = sorted(lat)
            p95 = lat_sorted[int(0.95 * (len(lat_sorted) - 1))]
            print(f"{key} {p.name}: n={len(lat)} median={statistics.median(lat)*1000:.1f}ms "
                  f"p95={p95*1000:.1f}ms mean={sum(lat)/len(lat)*1000:.1f}ms")
    (OUT / f"e2_runs_meta_{mode}_{stamp}.json").write_text(json.dumps({
        "mode": mode, "configs": [k for k, _n, _e in configs], "queries": len(items),
        "hybrid": pipeline.HYBRID_RETRIEVAL, "cold": cold,
        "collection": bot.collection.name, "encyc": bot.encyc.name if bot.encyc else "",
        "embed_model": emb_model, "files": [str(p.relative_to(ROOT)) for p in paths.values()],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

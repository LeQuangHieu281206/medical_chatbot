"""E2.1 — So sánh Dense / Dense+Expansion / Hybrid khi MỌI phương pháp bị giới hạn
tối đa 5 tài liệu cuối (cùng benchmark H+T, cùng ground truth, cùng collection).

Khác E2 ở đúng một điểm: E2 dùng nguyên quota production (Dense 2+1 = 3 tài liệu,
Hybrid 2+3 = 5 tài liệu) nên Hybrid có lợi thế số lượng. Ở đây cả ba cùng có
tối đa 5 vị trí:

    A. dense5      : gộp pool dense 2 collection (POOL=20 như hybrid), xếp theo
                     khoảng cách cosine, lấy tối đa 5.
    B. expand5     : Parent Expansion của production (`_encyc_docs`) trước, rồi
                     thêm tài liệu QA theo khoảng cách, tối đa 5.
    C. hybrid5     : nguyên `_retrieve_hybrid` của production (dense POOL=20 +
                     BM25 + RRF, quota 2+3), tối đa 5.

Chỉ đọc ChromaDB, không sửa production, không gọi LLM. Script này KHÔNG đổi
`pipeline`/`hybrid`/quota thật.

Chạy:
    .venv/bin/python reports/evaluation/tools/e2_1_equal_quota.py

Ghi: reports/evaluation/e2_1_equal_quota_runs_<stamp>.jsonl (thô)
     reports/retrieval_e2_1_equal_quota.json          (metric + bảng từng câu)
     reports/retrieval_e2_1_equal_quota.md            (báo cáo)
"""
from __future__ import annotations

import json
import math
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "reports/evaluation/tools"))

OUT = ROOT / "reports/evaluation"
LIMIT = 5
METHODS = ("A_dense5", "B_expand5", "C_hybrid5")


def unique_docs(docs: list) -> list:
    """Bỏ tài liệu lặp (cùng link + cùng tiêu đề) giữ bản xuất hiện trước."""
    seen, out = set(), []
    for d in docs:
        key = ((d.get("link") or "").strip().rstrip("/"), (d.get("question") or "").strip())
        if key in seen:
            continue
        seen.add(key)
        out.append(d)
    return out


def dense5(bot, emb, limit=LIMIT) -> list:
    """Dense thuần trên cùng bể ứng viên mà hybrid dùng, xếp theo khoảng cách."""
    from app.services import hybrid, pipeline

    pool = []
    if bot.encyc is not None:
        pool += bot._query(bot.encyc, emb, hybrid.POOL, max_chars=pipeline.MAX_DOC_CHARS)
    pool += bot._query(bot.collection, emb, hybrid.POOL,
                       max_chars=pipeline.MAX_QA_CHARS, is_qa=True)
    pool.sort(key=lambda d: d.get("distance", 1.0))
    return bot._fit_budget(unique_docs(pool)[:limit])


def expand5(bot, emb, limit=LIMIT) -> list:
    """Parent Expansion của production trước, rồi lấp thêm QA theo khoảng cách."""
    from app.services import hybrid, pipeline

    docs = []
    if bot.encyc is not None:
        docs += bot._encyc_docs(emb)          # nguyên logic production
    qa = bot._query(bot.collection, emb, hybrid.POOL,
                    max_chars=pipeline.MAX_QA_CHARS, is_qa=True)
    docs += qa
    return bot._fit_budget(unique_docs(docs)[:limit])


def hybrid5(bot, query: str, emb: list, limit=LIMIT) -> list:
    """Hybrid production (dense POOL + BM25 + RRF, quota 2+3)."""
    return bot._fit_budget(bot._retrieve_hybrid(query, emb)[:limit])


def main() -> int:
    from app.services import kb_store, pipeline
    from app.services.topic_filter import clear_query_cache, encode_query
    from e2_analyze import dcg, gold_links_for, title_matches
    from e2_retrieval import load_bench

    items = [b for b in load_bench() if b["tier"] in ("H", "T")]
    print(f"benchmark H+T: {len(items)} câu "
          f"(H={sum(1 for b in items if b['tier'] == 'H')}, "
          f"T={sum(1 for b in items if b['tier'] == 'T')})", flush=True)

    bot = pipeline.MedicalChatbot()
    info = {
        "kb_collection": bot.collection.name,
        "kb_count": bot.collection.count(),
        "ency_collection": bot.encyc.name if bot.encyc else None,
        "ency_count": bot.encyc.count() if bot.encyc else 0,
        "embed_model": kb_store.EMBED_MODEL,
        "collection_source": kb_store.config_source("kb"),
        "limit": LIMIT,
    }
    print(info, flush=True)

    # Tiêu đề toàn bộ tài liệu 2 collection (dựng tập link vàng cho nDCG, như E2).
    import chromadb
    client = chromadb.PersistentClient(path=kb_store.DB_PATH)
    kb_titles = []
    for name in (bot.collection.name, bot.encyc.name if bot.encyc else None):
        if not name:
            continue
        for m in client.get_collection(name).get(include=["metadatas"])["metadatas"]:
            title = m.get("question", "") or ""
            if m.get("keyword"):
                title = f"{m['keyword']} - {title}"
            kb_titles.append(((m.get("link") or "").strip().rstrip("/"), title))
    gold = gold_links_for({b["query_id"]: b for b in items}, kb_titles)

    # Warm-up: mỗi phương pháp một lần, không tính vào phân bố.
    for _ in range(2):
        for fn in (dense5, expand5):
            clear_query_cache()
            fn(bot, [encode_query(bot.embedder, "đau đầu kéo dài")])
        clear_query_cache()
        hybrid5(bot, "đau đầu kéo dài", [encode_query(bot.embedder, "đau đầu kéo dài")])

    rows = []
    for n, item in enumerate(items, 1):
        for method in METHODS:
            clear_query_cache()
            t0 = time.perf_counter()
            emb = [encode_query(bot.embedder, item["query"])]
            embed_s = time.perf_counter() - t0
            clear_query_cache()
            t0 = time.perf_counter()
            if method == "A_dense5":
                docs = dense5(bot, emb)
            elif method == "B_expand5":
                docs = expand5(bot, emb)
            else:
                docs = hybrid5(bot, item["query"], emb)   # hybrid cần chuỗi gốc cho BM25
            total_s = time.perf_counter() - t0
            rows.append({
                "query_id": item["query_id"],
                "tier": item["tier"],
                "category": item["category"],
                "query": item["query"],
                "expected_topic": item["expected_topic"],
                "pattern": item["pattern"],
                "method": method,
                "n_docs": len(docs),
                "n_unique_links": len({(d.get("link") or "").strip().rstrip("/")
                                       for d in docs if d.get("link")}),
                "embed_s": round(embed_s, 5),
                # total_s KHÔNG gồm encode (vector được đo riêng trước, cache đã xoá),
                # nên đây chính là thời gian truy xuất thuần.
                "retrieval_s": round(total_s, 5),
                "total_s": round(total_s, 5),
                "docs": [{
                    "rank": i + 1,
                    "title": (d.get("question") or "")[:200],
                    "link": d.get("link") or "",
                    "source": d.get("source") or "",
                    "distance": round(float(d.get("distance") or 0.0), 5),
                    "chars": len(d.get("text") or ""),
                } for i, d in enumerate(docs)],
            })
        if n % 10 == 0:
            print(f"  {n}/{len(items)}", flush=True)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    raw = OUT / f"e2_1_equal_quota_runs_{stamp}.jsonl"
    with raw.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    # ---------- metric ----------
    def relevance(row: dict, doc: dict) -> bool:
        links = {(l or "").strip().rstrip("/") for l in gold.get(row["query_id"], set())}
        if doc["link"].strip().rstrip("/") in links and doc["link"]:
            return True
        return title_matches(row["tier"], row, doc["title"])

    def metrics(sub: list) -> dict:
        out = {}
        rr, nd = [], []
        hits = {1: [], 3: [], 5: []}
        for r in sub:
            rels = [1 if relevance(r, d) else 0 for d in r["docs"]]
            for k in hits:
                hits[k].append(1.0 if any(rels[:k]) else 0.0)
            first = next((i + 1 for i, x in enumerate(rels) if x), 0)
            rr.append(1.0 / first if first else 0.0)
            ideal = [1] * min(max(len(gold.get(r["query_id"], set())), 1), 5)
            nd.append(dcg(rels[:5]) / dcg(ideal) if dcg(ideal) else 0.0)
        n = len(sub) or 1
        for k, vals in hits.items():
            out[f"hit@{k}"] = sum(vals) / n
        out["mrr"] = sum(rr) / n
        out["ndcg@5"] = sum(nd) / n
        out["n"] = len(sub)
        out["docs_mean"] = sum(r["n_docs"] for r in sub) / n
        out["links_mean"] = sum(r["n_unique_links"] for r in sub) / n
        return out

    by_method: dict[str, list] = {m: [] for m in METHODS}
    for r in rows:
        by_method[r["method"]].append(r)

    result = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "env": info,
        "benchmark": {
            "name": "H+T (50 câu)",
            "size": len(items),
            "tier_H": sum(1 for b in items if b["tier"] == "H"),
            "tier_T": sum(1 for b in items if b["tier"] == "T"),
            "relevance_rule": "H: regex bệnh đúng trên tiêu đề; T: >=80% từ khoá "
                              "nội dung của expected_topic trong tiêu đề; khớp link vàng "
                              "cũng tính là liên quan",
        },
        "methods": {
            "A_dense5": "dense POOL=20/collection, xếp theo khoảng cách, cap 5",
            "B_expand5": "parent expansion production (_encyc_docs) + QA theo khoảng cách, cap 5",
            "C_hybrid5": "hybrid production (dense POOL=20 + BM25 + RRF, quota 2+3), cap 5",
        },
        "overall": {m: metrics(v) for m, v in by_method.items()},
        "tier_H": {m: metrics([r for r in v if r["tier"] == "H"]) for m, v in by_method.items()},
        "tier_T": {m: metrics([r for r in v if r["tier"] == "T"]) for m, v in by_method.items()},
        "latency_ms": {},
        "per_query": [],
        "differences": [],
    }

    for m, v in by_method.items():
        ret = sorted(r["retrieval_s"] for r in v)
        emb = sorted(r["embed_s"] for r in v)
        result["latency_ms"][m] = {
            "retrieval_median": statistics.median(ret) * 1000,
            "retrieval_p95": ret[int(0.95 * (len(ret) - 1))] * 1000,
            "retrieval_mean": sum(ret) / len(ret) * 1000,
            "embed_median": statistics.median(emb) * 1000,
            "embed_p95": emb[int(0.95 * (len(emb) - 1))] * 1000,
            "total_median": (statistics.median(ret) + statistics.median(emb)) * 1000,
        }

    # Bảng từng câu + danh sách ca khác biệt (chỉ số hạng, không nội dung y tế).
    per_q = {}
    for r in rows:
        rels = [i + 1 for i, d in enumerate(r["docs"]) if relevance(r, d)]
        per_q.setdefault(r["query_id"], {
            "query_id": r["query_id"], "tier": r["tier"], "category": r["category"],
            "expected_topic": r["expected_topic"],
        })[r["method"]] = {
            "n_docs": r["n_docs"],
            "first_relevant_rank": rels[0] if rels else None,
            "relevant_in_top5": len(rels),
        }
    for qid, entry in sorted(per_q.items()):
        entry["hit"] = {m: bool(entry.get(m, {}).get("first_relevant_rank")) for m in METHODS}
        result["per_query"].append(entry)
    for e in result["per_query"]:
        a, b, c = e["hit"]["A_dense5"], e["hit"]["B_expand5"], e["hit"]["C_hybrid5"]
        if len({a, b, c}) > 1:
            result["differences"].append({
                "query_id": e["query_id"], "tier": e["tier"],
                "expected_topic": e["expected_topic"],
                "hit": {"dense": a, "expand": b, "hybrid": c},
                "rank": {m: e.get(m, {}).get("first_relevant_rank") for m in METHODS},
            })

    # Ca chỉ một phương pháp tìm đúng
    result["unique_wins"] = {
        "only_dense": [e["query_id"] for e in result["per_query"]
                       if e["hit"]["A_dense5"] and not e["hit"]["B_expand5"] and not e["hit"]["C_hybrid5"]],
        "only_expand": [e["query_id"] for e in result["per_query"]
                        if e["hit"]["B_expand5"] and not e["hit"]["A_dense5"] and not e["hit"]["C_hybrid5"]],
        "only_hybrid": [e["query_id"] for e in result["per_query"]
                        if e["hit"]["C_hybrid5"] and not e["hit"]["A_dense5"] and not e["hit"]["B_expand5"]],
        "dense_but_not_hybrid": [e["query_id"] for e in result["per_query"]
                                 if e["hit"]["A_dense5"] and not e["hit"]["C_hybrid5"]],
        "hybrid_but_not_dense": [e["query_id"] for e in result["per_query"]
                                 if e["hit"]["C_hybrid5"] and not e["hit"]["A_dense5"]],
    }
    cats: dict[str, list] = {}
    for e in result["per_query"]:
        cats.setdefault(e["category"], []).append(e)
    result["by_category"] = {
        c: {"n": len(es),
            **{m: sum(1 for e in es if e["hit"][m]) for m in METHODS}}
        for c, es in sorted(cats.items())
    }

    (ROOT / "reports/retrieval_e2_1_equal_quota.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nđã ghi reports/retrieval_e2_1_equal_quota.json và {raw.name}")
    for m in METHODS:
        o = result["overall"][m]
        lat = result["latency_ms"][m]
        print(f"{m}: hit@1={o['hit@1']:.3f} hit@3={o['hit@3']:.3f} hit@5={o['hit@5']:.3f} "
              f"mrr={o['mrr']:.3f} ndcg@5={o['ndcg@5']:.3f} docs={o['docs_mean']:.2f} "
              f"| retrieval={lat['retrieval_median']:.1f}ms embed={lat['embed_median']:.1f}ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

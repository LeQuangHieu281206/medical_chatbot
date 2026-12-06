"""E2.2-B — Vì sao Hit@1 của Dense đổi khi tăng số tài liệu (E2 → E2.1)?

Hai cơ chế khác nhau, phải tách rõ:

1. **Cùng pool, chỉ đổi K đầu ra** (prefix test): lấy pool dense cố định
   (POOL=20 mỗi collection, gộp theo khoảng cách) rồi cắt top K. Với cách này
   top-1 của K=1 phải trùng top-1 của K=5, và top-3 của K=3 phải là 3 kết quả
   đầu của K=5. Nếu không, đó là lỗi ranking.
2. **Đổi K làm đổi luôn pool** (như production: `_query(col, emb, n=K)` và thứ tự
   bách khoa trước, hỏi đáp sau): top-1 có thể đổi vì tập ứng viên khác đi.

Script đo cả hai, cộng thêm so sánh "thứ tự production (encyc trước)" với
"gộp theo khoảng cách" để giải thích chênh lệch Hit@1 0,240 → 0,180.

Chạy:
    .venv/bin/python reports/evaluation/e2_2/tools/analyze_dense_stability.py
Ghi: reports/evaluation/e2_2/dense_k_stability.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "reports/evaluation/tools"))

OUT = ROOT / "reports/evaluation/e2_2"
KS = (1, 3, 5, 10)


def doc_key(d: dict) -> tuple:
    return ((d.get("link") or "").strip().rstrip("/"), (d.get("question") or "")[:120])


def main() -> int:
    from app.services import hybrid, pipeline
    from app.services.topic_filter import clear_query_cache, encode_query
    from e2_analyze import dcg, gold_links_for, title_matches
    from e2_retrieval import load_bench

    import chromadb
    from app.services import kb_store

    items = [b for b in load_bench() if b["tier"] in ("H", "T")]
    bot = pipeline.MedicalChatbot()
    client = chromadb.PersistentClient(path=kb_store.DB_PATH)
    kb_titles = []
    for name in (bot.collection.name, bot.encyc.name):
        for m in client.get_collection(name).get(include=["metadatas"])["metadatas"]:
            t = m.get("question", "") or ""
            if m.get("keyword"):
                t = f"{m['keyword']} - {t}"
            kb_titles.append(((m.get("link") or "").strip().rstrip("/"), t))
    gold = gold_links_for({b["query_id"]: b for b in items}, kb_titles)

    def relevant(item, doc) -> bool:
        link = (doc.get("link") or "").strip().rstrip("/")
        if link and link in gold.get(item["query_id"], set()):
            return True
        return title_matches(item["tier"], item, doc.get("question") or "")

    def score(ranked: dict) -> dict:
        out = {}
        for k in KS:
            n = hits = 0
            rr = nd = 0.0
            for item in items:
                docs = ranked[item["query_id"]][:k]
                rels = [1 if relevant(item, d) else 0 for d in docs]
                n += 1
                hits += bool(any(rels))
                first = next((i + 1 for i, x in enumerate(rels) if x), 0)
                rr += 1 / first if first else 0.0
                ideal = [1] * min(max(len(gold.get(item["query_id"], set())), 1), k)
                nd += dcg(rels) / dcg(ideal) if dcg(ideal) else 0.0
            out[f"hit@{k}"] = hits / n
            out[f"mrr@{k}"] = rr / n
            out[f"ndcg@{k}"] = nd / n
        return out

    def pool_merged(item) -> list:
        """Pool dense cố định: 20 mỗi collection, gộp theo khoảng cách."""
        clear_query_cache()
        emb = [encode_query(bot.embedder, item["query"])]
        pool = bot._query(bot.encyc, emb, hybrid.POOL, max_chars=pipeline.MAX_DOC_CHARS)
        pool += bot._query(bot.collection, emb, hybrid.POOL,
                           max_chars=pipeline.MAX_QA_CHARS, is_qa=True)
        pool.sort(key=lambda d: d.get("distance", 1.0))
        return pool

    def production_order(item, k: int) -> list:
        """Như production: hỏi bách khoa trước, hỏi đáp sau, mỗi bên n=k."""
        clear_query_cache()
        emb = [encode_query(bot.embedder, item["query"])]
        docs = bot._query(bot.encyc, emb, k, max_chars=pipeline.MAX_DOC_CHARS)
        docs += bot._query(bot.collection, emb, k,
                           max_chars=pipeline.MAX_QA_CHARS, is_qa=True)
        return docs

    merged = {item["query_id"]: pool_merged(item) for item in items}
    prod = {k: {item["query_id"]: production_order(item, k) for item in items} for k in KS}

    # 1) Prefix property trên cùng pool
    prefix = {"top1_equal_k1_k5": 0, "top3_equal_k3_k5": 0, "top5_equal_k5_k10": 0}
    changes = []
    for item in items:
        qid = item["query_id"]
        pool = merged[qid]
        if not pool:
            continue
        t1 = doc_key(pool[0])
        if t1 == doc_key(pool[:5][0]):
            prefix["top1_equal_k1_k5"] += 1
        if [doc_key(d) for d in pool[:3]] == [doc_key(d) for d in pool[:5][:3]]:
            prefix["top3_equal_k3_k5"] += 1
        if [doc_key(d) for d in pool[:5]] == [doc_key(d) for d in pool[:10][:5]]:
            prefix["top5_equal_k5_k10"] += 1
        if not pool[:1] or len(pool) < 5:
            changes.append({"query_id": qid, "note": "pool ngắn", "len": len(pool)})

    merged_rank = {q: v for q, v in merged.items()}

    # 2) Đổi K làm đổi pool (production)
    prod_diff = []
    for item in items:
        qid = item["query_id"]
        tops = {}
        for k in KS:
            docs = prod[k][qid]
            tops[k] = doc_key(docs[0]) if docs else None
        if len({v for v in tops.values()}) > 1:
            prod_diff.append({
                "query_id": qid,
                "top1_by_k": {str(k): ({"link": t[0], "title": t[1]} if t else None)
                              for k, t in tops.items()},
            })

    # 3) Production-order top1 vs merged-order top1 (giải thích E2 → E2.1)
    order_diff = []
    for item in items:
        qid = item["query_id"]
        a = prod[3][qid][0] if prod[3][qid] else None
        b = merged[qid][0] if merged[qid] else None
        if a and b and doc_key(a) != doc_key(b):
            order_diff.append({"query_id": qid,
                               "production_top1": a.get("question", "")[:100],
                               "merged_top1": b.get("question", "")[:100]})

    result = {
        "benchmark": "H+T 50 câu",
        "collection": bot.collection.name,
        "encyc": bot.encyc.name,
        "pool": f"POOL={hybrid.POOL}/collection (dense)",
        "variant_1_same_pool_prefix": {
            "description": "cùng pool dense, chỉ cắt top K ⇒ phải giữ tính prefix",
            "counts": prefix, "n": len(items),
            "violations": [c for c in changes if c.get("note") != "pool ngắn"],
            "metrics": {f"K={k}": score({q: v[:k] for q, v in merged_rank.items()})
                        for k in KS},
        },
        "variant_2_pool_depends_on_k": {
            "description": "production: mỗi collection truy vấn n=K, bách khoa trước",
            "metrics": {f"K={k}": score({q: v[:k] for q, v in prod[k].items()}) for k in KS},
            "queries_whose_top1_changes": prod_diff,
            "n_changed": len(prod_diff),
            "n": len(items),
        },
        "order_effect": {
            "description": "top-1 khi xếp bách khoa trước (E2) khác với gộp theo khoảng "
                           "cách (E2.1)",
            "n_diff": len(order_diff),
            "n": len(items),
            "examples": order_diff[:15],
        },
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "dense_k_stability.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    p = result["variant_1_same_pool_prefix"]
    print(f"prefix: top1 giống {p['counts']['top1_equal_k1_k5']}/{p['n']}, "
          f"top3 {p['counts']['top3_equal_k3_k5']}/{p['n']}, "
          f"top5 {p['counts']['top5_equal_k5_k10']}/{p['n']}")
    for k in KS:
        m = p["metrics"][f"K={k}"]
        print(f"  cùng pool K={k}: hit@{k}={m[f'hit@{k}']:.3f} mrr={m[f'mrr@{k}']:.3f}")
    v2 = result["variant_2_pool_depends_on_k"]
    print(f"pool phụ thuộc K: {v2['n_changed']}/{v2['n']} câu đổi top-1")
    for k in KS:
        m = v2["metrics"][f"K={k}"]
        print(f"  production K={k}: hit@1={m['hit@1']:.3f} hit@{k}={m[f'hit@{k}']:.3f}")
    print(f"khác thứ tự (encyc-first vs distance-merge): {len(order_diff)}/{len(items)} câu")
    print(f"Đã ghi {OUT.relative_to(ROOT)}/dense_k_stability.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

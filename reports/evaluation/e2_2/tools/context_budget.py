"""E2.2-C — Chuẩn hoá context budget và đo lại ranking với Dense đúng thứ tự production.

Hai phép đo tách bạch:

1. **Ranking** (không phụ thuộc độ dài): top-5 của ba cách lấy tài liệu, cùng
   ground truth H+T, chấm bằng cả quy tắc nhãn cũ (E2) và quy tắc đã sửa.
2. **Context-constrained**: cùng `MAX_CONTEXT_CHARS` của production (`_fit_budget`),
   ghi nhận số tài liệu được chọn, số link, số ký tự dùng, tỷ lệ dùng budget và
   số tài liệu bị loại vì hết chỗ.

Chạy:
    .venv/bin/python reports/evaluation/e2_2/tools/context_budget.py
Ghi: reports/evaluation/e2_2/context_budget_comparison.json
"""
from __future__ import annotations

import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "reports/evaluation/tools"))
sys.path.insert(0, str(ROOT / "reports/evaluation/e2_2/tools"))

OUT = ROOT / "reports/evaluation/e2_2"


def main() -> int:
    from app.services import kb_store, pipeline
    from app.services.topic_filter import clear_query_cache, encode_query
    from e2_analyze import dcg, gold_links_for, title_matches as legacy_title_matches
    from e2_retrieval import load_bench
    from matching import matches_pattern, matches_topic
    from retrieval_methods import METHODS

    import chromadb
    from _recall_patterns import PATTERNS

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

    def relevant(item, doc, fixed: bool) -> bool:
        link = (doc.get("link") or "").strip().rstrip("/")
        if link and link in gold.get(item["query_id"], set()):
            return True
        if fixed:
            pat = PATTERNS.get(item["query_id"])
            if pat:
                return matches_pattern(doc.get("question") or "", pat)
            return matches_topic(doc.get("question") or "", item["expected_topic"])
        return legacy_title_matches(item["tier"], item, doc.get("question") or "")

    def score(ranked: dict, fixed: bool) -> dict:
        n = len(items)
        hits = {1: 0, 3: 0, 5: 0}
        rr = nd = 0.0
        for item in items:
            docs = ranked[item["query_id"]][:5]
            rels = [1 if relevant(item, d, fixed) else 0 for d in docs]
            for k in hits:
                hits[k] += bool(any(rels[:k]))
            first = next((i + 1 for i, x in enumerate(rels) if x), 0)
            rr += 1 / first if first else 0.0
            ideal = [1] * min(max(len(gold.get(item["query_id"], set())), 1), 5)
            nd += dcg(rels) / dcg(ideal) if dcg(ideal) else 0.0
        return {"hit@1": hits[1] / n, "hit@3": hits[3] / n, "hit@5": hits[5] / n,
                "mrr": rr / n, "ndcg@5": nd / n, "n": n}

    ranked: dict[str, dict] = {}
    budget: dict[str, list] = {}
    for method, fn in METHODS.items():
        ranked[method] = {}
        budget[method] = []
        for item in items:
            clear_query_cache()
            emb = [encode_query(bot.embedder, item["query"])]
            docs = fn(bot, item["query"], emb)
            ranked[method][item["query_id"]] = docs
            # Tài liệu trước khi áp budget: chạy lại không budget để biết bị loại bao nhiêu.
            raw = fn.__self__ if False else None  # noqa: F841  (giữ chỗ đọc)
            used = sum(len(d.get("text") or "") for d in docs)
            budget[method].append({
                "query_id": item["query_id"],
                "n_docs": len(docs),
                "n_links": len({(d.get("link") or "").strip().rstrip("/")
                                for d in docs if d.get("link")}),
                "chars": used,
                "utilization": used / pipeline.MAX_CONTEXT_CHARS,
                "n_clipped": sum(1 for d in docs if len(d.get("text") or "") >= 350
                                 and len(d.get("text") or "") < 800),
            })

    raw_counts = {}
    for method, fn in METHODS.items():
        raw_counts[method] = []
        for item in items:
            clear_query_cache()
            emb = [encode_query(bot.embedder, item["query"])]
            if method == "A_dense5":
                raw = (bot._query(bot.encyc, emb, 5, max_chars=pipeline.MAX_DOC_CHARS)
                       + bot._query(bot.collection, emb, 5,
                                    max_chars=pipeline.MAX_QA_CHARS, is_qa=True))
            elif method == "B_expand5":
                raw = bot._encyc_docs(emb) + bot._query(
                    bot.collection, emb, 20, max_chars=pipeline.MAX_QA_CHARS, is_qa=True)
            else:
                raw = bot._retrieve_hybrid(item["query"], emb)
            raw = list({(d.get("link") or "").strip().rstrip("/") + (d.get("question") or ""): d
                        for d in raw}.values())[:5]
            raw_counts[method].append({"query_id": item["query_id"], "n_raw": len(raw)})

    summary = {}
    for method in METHODS:
        rows = budget[method]
        dropped = [max(0, r["n_raw"] - b["n_docs"])
                   for r, b in zip(raw_counts[method], rows)]
        summary[method] = {
            "docs_mean": statistics.mean(r["n_docs"] for r in rows),
            "links_mean": statistics.mean(r["n_links"] for r in rows),
            "chars_median": statistics.median(r["chars"] for r in rows),
            "chars_mean": statistics.mean(r["chars"] for r in rows),
            "utilization_median": statistics.median(r["utilization"] for r in rows),
            "utilization_mean": statistics.mean(r["utilization"] for r in rows),
            "queries_over_budget": sum(1 for r in rows if r["utilization"] > 1.0),
            "docs_dropped_by_budget_mean": statistics.mean(dropped),
            "docs_dropped_by_budget_total": sum(dropped),
            "n_clipped_mean": statistics.mean(r["n_clipped"] for r in rows),
        }

    result = {
        "benchmark": "H+T 50 câu",
        "max_context_chars": pipeline.MAX_CONTEXT_CHARS,
        "limit_docs": 5,
        "collections": {"kb": bot.collection.name, "ency": bot.encyc.name if bot.encyc else ""},
        "ranking_metrics": {
            "legacy_rule_E2": {m: score(ranked[m], False) for m in METHODS},
            "fixed_rule_E2_2": {m: score(ranked[m], True) for m in METHODS},
        },
        "context_budget": summary,
        "per_query": {
            m: {"budget": budget[m], "first_rel_rank_legacy": [
                next((i + 1 for i, d in enumerate(ranked[m][item["query_id"]][:5])
                      if relevant(item, d, False)), None) for item in items],
                "first_rel_rank_fixed": [
                    next((i + 1 for i, d in enumerate(ranked[m][item["query_id"]][:5])
                          if relevant(item, d, True)), None) for item in items],
            } for m in METHODS
        },
        "query_ids": [item["query_id"] for item in items],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "context_budget_comparison.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"MAX_CONTEXT_CHARS={pipeline.MAX_CONTEXT_CHARS}")
    print(f"{'method':12s} {'hit@1':>6s} {'hit@3':>6s} {'hit@5':>6s} {'mrr':>6s} {'ndcg':>6s} "
          f"{'docs':>5s} {'links':>5s} {'chars':>6s} {'util':>5s} {'drop':>5s}")
    for m in METHODS:
        r = result["ranking_metrics"]["fixed_rule_E2_2"][m]
        b = summary[m]
        print(f"{m:12s} {r['hit@1']:6.3f} {r['hit@3']:6.3f} {r['hit@5']:6.3f} {r['mrr']:6.3f} "
              f"{r['ndcg@5']:6.3f} {b['docs_mean']:5.2f} {b['links_mean']:5.2f} "
              f"{b['chars_mean']:6.0f} {b['utilization_mean']:5.2f} {b['docs_dropped_by_budget_total']:5d}")
    print("\n(dòng trên: quy tắc nhãn đã sửa; xem JSON cho cả quy tắc cũ)")
    print(f"Đã ghi {OUT.relative_to(ROOT)}/context_budget_comparison.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

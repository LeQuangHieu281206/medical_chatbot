"""E2 — Tính metric từ các file e2_runs_*.jsonl (không chạy lại retrieval).

    .venv/bin/python reports/evaluation/tools/e2_analyze.py

Ghi reports/evaluation/e2_metrics_<stamp>.json và in bảng markdown.
"""
from __future__ import annotations

import glob
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "reports/evaluation"
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "reports/evaluation/tools"))

from app.services.data_quality import norm  # noqa: E402

KS = (1, 3, 5, 10)


STOP = {"và", "của", "các", "khi", "do", "bị", "nên", "cơn", "bệnh", "trong", "một", "thì",
        "cho", "với", "từ", "là", "có", "không", "như", "hay", "hoặc", "vào", "ra", "đến",
        "và/", "cũng", "những", "được", "bằng", "ở", "tại"}


def topic_tokens(topic: str) -> list[str]:
    """Từ khoá nội dung của expected_topic: bỏ hư từ, giữ từ >= 3 ký tự."""
    return [w for w in norm(topic).split() if len(w) >= 3 and w not in STOP]


def title_matches(tier: str, item: dict, title: str) -> bool:
    """Tài liệu có liên quan theo tiêu chí của tầng nhãn không."""
    t = norm(title)
    if not t:
        return False
    if tier == "H":
        import re
        return bool(re.search(item["pattern"], title, re.I)) if item.get("pattern") else False
    if tier == "T":
        toks = topic_tokens(item["expected_topic"])
        if not toks:
            return False
        hit = sum(1 for w in toks if w in t)
        return hit / len(toks) >= 0.8
    return False


def gold_links_for(items_by_q: dict, kb_titles: list[tuple[str, str]]) -> dict:
    """Với tầng H/T: tập link nguồn của mọi tài liệu KB khớp tiêu chí."""
    out = {}
    for qid, item in items_by_q.items():
        if item["tier"] == "P":
            out[qid] = set(item["relevant_links"])
            continue
        out[qid] = {link for link, title in kb_titles if link and title_matches(item["tier"], item, title)}
    return out


def dcg(rels: list[int]) -> float:
    return sum(r / math.log2(i + 2) for i, r in enumerate(rels))


def metrics_for(rows: list[dict], gold_links: dict) -> dict:
    per_k = {k: [] for k in KS}
    rr, ndcg, prec5, n_rel_retrieved = [], [], [], []
    missing_gold = 0
    for r in rows:
        gold = gold_links.get(r["query_id"], set())
        docs = r["docs"]
        rels = []
        for d in docs:
            ok = (d["link"] in gold) if gold else False
            if not ok and r["tier"] in ("H", "T"):
                ok = title_matches(r["tier"], r, d["title"])
            rels.append(1 if ok else 0)
        hit_any = any(rels)
        for k in KS:
            per_k[k].append(1.0 if any(rels[:k]) else 0.0)
        first = next((i + 1 for i, x in enumerate(rels) if x), 0)
        rr.append(1.0 / first if first else 0.0)
        ideal = [1] * min(len(gold) or 1, 10)
        ndcg.append(dcg(rels[:10]) / dcg(ideal) if dcg(ideal) else 0.0)
        prec5.append(sum(rels[:5]) / max(len(rels[:5]), 1) if rels else 0.0)
        n_rel_retrieved.append(sum(rels))
        if not gold:
            missing_gold += 1
        del hit_any
    n = len(rows) or 1
    return {
        "n": len(rows),
        "hit@1": sum(per_k[1]) / n,
        "hit@3": sum(per_k[3]) / n,
        "hit@5": sum(per_k[5]) / n,
        "hit@10": sum(per_k[10]) / n,
        "recall@5": sum(per_k[5]) / n,
        "recall@10": sum(per_k[10]) / n,
        "mrr": sum(rr) / n,
        "ndcg@10": sum(ndcg) / n,
        "relevant_per_query_top5": sum(prec5) / n,
        "avg_relevant_in_topk": sum(n_rel_retrieved) / n,
        "no_gold": missing_gold,
    }


def main() -> int:
    def newest_complete(pattern: str) -> list[str]:
        """Các file mới nhất có đủ trường đo (bỏ file từ lần chạy trước khi bổ sung)."""
        out = []
        for f in sorted(glob.glob(str(OUT / pattern)), key=lambda x: Path(x).stat().st_mtime,
                        reverse=True):
            first = Path(f).read_text(encoding="utf-8").splitlines()
            if first and "embed_s" in first[0]:
                out.append(f)
            if len({Path(f).name.split("_")[2] + Path(f).name.split("_")[3] for f in out}) >= 1 \
                    and len(out) >= 2:
                break
        return sorted(out)

    files = newest_complete("e2_runs_dense_*_*.jsonl")[:2]
    files += newest_complete("e2_runs_hybrid_*_*.jsonl")[:1]
    rows_by_cfg: dict[str, list[dict]] = defaultdict(list)
    for f in files:
        for line in Path(f).read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows_by_cfg[json.loads(line)["mode_name"]].append(json.loads(line))

    # Tiêu đề mọi tài liệu trong hai collection runtime (để dựng tập link vàng).
    import chromadb
    from app.services import kb_store

    client = chromadb.PersistentClient(path=kb_store.DB_PATH)
    kb_titles: list[tuple[str, str]] = []
    for name in (kb_store.active_name("kb"), kb_store.active_name("ency")):
        got = client.get_collection(name).get(include=["metadatas"])
        for m in got["metadatas"]:
            title = m.get("question", "") or ""
            if m.get("keyword"):
                title = f"{m['keyword']} - {title}"
            kb_titles.append(((m.get("link") or "").strip().rstrip("/"), title))
    print(f"tiêu đề KB đã nạp: {len(kb_titles)}")

    items_by_q: dict[str, dict] = {}
    for rows in rows_by_cfg.values():
        for r in rows:
            items_by_q.setdefault(r["query_id"], r)
    gold_links = gold_links_for(items_by_q, kb_titles)

    result = {"files": [Path(f).name for f in files], "gold_docs": len(kb_titles), "by_config": {}}
    for cfg, rows in sorted(rows_by_cfg.items()):
        by_tier = defaultdict(list)
        by_cat = defaultdict(list)
        for r in rows:
            by_tier[r["tier"]].append(r)
            by_cat[r["category"]].append(r)
        ht = [r for r in rows if r["tier"] in ("H", "T")]
        entry = {
            "overall": metrics_for(rows, gold_links),
            "tiers": {t: metrics_for(v, gold_links) for t, v in sorted(by_tier.items())},
            "tier_HT": metrics_for(ht, gold_links),
            "by_category": {c: metrics_for(v, gold_links) for c, v in sorted(by_cat.items())},
            "latency_ms": {
                "median": statistics.median([r["latency_s"] for r in rows]) * 1000,
                "p95": sorted(r["latency_s"] for r in rows)[int(0.95 * (len(rows) - 1))] * 1000,
                "mean": sum(r["latency_s"] for r in rows) / len(rows) * 1000,
                "embed_median": statistics.median([r["embed_s"] for r in rows]) * 1000,
                "retrieval_median": statistics.median([r["retrieval_s"] for r in rows]) * 1000,
                "n_docs_mean": sum(r["n_docs"] for r in rows) / len(rows),
            },
        }
        result["by_config"][cfg] = entry

    stamp = __import__("datetime").datetime.now().strftime("%Y%m%d_%H%M%S")
    (OUT / f"e2_metrics_{stamp}.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n| Metric | " + " | ".join(result["by_config"]) + " |")
    print("|---|" + "---:|" * len(result["by_config"]))
    for key in ("hit@1", "hit@3", "hit@5", "hit@10", "mrr", "ndcg@10", "avg_relevant_in_topk"):
        print(f"| {key} | " + " | ".join(
            f"{result['by_config'][c]['overall'][key]:.3f}" for c in result["by_config"]) + " |")
    for tier in ("H", "T", "P"):
        print(f"\nTầng {tier} (n={result['by_config'][list(result['by_config'])[0]]['tiers'].get(tier, {}).get('n', 0)})")
        for key in ("hit@1", "hit@3", "hit@5", "mrr", "ndcg@10"):
            print(f"| {key} | " + " | ".join(
                f"{result['by_config'][c]['tiers'].get(tier, {}).get(key, float('nan')):.3f}"
                for c in result["by_config"]) + " |")
    print("\nĐộ trễ (ms):")
    for c, e in result["by_config"].items():
        lat = e["latency_ms"]
        print(f"  {c}: median={lat['median']:.1f} p95={lat['p95']:.1f} mean={lat['mean']:.1f} "
              f"| emb={lat['embed_median']:.1f} retrieval={lat['retrieval_median']:.1f} "
              f"| tài liệu/câu={lat['n_docs_mean']:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

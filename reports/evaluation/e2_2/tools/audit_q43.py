"""E2.2-A — Kiểm tra lỗi khớp nhãn (q43 và toàn bộ pattern) rồi đo tác động lên metric.

Chỉ đọc dữ liệu; không ghi đè kết quả E1/E2/E2.1.

Chạy:
    .venv/bin/python reports/evaluation/e2_2/tools/audit_q43.py

Ghi reports/evaluation/e2_2/q43_matching_audit.json
"""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "reports/evaluation/tools"))
sys.path.insert(0, str(ROOT / "reports/evaluation/e2_2/tools"))

import chromadb  # noqa: E402

from app.services import kb_store  # noqa: E402
from reports.evaluation.e2_2.tools.matching import (  # noqa: E402
    explain, matches_pattern, matches_topic,
)
from _recall_patterns import PATTERNS  # noqa: E402
from e2_analyze import title_matches as legacy_title_matches  # noqa: E402

OUT = ROOT / "reports/evaluation/e2_2"
RUNS = ROOT / "reports/evaluation/e2_1_equal_quota_runs_20261206_101405.jsonl"
EV50 = ROOT / "data/sources/eval_answers_50.jsonl"


def load_titles() -> list[tuple[str, str]]:
    client = chromadb.PersistentClient(path=kb_store.DB_PATH)
    out = []
    for name in (kb_store.active_name("kb"), kb_store.active_name("ency")):
        for m in client.get_collection(name).get(include=["metadatas"])["metadatas"]:
            title = m.get("question", "") or ""
            if m.get("keyword"):
                title = f"{m['keyword']} - {title}"
            out.append(((m.get("link") or "").strip().rstrip("/"), title))
    return out


def old_regex_links(pattern: str, titles) -> set:
    rx = re.compile(pattern, re.I)
    return {link for link, t in titles if link and rx.search(t)}


def new_phrase_links(pattern: str, titles) -> set:
    return {link for link, t in titles if link and matches_pattern(t, pattern)}


def old_topic_links(topic: str, titles) -> set:
    words = [w for w in re.findall(r"\w+", topic.lower()) if len(w) > 1]
    return {link for link, t in titles
            if link and words and all(w in t.lower() for w in words)}


def new_topic_links(topic: str, titles) -> set:
    return {link for link, t in titles if link and matches_topic(t, topic)}


def dcg(rels: list[int]) -> float:
    return sum(r / math.log2(i + 2) for i, r in enumerate(rels))


def main() -> int:
    titles = load_titles()
    ev50 = [json.loads(l) for l in EV50.read_text(encoding="utf-8").splitlines() if l.strip()]
    by_id = {r["id"]: r for r in ev50}

    # 1) q43: nhãn cũ vs mới
    q43 = by_id["q43"]
    pat43 = PATTERNS["q43"]
    old43 = old_regex_links(pat43, titles)
    new43 = new_phrase_links(pat43, titles)
    fp_examples = []
    rx = re.compile(pat43, re.I)
    for link, t in titles:
        if link and rx.search(t) and not matches_pattern(t, pat43):
            m = rx.search(t)
            fp_examples.append({"title": t[:140], "matched_text": m.group(0),
                                "position": t[max(0, m.start() - 40):m.end() + 40]})
            if len(fp_examples) >= 8:
                break

    # 2) Toàn bộ pattern H
    patterns = []
    for qid, pat in PATTERNS.items():
        old, new = old_regex_links(pat, titles), new_phrase_links(pat, titles)
        patterns.append({
            "query_id": qid,
            "pattern": pat,
            "old_links": len(old),
            "new_links": len(new),
            "removed": len(old - new),
            "added": len(new - old),
            "examples_removed": [
                {"title": t[:120], "why": explain(t, pat)["detail"]}
                for link, t in titles if link in (old - new)][:3],
        })

    # 3) Tier T: khớp expected_topic cũ (chuỗi con) vs mới (token)
    topics = []
    for r in ev50:
        if r["id"] in PATTERNS:
            continue
        old, new = old_topic_links(r["expected_topic"], titles), new_topic_links(r["expected_topic"], titles)
        topics.append({"query_id": r["id"], "expected_topic": r["expected_topic"],
                       "old_links": len(old), "new_links": len(new),
                       "removed": len(old - new)})

    # 4) Tác động lên metric E2.1 (chấm lại kết quả đã chạy, không truy vấn lại)
    runs = [json.loads(l) for l in RUNS.read_text(encoding="utf-8").splitlines() if l.strip()]
    gold_new = {}
    for r in ev50:
        qid = r["id"]
        if qid in PATTERNS:
            gold_new[qid] = new_phrase_links(PATTERNS[qid], titles)
        else:
            gold_new[qid] = new_topic_links(r["expected_topic"], titles)
    gold_old = {}
    for r in ev50:
        qid = r["id"]
        gold_old[qid] = (old_regex_links(PATTERNS[qid], titles) if qid in PATTERNS
                         else old_topic_links(r["expected_topic"], titles))

    def relevant(row, doc, gold, legacy_matching):
        link = doc["link"].strip().rstrip("/")
        if link and link in gold.get(row["query_id"], set()):
            return True
        if legacy_matching:
            return legacy_title_matches(row["tier"], row, doc["title"])
        pat = PATTERNS.get(row["query_id"])
        if pat:
            return matches_pattern(doc["title"], pat)
        return matches_topic(doc["title"], by_id[row["query_id"]]["expected_topic"])

    def score(method, gold, legacy):
        rows = [r for r in runs if r["method"] == method]
        h1 = h3 = h5 = 0
        rr, nd = [], []
        for r in rows:
            rels = [1 if relevant(r, d, gold, legacy) else 0 for d in r["docs"]]
            h1 += bool(any(rels[:1]))
            h3 += bool(any(rels[:3]))
            h5 += bool(any(rels[:5]))
            first = next((i + 1 for i, x in enumerate(rels) if x), 0)
            rr.append(1 / first if first else 0.0)
            ideal = [1] * min(max(len(gold.get(r["query_id"], set())), 1), 5)
            nd.append(dcg(rels[:5]) / dcg(ideal) if dcg(ideal) else 0.0)
        n = len(rows)
        return {"hit@1": h1 / n, "hit@3": h3 / n, "hit@5": h5 / n,
                "mrr": sum(rr) / n, "ndcg@5": sum(nd) / n}

    methods = ("A_dense5", "B_expand5", "C_hybrid5")
    impact = {
        "legacy (E2.1)": {m: score(m, gold_old, True) for m in methods},
        "fixed_matching": {m: score(m, gold_new, False) for m in methods},
    }

    audit = {
        "q43": {
            "query": q43["question"],
            "note": "E2.1 báo 'cảm thấy chán ghét bản thân' là TIÊU ĐỀ tài liệu bị khớp nhầm, "
                    "không phải câu hỏi. Câu hỏi thật là 'Tôi bị ốm.'",
            "expected_topic": q43["expected_topic"],
            "type": q43["type"],
            "pattern": pat43,
            "old_rule": "re.search(pattern, title) — khớp chuỗi con, không phân biệt ranh giới từ",
            "new_rule": "khớp cụm từ; 'cảm' chỉ khớp khi có ngữ cảnh bệnh (cảm cúm/cảm lạnh/...)",
            "old_gold_links": len(old43),
            "new_gold_links": len(new43),
            "false_positive_examples": fp_examples,
            "label_assessment": {
                "verdict": "no_relevant_document_possible",
                "reason": "câu hỏi mơ hồ ('Tôi bị ốm.') cần hỏi lại, không có tài liệu nào "
                          "là 'đúng' theo nghĩa retrieval; pattern cũ (cảm|cúm|viêm hô hấp) "
                          "cũng không mô tả đúng expected_topic 'Khai thác triệu chứng ban đầu'",
                "proposal": "loại q43 khỏi benchmark retrieval, chuyển sang bộ 'câu mơ hồ' "
                            "đánh giá riêng (hành vi hỏi lại), giữ nguyên bản ghi gốc",
                "review_status": "needs_human_review",
            },
        },
        "patterns_old_vs_new": patterns,
        "topics_old_vs_new": topics,
        "metric_impact_e2_1": impact,
        "all_patterns_have_gold": all(p["new_links"] > 0 for p in patterns),
        "generated_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
    }

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "q43_matching_audit.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"q43: link vàng cũ={len(old43)} mới={len(new43)}")
    print("\npattern có link vàng giảm nhiều nhất:")
    for p in sorted(patterns, key=lambda x: -x["removed"])[:6]:
        print(f"  {p['query_id']}: cũ={p['old_links']} mới={p['new_links']} "
              f"(bỏ {p['removed']}) {p['pattern'][:40]}")
    print("\nmetric E2.1 (chấm lại, không truy vấn lại):")
    for m in methods:
        old, new = impact["legacy (E2.1)"][m], impact["fixed_matching"][m]
        print(f"  {m}: hit@5 {old['hit@5']:.3f} → {new['hit@5']:.3f} | "
              f"hit@3 {old['hit@3']:.3f} → {new['hit@3']:.3f} | mrr {old['mrr']:.3f} → {new['mrr']:.3f}")
    print(f"\nĐã ghi {OUT.relative_to(ROOT)}/q43_matching_audit.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

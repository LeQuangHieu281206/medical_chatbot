"""E2 — Dựng bộ benchmark retrieval (ứng viên + nhãn theo nguồn gốc).

Nguồn query: data/processed/eval.jsonl (câu hỏi thật của người bệnh, KHÔNG nằm
trong KB — đã kiểm tra trùng khít = 0). Nhãn relevant được suy ra từ **quan hệ
nguồn gốc kiểm chứng được**: câu eval có `link` trùng khít với `link` của tài
liệu trong collection runtime, tức cùng một bài viết nguồn. Đây là nhãn mức
"partially_verified" (đúng nguồn, chưa đọc từng đoạn); một mẫu nhỏ được đọc tay
để nâng lên "verified" (xem e2_manual_check.py).

Không dùng LLM để gán nhãn. Không sửa dữ liệu gốc.

Chạy:
    .venv/bin/python reports/evaluation/tools/e2_build_benchmark.py
"""
from __future__ import annotations

import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from app.services.data_quality import find_duplicates, norm  # noqa: E402
from app.services.topic_taxonomy import tag_topic  # noqa: E402

OUT = ROOT / "reports/evaluation"
EVAL = ROOT / "data/processed/eval.jsonl"
KB = ROOT / "data/processed/kb_merged_v3.jsonl"
N_TARGET = 150
SEED = 42
MAX_PER_TOPIC = 24          # tránh một chủ đề chiếm hết bộ


def key(u: str) -> str:
    return (u or "").strip().rstrip("/")


def load(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def main() -> int:
    ev = load(EVAL)
    kb = load(KB)
    kb_links = {key(r.get("link")) for r in kb} - {""}

    # 1) Ứng viên: câu eval có link nguồn tồn tại trong KB.
    pool = []
    for r in ev:
        link = key(r.get("link"))
        if link and link in kb_links:
            pool.append({
                "query": r["question"].strip(),
                "eval_source": r.get("source", ""),
                "relevant_links": [link],
                "category": tag_topic(r["question"], r.get("answer", "")),
                "reference_answer": r.get("answer", ""),
            })

    # 2) Kiểm tra rò rỉ: câu eval đã có trong KB (khít hoặc gần) chưa? Câu nào nằm
    #    cùng thành phần gần trùng với một câu trong KB thì loại khỏi benchmark.
    texts = [norm(r.get("question")) for r in kb] + [norm(p["query"]) for p in pool]
    groups, _ = find_duplicates([{"question": t} for t in texts])
    n_kb = len(kb)
    leaked: set[int] = set()
    cross = 0
    for ids in groups.values():
        in_kb = [i for i in ids if i < n_kb]
        in_pool = [i for i in ids if i >= n_kb]
        if in_kb and in_pool:
            cross += 1
            leaked.update(in_pool)
    if leaked:
        print(f"loại {len(leaked)} câu trùng/gần trùng câu hỏi KB khỏi benchmark")
    pool = [p for i, p in enumerate(pool) if (n_kb + i) not in leaked]

    # 3) Phân tầng theo chủ đề (tag_topic của dự án), seed cố định.
    rng = random.Random(SEED)
    by_topic: dict[str, list] = defaultdict(list)
    for p in pool:
        by_topic[p["category"]].append(p)
    picked = []
    for topic in sorted(by_topic):
        items = sorted(by_topic[topic], key=lambda x: x["query"])
        rng.shuffle(items)
        picked.extend(items[:MAX_PER_TOPIC])
    rng.shuffle(picked)
    picked = picked[:N_TARGET]
    picked.sort(key=lambda x: x["category"])

    bench = []
    for i, p in enumerate(picked, 1):
        bench.append({
            "query_id": f"R{i:03d}",
            "query": p["query"],
            "category": p["category"],
            "eval_source": p["eval_source"],
            "relevant_links": p["relevant_links"],
            "reference_answer": p["reference_answer"],
            "relevance_status": "partially_verified",
            "label_method": "link_provenance",
        })

    OUT.mkdir(parents=True, exist_ok=True)
    bench_path = OUT / "benchmark_v1.jsonl"
    bench_path.write_text("".join(json.dumps(b, ensure_ascii=False) + "\n" for b in bench),
                          encoding="utf-8")
    meta = {
        "benchmark": "benchmark_v1",
        "generated_from": str(EVAL.relative_to(ROOT)),
        "seed": SEED,
        "pool_size": len(pool),
        "pool_links": len({key(r.get("link")) for r in load(EVAL)} - {""}),
        "benchmark_size": len(bench),
        "categories": dict(Counter(b["category"] for b in bench).most_common()),
        "label_method": "link_provenance (câu eval và tài liệu KB cùng một URL nguồn)",
        "relevance_status": "partially_verified",
        "leakage": {
            "eval_kb_shared_components": cross,
            "removed_from_pool": len(leaked),
            "note": "câu nằm cùng thành phần gần trùng với câu hỏi KB đã bị loại khỏi bộ benchmark",
        },
    }
    (OUT / "benchmark_v1_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(meta, ensure_ascii=False, indent=2))
    print(f"\nĐã ghi {bench_path.relative_to(ROOT)} ({len(bench)} câu)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

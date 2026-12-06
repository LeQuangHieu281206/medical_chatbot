"""Kiểm tra rò rỉ dữ liệu của một bộ benchmark (mặc định benchmark_v2).

Kiểm tra:
1. Trùng khít với câu hỏi trong KB (`kb_merged_v3.jsonl`).
2. Gần trùng (Jaccard shingle >= 0,70, hàm `find_duplicates` của dự án) với KB.
3. Trùng khít/gần trùng với benchmark khác (v1, bộ H+T) nếu file tồn tại.
4. Trùng khít/gần trùng giữa các câu trong cùng bộ.

Chạy:
    .venv/bin/python reports/evaluation/e2_2/tools/check_leakage.py \
        --bench reports/evaluation/e2_2/benchmark_v2.jsonl
Ghi: reports/evaluation/e2_2/benchmark_v2_leakage.json (cạnh file benchmark).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

from app.services.data_quality import find_duplicates, norm  # noqa: E402

KB = ROOT / "data/processed/kb_merged_v3.jsonl"
OTHERS = {
    "benchmark_v1": ROOT / "reports/evaluation/benchmark_v1.jsonl",
    "H+T_50": ROOT / "data/sources/eval_answers_50.jsonl",
}


def load(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def cross_components(a: list[str], b: list[str]) -> tuple[int, list[int]]:
    """Số thành phần gần trùng chéo và chỉ số các câu thuộc tập b bị dính."""
    texts = a + b
    groups, _ = find_duplicates([{"question": t} for t in texts])
    n_a = len(a)
    cross, hit_b = 0, set()
    for ids in groups.values():
        in_a = [i for i in ids if i < n_a]
        in_b = [i for i in ids if i >= n_a]
        if in_a and in_b:
            cross += 1
            hit_b.update(i - n_a for i in in_b)
    return cross, sorted(hit_b)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", default=str(ROOT / "reports/evaluation/e2_2/benchmark_v2.jsonl"))
    args = ap.parse_args()
    bench_path = Path(args.bench)

    bench = load(bench_path)
    queries = [b.get("query") or b.get("query_text") or "" for b in bench]
    q_norm = [norm(q) for q in queries]

    kb = [norm(r.get("question")) for r in load(KB)]
    exact_kb = sum(1 for q in q_norm if q in set(kb))
    near_kb, hit_kb = cross_components(kb, q_norm)

    result = {
        "benchmark": str(bench_path.relative_to(ROOT)),
        "size": len(bench),
        "kb": {"file": str(KB.relative_to(ROOT)), "rows": len(kb),
               "exact_duplicates": exact_kb,
               "shared_near_groups": near_kb,
               "leaked_query_ids": [bench[i]["query_id"] for i in hit_kb]},
        "compared_with": {},
        "internal": {"shared_near_groups": 0, "duplicate_pairs": []},
        "passed": True,
    }

    for name, path in OTHERS.items():
        if not path.exists():
            continue
        other = [norm(r.get("query") or r.get("question") or "") for r in load(path)]
        exact = sum(1 for q in q_norm if q in set(other))
        near, hit = cross_components(other, q_norm)
        result["compared_with"][name] = {
            "rows": len(other), "exact_duplicates": exact,
            "shared_near_groups": near,
            "leaked_query_ids": [bench[i]["query_id"] for i in hit],
        }
        if exact or near:
            result["passed"] = False

    # Trùng lặp nội bộ
    groups, _ = find_duplicates([{"question": q} for q in q_norm])
    dup = [(bench[min(ids)]["query_id"], [bench[i]["query_id"] for i in ids]) for ids in groups.values()]
    result["internal"]["shared_near_groups"] = len(groups)
    result["internal"]["duplicate_pairs"] = dup
    if dup:
        result["passed"] = False
    if exact_kb or near_kb:
        result["passed"] = False

    out = bench_path.parent / f"{bench_path.stem}_leakage.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"{bench_path.name}: {len(bench)} câu")
    print(f"  trùng khít KB: {exact_kb} | gần trùng KB: {near_kb} nhóm "
          f"({len(hit_kb)} câu)")
    for name, v in result["compared_with"].items():
        print(f"  so với {name}: khít {v['exact_duplicates']} | gần {v['shared_near_groups']}")
    print(f"  trùng lặp nội bộ: {len(dup)}")
    print(f"  => {'ĐẠT' if result['passed'] else 'CẦN XEM LẠI'}; ghi {out.relative_to(ROOT)}")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Validator đơn giản cho silver_resolved_simple.jsonl (bản dễ hiểu cho đồ án).

Kiểm tra: đủ dòng, không trùng khoá, không candidate lạ/thiếu, nhãn hợp lệ,
metadata chính không bị đổi, đếm null còn lại và query dùng được.

    python reports/evaluation/e2_2/tools/validate_resolved_simple.py
Mã thoát 0 = ĐẠT, 1 = KHÔNG ĐẠT.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OUT = ROOT / "reports/evaluation/e2_2"
SILVER = OUT / "silver_judgments"
TARGET = SILVER / "silver_resolved_simple.jsonl"
MERGED = SILVER / "silver_adjudicated.jsonl"
POOL = OUT / "benchmark_v2_pool.jsonl"
META = SILVER / "silver_resolved_simple_meta.json"
REPORT = SILVER / "silver_resolved_simple_validation.json"
NEW_SOURCE = "ai_silver_resolved_600_preview"
VALID_REL = (0, 1, 2, None)
VALID_STATUS = ("reviewed", "insufficient_context", "conflicting_content")


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def key_of(r: dict) -> tuple[str, str]:
    return (r["query_id"], r["candidate_document_id"])


def complete_case_queries(rows: list[dict]) -> tuple[int, int]:
    """(query dùng được, tổng query) — dùng được = mọi candidate đã có nhãn 0/1/2."""
    bad = {r["query_id"] for r in rows if r.get("relevance") not in (0, 1, 2)}
    total = len({r["query_id"] for r in rows})
    return total - len(bad), total


def validate(rows: list[dict], merged: list[dict], pool: list[dict]) -> dict:
    rep: dict = {"errors": [], "warnings": []}
    e = rep["errors"]
    pool_idx = {key_of(r): r for r in pool}
    merged_idx = {key_of(r): r for r in merged}

    rep["rows"] = len(rows)
    rep["expected_rows"] = len(pool)
    if len(rows) != len(pool):
        e.append(f"số dòng {len(rows)} != pool {len(pool)}")

    keys = [key_of(r) for r in rows]
    dup = [k for k, n in Counter(keys).items() if n > 1]
    rep["duplicate_keys"] = len(dup)
    if dup:
        e.append(f"trùng khoá: {len(dup)}")

    unknown = [k for k in keys if k not in pool_idx]
    missing = [k for k in pool_idx if k not in set(keys)]
    rep["unknown_candidates"] = len(unknown)
    rep["missing_candidates"] = len(missing)
    if unknown:
        e.append(f"candidate lạ: {len(unknown)}")
    if missing:
        e.append(f"thiếu candidate: {len(missing)}")

    for r in rows:
        k = key_of(r)
        rel = r.get("relevance")
        if rel not in VALID_REL:
            e.append(f"nhãn không hợp lệ {rel!r} ở {k}")
        if r.get("review_status") not in VALID_STATUS:
            e.append(f"review_status không hợp lệ {r.get('review_status')!r} ở {k}")
        if rel is None and r.get("review_status") == "reviewed":
            e.append(f"null nhưng status reviewed ở {k}")
        if rel in (0, 1, 2) and r.get("review_status") == "insufficient_context":
            e.append(f"có nhãn nhưng status insufficient_context ở {k}")
        ref = pool_idx.get(k)
        if ref is not None and (r.get("query") or "") != (ref.get("query") or ""):
            e.append(f"query bị đổi ở {k}")
        if ref is not None:
            a = (r.get("title") or "").strip()
            b = (ref.get("title") or "").strip()
            if a and b and a != b:
                e.append(f"title bị đổi ở {k}")
            pa = (r.get("text_preview") or "")
            pb = (ref.get("text_preview") or "")
            if pa and pb:
                short, long_ = (pa, pb) if len(pa) <= len(pb) else (pb, pa)
                if not long_.startswith(short[:min(len(short), 320)]):
                    e.append(f"text_preview bị đổi ở {k}")
        old = merged_idx.get(k)
        # chỉ nhãn ĐÃ CÓ 0/1/2 mới phải giữ nguyên; dòng null cũ được phép chấm lại
        if (old is not None and old.get("relevance") in (0, 1, 2)
                and r.get("relevance") != old.get("relevance")):
            e.append(f"nhãn cũ ({old.get('label_source')}) bị đổi ở {k}")

    rep["relevance"] = {str(v): sum(1 for r in rows if r.get("relevance") == v)
                        for v in (0, 1, 2, None)}
    rep["review_status"] = dict(Counter(str(r.get("review_status")) for r in rows))
    rep["label_source"] = dict(Counter(str(r.get("label_source")) for r in rows))
    rep["new_labels"] = sum(1 for r in rows
                            if r.get("label_source") == NEW_SOURCE and r.get("relevance") in (0, 1, 2))
    rep["still_null_new"] = sum(1 for r in rows
                                if r.get("label_source") == NEW_SOURCE and r.get("relevance") is None)
    rep["complete_case_queries"], rep["queries"] = complete_case_queries(rows)
    rep["null_before"] = sum(1 for r in merged if r.get("relevance") not in (0, 1, 2))
    rep["queries_before_complete"] = complete_case_queries(merged)[0]
    if META.exists():
        meta = json.loads(META.read_text(encoding="utf-8"))
        rep["meta"] = {k: meta.get(k) for k in
                       ("model", "max_preview", "null_before", "null_after",
                        "newly_labeled", "still_null", "preview_before_avg",
                        "preview_after_avg", "preview_longer", "parsed_fail",
                        "complete_case_before", "complete_case_after")}
        if meta.get("null_after") != rep["relevance"].get("None"):
            rep["warnings"].append("meta.null_after != số null trong file")
    rep["PASSED"] = not e
    return rep


def main() -> int:
    rows = load_jsonl(TARGET)
    if not rows:
        print(f"KHÔNG ĐẠT: chưa có {TARGET}")
        return 1
    rep = validate(rows, load_jsonl(MERGED), load_jsonl(POOL))
    REPORT.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"dòng {rep['rows']}/{rep['expected_rows']} | trùng khoá {rep['duplicate_keys']} | "
          f"lạ {rep['unknown_candidates']} | thiếu {rep['missing_candidates']}")
    print(f"nhãn: {rep['relevance']} | status: {rep['review_status']}")
    print(f"nhãn mới xử lý {rep['new_labels']} | còn null trong nhóm mới {rep['still_null_new']}")
    print(f"null: {rep['null_before']} -> {rep['relevance'].get('None')} | query dùng được: "
          f"{rep['queries_before_complete']} -> {rep['complete_case_queries']}/{rep['queries']}")
    print(f"lỗi: {len(rep['errors'])} | cảnh báo: {len(rep['warnings'])}")
    for msg in rep["errors"][:5]:
        print("  -", msg)
    print("KẾT LUẬN:", "ĐẠT" if rep["PASSED"] else "KHÔNG ĐẠT")
    print("báo cáo:", REPORT.relative_to(ROOT))
    return 0 if rep["PASSED"] else 1


if __name__ == "__main__":
    sys.exit(main())

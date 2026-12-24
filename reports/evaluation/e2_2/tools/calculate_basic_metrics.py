"""Metric cơ bản cho báo cáo đồ án (Hit@1/3/5, Precision@5, MRR).

Quy ước: relevant = relevance >= 1; strict = relevance == 2.
Không bootstrap, không CI, không kappa, không nDCG, không sensitivity bounds.

    python reports/evaluation/e2_2/tools/calculate_basic_metrics.py
    python .../calculate_basic_metrics.py --labels silver_judgments/silver_adjudicated.jsonl

Ghi: silver_judgments/basic_metrics.json + e2_2_basic_silver_report.md
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OUT = ROOT / "reports/evaluation/e2_2"
SILVER = OUT / "silver_judgments"
POOL = OUT / "benchmark_v2_pool.jsonl"
LABELS = SILVER / "silver_resolved_simple.jsonl"      # nhãn đã xử lý đủ (nếu có)
META = SILVER / "silver_resolved_simple_meta.json"
RESULT = SILVER / "basic_metrics.json"
REPORT = OUT / "e2_2_basic_silver_report.md"

METHODS = (("dense", "Dense"), ("expansion", "Query Expansion"), ("hybrid", "Hybrid"))
K_MAX = 5


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def key_of(r: dict) -> tuple[str, str]:
    return (r["query_id"], r["candidate_document_id"])


def labels_by_key(rows: list[dict]) -> dict[tuple, int | None]:
    return {key_of(r): r.get("relevance") for r in rows}


def ranked_docs(pool_rows: list[dict], method: str) -> list[dict]:
    """Candidate của một query theo thứ hạng của phương pháp (rank_<method>)."""
    field = f"rank_{method}"
    got = [r for r in pool_rows if r.get(field) is not None]
    return sorted(got, key=lambda r: r[field])


def query_metrics(pool_rows: list[dict], labels: dict, method: str, k: int = K_MAX) -> dict | None:
    """Metric của một query; None nếu candidate chưa có nhãn (không tính)."""
    docs = ranked_docs(pool_rows, method)
    if not docs:
        return None
    rels = []
    for r in docs:
        rel = labels.get(key_of(r), "missing")
        if rel == "missing":
            return None
        rels.append(rel)
    if any(x is None for x in rels):
        return None                                    # query chưa hoàn chỉnh
    rels = [int(x) for x in rels]
    out = {"n_ranked": len(rels)}
    for kk in (1, 3, 5):
        top = rels[:kk]
        out[f"hit@{kk}"] = 1.0 if any(x >= 1 for x in top) else 0.0
        out[f"strict_hit@{kk}"] = 1.0 if any(x >= 2 for x in top) else 0.0
    top5 = rels[:k]
    out["precision@5"] = sum(1 for x in top5 if x >= 1) / len(top5) if top5 else 0.0
    rr = 0.0
    for i, x in enumerate(rels, 1):
        if x >= 1:
            rr = 1.0 / i
            break
    out["mrr"] = rr
    return out


def evaluate(pool: list[dict], labels: dict) -> dict:
    by_query: dict[str, list[dict]] = {}
    for r in pool:
        by_query.setdefault(r["query_id"], []).append(r)

    res: dict = {"methods": {}, "n_queries_total": len(by_query)}
    per_query: dict[str, dict] = {}
    for method, _label in METHODS:
        got = {}
        for qid, rows in by_query.items():
            m = query_metrics(rows, labels, method)
            if m is not None:
                got[qid] = m
        per_query[method] = got
        res["methods"][method] = {k: round(sum(v[k] for v in got.values()) / len(got), 4)
                                  for k in ("hit@1", "hit@3", "hit@5", "strict_hit@1",
                                            "strict_hit@3", "strict_hit@5", "precision@5", "mrr")}
        res["methods"][method]["n_queries"] = len(got)

    common = set.intersection(*[set(per_query[m]) for m, _ in METHODS])
    res["n_queries_complete_case"] = len(common)
    res["complete_case"] = {
        m: {**{k: round(sum(per_query[m][q][k] for q in common) / len(common), 4)
               for k in ("hit@1", "hit@3", "hit@5", "strict_hit@1", "strict_hit@3",
                         "strict_hit@5", "precision@5", "mrr")},
            "n_queries": len(common)}
        for m, _ in METHODS
    }
    res["per_query"] = per_query
    res["n_queries_dropped"] = res["n_queries_total"] - len(common)
    return res


# ---------------- ví dụ đúng/sai ----------------

def examples(pool: list[dict], labels: dict, method: str = "hybrid", n: int = 3) -> dict:
    by_query: dict[str, list[dict]] = {}
    for r in pool:
        by_query.setdefault(r["query_id"], []).append(r)
    good, bad = [], []
    for qid, rows in sorted(by_query.items()):
        docs = ranked_docs(rows, method)
        if not docs:
            continue
        rels = [labels.get(key_of(r), "missing") for r in docs]
        if any(x in ("missing", None) for x in rels):
            continue
        if rels[0] == 2:
            good.append({"query": docs[0]["query"], "title": docs[0]["title"],
                         "doc_id": docs[0]["candidate_document_id"], "rank": 1,
                         "relevance": 2})
        elif all(x == 0 for x in rels[:5]):
            bad.append({"query": docs[0]["query"], "title": docs[0]["title"],
                        "doc_id": docs[0]["candidate_document_id"], "rank": 1,
                        "relevance": 0})
        if len(good) >= n and len(bad) >= n:
            break
    return {"method": method, "good": good[:n], "bad": bad[:n]}


# ---------------- báo cáo ----------------

def fmt_row(label: str, block: dict) -> str:
    return (f"| {label} | {block['hit@1']:.3f} | {block['hit@3']:.3f} | {block['hit@5']:.3f} | "
            f"{block['precision@5']:.3f} | {block['mrr']:.3f} | {block['n_queries']} |")


def build_report(res: dict, meta: dict, ex: dict) -> str:
    cc = res["complete_case"]
    allq = res["methods"]
    best5 = max(cc.items(), key=lambda kv: kv[1]["hit@5"])[0]
    md: list[str] = []
    a = md.append
    a("# E2.2 — Kết quả cơ bản trên nhãn silver đã xử lý\n")
    a(f"- Tạo lúc: {datetime.now().isoformat(timespec='seconds')}")
    a(f"- Nguồn nhãn: `{res.get('labels_file', 'n/a')}` ({res['n_queries_total']} query, "
      f"{meta.get('null_after', 'n/a')} nhãn null còn lại)")
    a("- Nhãn do **AI tạo** (model `%s`), **không có bác sĩ/chuyên gia xác nhận**.\n"
      % meta.get("model", "n/a"))

    a("## 1. Dữ liệu đánh giá\n")
    a(f"- Benchmark: {res['n_queries_total']} câu hỏi tiếng Việt về sức khoẻ trẻ em/phụ nữ.")
    a("- Mỗi câu có 5–12 tài liệu ứng viên (union top-5 của 3 phương pháp).")
    a("- Ba phương pháp so sánh: Dense, Query Expansion, Hybrid.")
    a("- Đánh giá **retrieval** (tài liệu lấy ra có liên quan không), không đánh giá câu trả lời cuối.\n")

    a("## 2. Cách chấm relevance 0/1/2\n")
    a("| mức | ý nghĩa | dùng trong metric |\n|---|---|---|")
    a("| 0 | Không hỗ trợ trả lời (lạc chủ đề, chỉ trùng từ khoá) | không tính là relevant |")
    a("| 1 | Hỗ trợ một phần (bối cảnh, cảnh báo, thông tin phụ) | **relevant** |")
    a("| 2 | Hỗ trợ trực tiếp (đủ để trả lời trọng tâm) | **relevant** (và tính riêng strict) |")
    a("| null | Preview vẫn quá ngắn để quyết định | loại query khỏi metric |\n")

    pending = int(meta.get("null_after") or 0) > 0 and int(meta.get("to_resolve") or 0) == 0
    a("## 3. Các ca còn thiếu ngữ cảnh\n")
    if pending:
        a(f"- Hiện còn **{meta.get('null_after')} candidate** chưa có nhãn (preview 320 ký tự "
          "chưa đủ để chấm).")
        a("- Chưa chấm lại: bước chấm lại một lượt với preview dài hơn đang chờ chạy trên Colab")
        a("  (script `tools/resolve_insufficient_simple.py`, notebook `colab/resolve_simple_colab.ipynb`).")
        a(f"- Vì vậy mọi metric dưới đây chỉ tính trên **{res['n_queries_complete_case']} query** "
          f"đã có đủ nhãn; {res['n_queries_dropped']} query bị loại.")
        a("- Khi có nhãn mới, chạy lại đúng lệnh này với `--labels silver_judgments/silver_resolved_simple.jsonl`.\n")
    if not pending:
        a(f"- Trước: {meta.get('null_before', 'n/a')} candidate `insufficient_context` "
          f"với preview trung bình {meta.get('preview_before_avg', 'n/a')} ký tự (cắt ở 320).")
        a(f"- Chấm lại **một lượt** với preview dài hơn "
          f"(trung bình {meta.get('preview_after_avg', 'n/a')} ký tự, "
          f"tối đa {meta.get('max_preview', 'n/a')}).")
        a(f"- {meta.get('preview_longer', 'n/a')}/{meta.get('to_resolve', 'n/a')} ca có preview dài hơn; "
          "phần còn lại giữ preview cũ vì tài liệu vốn ngắn.")
        a("- Nhãn mới gắn `label_source = ai_silver_resolved_600_preview`; nhãn cũ giữ nguyên nguồn.")
        a("- Không dùng two-pass, không adjudication, không kappa, không bootstrap.\n")
    a("")

    a("## 4. Số nhãn null trước/sau\n")
    a("| | trước | sau |\n|---|---:|---:|")
    a(f"| candidate null | {meta.get('null_before', 'n/a')} | {meta.get('null_after', 'n/a')} |")
    a(f"| candidate đã có nhãn 0/1/2 | {1560 - int(meta.get('null_before', 0))} | "
      f"{1560 - int(meta.get('null_after', 0))} |\n")

    a("## 5. Số query dùng được trước/sau\n")
    a("| | trước | sau |\n|---|---:|---:|")
    a(f"| query dùng được (mọi candidate đã có nhãn) | {meta.get('complete_case_before', 'n/a')} "
      f"| {meta.get('complete_case_after', 'n/a')} |")
    a(f"| query bị loại khỏi metric | {res['n_queries_total'] - int(meta.get('complete_case_before', 0))} "
      f"| {res['n_queries_dropped']} |\n")

    a("## 6–7. Metric cơ bản và so sánh ba phương pháp\n")
    a("Chỉ tính trên các query mà cả ba phương pháp đều có đủ nhãn "
      f"(**{res['n_queries_complete_case']} query**).\n")
    a("| phương pháp | Hit@1 | Hit@3 | Hit@5 | Precision@5 | MRR | số query |")
    a("|---|---:|---:|---:|---:|---:|---:|")
    for method, label in METHODS:
        a(fmt_row(label, cc[method]))
    a("")
    a("Bảng trên toàn bộ query chấm được của từng phương pháp (số query có thể khác nhau):\n")
    a("| phương pháp | Hit@1 | Hit@3 | Hit@5 | Precision@5 | MRR | số query |")
    a("|---|---:|---:|---:|---:|---:|---:|")
    for method, label in METHODS:
        a(fmt_row(label, allq[method]))
    a("")
    a(f"Hit@5 cao nhất trên tập chung: **{dict(METHODS)[best5]}**. "
      "Chênh lệch nhỏ giữa các phương pháp không đủ để kết luận phương pháp nào tốt hơn về mặt y khoa.\n")
    a("Mức 2 (liên quan trực tiếp) — Hit@1 / Hit@3 / Hit@5:\n")
    a("| phương pháp | strict Hit@1 | strict Hit@3 | strict Hit@5 |")
    a("|---|---:|---:|---:|")
    for method, label in METHODS:
        a(f"| {label} | {cc[method]['strict_hit@1']:.3f} | {cc[method]['strict_hit@3']:.3f} "
          f"| {cc[method]['strict_hit@5']:.3f} |")
    a("")

    a(f"## 8. Ví dụ (phương pháp {dict(METHODS)[ex['method']]})\n")
    a("**Đúng tiêu biểu** (tài liệu hạng 1 được chấm 2):\n")
    if ex["good"]:
        a("| câu hỏi | tài liệu hạng 1 | nhãn |\n|---|---|---:|")
        for g in ex["good"]:
            a(f"| {g['query'][:70]} | {g['title'][:70]} | {g['relevance']} |")
    else:
        a("_Không có ví dụ._")
    a("\n**Sai tiêu biểu** (cả top-5 đều bị chấm 0):\n")
    if ex["bad"]:
        a("| câu hỏi | tài liệu hạng 1 | nhãn |\n|---|---|---:|")
        for b in ex["bad"]:
            a(f"| {b['query'][:70]} | {b['title'][:70]} | {b['relevance']} |")
    else:
        a("_Không có ví dụ._")

    a("\n## 9. Giới hạn\n")
    a("- Nhãn **do AI tạo** theo rubric mô tả trong báo cáo; không phải nhãn người.")
    a("- **Không có bác sĩ/chuyên gia y tế** nào kiểm tra hay xác nhận nhãn.")
    a("- Đánh giá **không dùng để chứng minh chatbot an toàn hay chính xác về y khoa**.")
    a("- Chỉ đánh giá retrieval (tài liệu có liên quan), không đánh giá chất lượng câu trả lời cuối.")
    a("- Candidate chỉ là top-5 của ba phương pháp, nên không kết luận được \"kho tri thức không có đáp án\".")
    a(f"- {res['n_queries_dropped']} query còn bị loại vì có candidate null; metric chỉ trên phần chấm được.")
    a("")
    return "\n".join(md) + "\n"


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Metric cơ bản (Hit@k, Precision@5, MRR)")
    ap.add_argument("--labels", type=Path, default=LABELS,
                    help="file nhãn (mặc định silver_resolved_simple.jsonl)")
    ap.add_argument("--out", type=Path, default=RESULT)
    ap.add_argument("--report", type=Path, default=REPORT)
    args = ap.parse_args(argv)

    pool = load_jsonl(POOL)
    labels_path = args.labels if args.labels.is_absolute() else ROOT / args.labels
    rows = load_jsonl(labels_path)
    if not rows:
        raise SystemExit(f"Chưa có {labels_path} — chạy resolve_insufficient_simple.py trước.")
    meta_path = labels_path.with_name(labels_path.name.replace(".jsonl", "_meta.json"))
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    if not meta:                       # chưa chấm lại: dùng số liệu suy ra từ chính file nhãn
        total_queries = len({r["query_id"] for r in rows})
        bad = {r["query_id"] for r in rows if r.get("relevance") not in (0, 1, 2)}
        meta = {"model": "qwen3.5:9b (nhãn silver gốc)", "max_preview": 320,
                "null_before": sum(1 for r in rows if r.get("relevance") not in (0, 1, 2)),
                "null_after": sum(1 for r in rows if r.get("relevance") not in (0, 1, 2)),
                "complete_case_before": total_queries - len(bad),
                "complete_case_after": total_queries - len(bad),
                "to_resolve": 0, "preview_longer": 0,
                "preview_before_avg": round(sum(len(r.get("text_preview") or "")
                                                for r in rows) / len(rows), 1),
                "preview_after_avg": round(sum(len(r.get("text_preview") or "")
                                               for r in rows) / len(rows), 1)}

    labels = labels_by_key(rows)
    res = evaluate(pool, labels)
    res["generated_at"] = datetime.now().isoformat(timespec="seconds")
    try:
        res["labels_file"] = str(labels_path.relative_to(ROOT))
    except ValueError:
        res["labels_file"] = str(labels_path)
    res["labels"] = {str(v): sum(1 for x in labels.values() if x == v) for v in (0, 1, 2, None)}
    ex = examples(pool, labels)
    res["examples"] = ex
    args.out.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    args.report.write_text(build_report(res, meta, ex), encoding="utf-8")

    print(f"query dùng được: {res['n_queries_complete_case']}/{res['n_queries_total']} "
          f"(bỏ {res['n_queries_dropped']})")
    print(f"{'phương pháp':14s} {'Hit@1':>6} {'Hit@3':>6} {'Hit@5':>6} {'P@5':>6} {'MRR':>6}")
    for method, label in METHODS:
        b = res["complete_case"][method]
        print(f"{label:14s} {b['hit@1']:6.3f} {b['hit@3']:6.3f} {b['hit@5']:6.3f} "
              f"{b['precision@5']:6.3f} {b['mrr']:6.3f}")
    print("ghi:", args.out, "|", args.report)
    return 0


if __name__ == "__main__":
    sys.exit(main())

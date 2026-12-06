"""E1 — Kiểm toán chất lượng dữ liệu (chỉ đọc, không sửa dữ liệu).

Chạy:
    .venv/bin/python reports/evaluation/tools/e1_audit.py

Ghi kết quả vào reports/evaluation/: e1_audit_<YYYYmmdd_HHMMSS>.json (số liệu thô)
và in bảng markdown ra stdout để dán vào báo cáo. Không gọi model, không ghi vào
data/, không đụng ChromaDB.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from app.services.data_quality import (  # noqa: E402
    JACCARD_MIN, find_duplicates, norm, shingles,
)
from app.services.topic_taxonomy import FALLBACK_TOPIC, TOPIC_NAMES, tag_topic  # noqa: E402

DATA = ROOT / "data"
OUT = ROOT / "reports/evaluation"

# (tên file, vai trò, trường câu hỏi, trường đáp án/văn bản)
DATASETS = [
    ("data/processed/kb.jsonl", "knowledge_qa", "question", "answer"),
    ("data/processed/kb_merged.jsonl", "knowledge_qa", "question", "answer"),
    ("data/processed/kb_merged_v3.jsonl", "knowledge_qa_runtime", "question", "answer"),
    ("data/processed/kb_chunked.jsonl", "knowledge_chunks", "question", "text"),
    ("data/processed/kb_merged_chunked.jsonl", "knowledge_chunks", "question", "text"),
    ("data/processed/kb_merged_v3_chunked.jsonl", "knowledge_chunks", "question", "text"),
    ("data/processed/kb_drugs_full.jsonl", "knowledge_qa_drugs", "question", "answer"),
    ("data/processed/kb_vinmec.jsonl", "knowledge_qa", "question", "answer"),
    ("data/processed/kb_vinmec_2.jsonl", "knowledge_qa", "question", "answer"),
    ("data/processed/eval.jsonl", "evaluation_qa", "question", "answer"),
    ("data/processed/eval_noisy.jsonl", "evaluation_noise", "original", "noisy"),
    ("data/sources/eval_answers_50.jsonl", "evaluation_curated50", "question", ""),
    ("data/sources/red_flags.jsonl", "safety_rules", "pattern", "reply"),
    ("data/processed/ner_train.jsonl", "ner", "", ""),
    ("data/processed/ner_dev.jsonl", "ner", "", ""),
    ("data/processed/ner_test.jsonl", "ner", "", ""),
]

URL_RE = re.compile(r"^https?://[^\s/$.?#].[^\s]*$", re.I)
ADMIN_MARK = re.compile(
    r"bài viết (?:bởi|được)|nguồn tham khảo|được (?:bác sĩ|chuyên gia)|"
    r"theo dõi tờ|biên tập|kiểm duyệt", re.I)


def rows_of(path: Path) -> list[dict]:
    out = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                out.append(json.loads(line))
    return out


def url_ok(u: str) -> bool:
    return bool(URL_RE.match((u or "").strip()))


def bucket(n: int) -> str:
    if n < 100:
        return "<100"
    if n < 300:
        return "100-300"
    if n < 1000:
        return "300-1000"
    if n < 2000:
        return "1000-2000"
    return ">2000"


def near_stats(texts: list[str], limit: int = 0) -> tuple[int, int]:
    """(số nhóm gần trùng, số dòng trong các nhóm đó) — dùng đúng hàm production."""
    rows = [{"question": t} for t in (texts[:limit] if limit else texts)]
    groups, _pairs = find_duplicates(rows)
    return len(groups), sum(len(v) for v in groups.values())


def audit_qa(path: Path, role: str, qkey: str, akey: str) -> dict:
    rows = rows_of(path)
    questions = [str(r.get(qkey) or "").strip() for r in rows] if qkey else []
    answers = [str(r.get(akey) or "").strip() for r in rows] if akey else []
    links = [str(r.get("link") or "").strip() for r in rows]
    sources = Counter(str(r.get("source") or "") or "(trống)" for r in rows)

    q_norm = [norm(q) for q in questions]
    ex_q = Counter(q_norm)
    exact_dups = sum(c - 1 for c in ex_q.values() if c > 1)
    dup_questions = {q: c for q, c in ex_q.items() if c > 1 and q}

    answer_dups = Counter(norm(a) for a in answers if norm(a))
    repeat_answers = sum(c - 1 for c in answer_dups.values() if c > 1)

    n_link = sum(1 for l in links if l)
    bad_url = [l for l in links if l and not url_ok(l)]
    link_dup = Counter(l.rstrip("/") for l in links if l)
    shared_links = sum(c - 1 for c in link_dup.values() if c > 1)

    n_ans = len([a for a in answers if a])
    lb = Counter(bucket(len(a)) for a in answers if a)
    short = [a for a in answers if a and len(a) < 100]
    admin_tail = sum(1 for a in answers if a and ADMIN_MARK.search(a[-300:]))
    no_source = sum(1 for r, l in zip(rows, links) if not l)

    topics = Counter(tag_topic(q, a) for q, a in zip(questions, answers)) if qkey else Counter()

    near_groups, near_rows = (0, 0)
    if qkey:
        near_groups, near_rows = near_stats(questions)

    # Nhóm gần trùng mà đáp án khác nhau: dấu hiệu mâu thuẫn / trùng câu khác ý.
    conflict = 0
    if qkey and akey:
        from app.services.data_quality import pick_keeper  # noqa: F401  (giữ API đồng bộ)
        g, _ = find_duplicates(rows)
        for ids in g.values():
            vals = {norm(answers[i]) for i in ids}
            if len(vals) > 1:
                conflict += 1

    return {
        "file": str(path.relative_to(ROOT)),
        "role": role,
        "bytes": path.stat().st_size,
        "rows": len(rows),
        "questions": len({q for q in q_norm if q}),
        "documents": len({l.rstrip("/") for l in links if l}),
        "sources": dict(sources.most_common()),
        "with_link": n_link,
        "without_link": len(rows) - n_link,
        "bad_url": len(bad_url),
        "shared_links_rows": shared_links,
        "unique_links": len({l.rstrip("/") for l in links if l}),
        "exact_dup_questions": exact_dups,
        "near_groups": near_groups,
        "near_rows": near_rows,
        "near_conflict_groups": conflict,
        "answers": n_ans,
        "answer_len": {k: lb.get(k, 0) for k in ("<100", "100-300", "300-1000", "1000-2000", ">2000")},
        "empty_answers": len(rows) - n_ans,
        "short_answer_sample": [s[:100] for s in short[:3]],
        "admin_tail_answers": admin_tail,
        "repeat_answers": repeat_answers,
        "no_source_rows": no_source,
        "topics": {k: topics.get(k, 0) for k in TOPIC_NAMES if topics.get(k)},
    }


def audit_ner(path: Path) -> dict:
    rows = rows_of(path)
    labels = Counter()
    lens = []
    for r in rows:
        lens.append(len(r.get("tokens") or []))
        labels.update(r.get("labels") or [])
    avg = sum(lens) / len(lens) if lens else 0
    return {
        "file": str(path.relative_to(ROOT)),
        "rows": len(rows),
        "avg_tokens": round(avg, 1),
        "labels": dict(labels.most_common()),
    }


def leakage() -> dict:
    kb = rows_of(DATA / "processed/kb_merged_v3.jsonl")
    ev = rows_of(DATA / "processed/eval.jsonl")
    kbq = {norm(r.get("question")) for r in kb}
    kbl = {str(r.get("link") or "").strip().rstrip("/") for r in kb if r.get("link")}
    evq = [norm(r.get("question")) for r in ev]
    # Trùng gần giữa eval và KB: lấy mẫu 800 câu eval để giữ thời gian chạy thấp.
    sample = [{"question": q} for q in evq[:800]]
    groups, _ = find_duplicates(sample)
    near = sum(len(v) for v in groups.values())
    near_hits = []
    for ids in groups.values():
        q0 = evq[ids[0]]
        if len(q0.split()) >= 4:
            sh = shingles(q0)
            for kq in kbq:
                s2 = shingles(kq)
                if s2 and len(sh & s2) / len(sh | s2) >= JACCARD_MIN:
                    near_hits.append(q0)
                    break
    ner_train = rows_of(DATA / "processed/ner_train.jsonl")
    kb_norm = "\n".join(kbq)
    ner_hits = 0
    for r in ner_train[:300]:
        toks = r.get("tokens") or []
        phrase = norm(" ".join(toks[:12]))
        if phrase and phrase in kb_norm:
            ner_hits += 1
    return {
        "eval_rows": len(ev),
        "eval_question_in_kb": sum(1 for q in evq if q in kbq),
        "eval_link_in_kb": sum(1 for r in ev if str(r.get("link") or "").strip().rstrip("/") in kbl),
        "eval_near_groups_in_800": len(groups),
        "eval_near_rows_in_800": near,
        "eval_near_kb_hits_in_800": len(near_hits),
        "ner_train_prefix_in_kb_300": ner_hits,
    }


def runtime_collections() -> dict:
    sys.path.insert(0, str(ROOT))
    from app.services import kb_store  # noqa: E402

    out = {}
    for kind in ("kb", "ency"):
        src, name = kb_store.config(kind)
        out[kind] = {"name": name, "source": src,
                     "embed_model_pointer": kb_store.active_embed_model(kind)}
    try:
        import chromadb
        client = chromadb.PersistentClient(path=kb_store.DB_PATH)
        out["collections"] = {c.name: c.count() for c in client.list_collections()}
    except Exception as exc:  # pragma: no cover - chỉ để báo cáo
        out["collections"] = {"error": f"{type(exc).__name__}: {exc}"}
    out["embed_model_env"] = kb_store.EMBED_MODEL
    out["embed_stamp"] = (kb_store.EMBED_STAMP.read_text(encoding="utf-8").strip()
                          if kb_store.EMBED_STAMP.exists() else "")
    return out


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    result: dict = {"generated_at": datetime.now().isoformat(timespec="seconds"),
                    "datasets": [], "ner": [], "leakage": leakage(),
                    "runtime": runtime_collections()}

    for rel, role, qk, ak in DATASETS:
        path = ROOT / rel
        if not path.exists():
            result["datasets"].append({"file": rel, "missing": True})
            continue
        if role == "ner":
            result["ner"].append(audit_ner(path))
        else:
            result["datasets"].append(audit_qa(path, role, qk, ak))
        print(f"  xong {rel}", flush=True)

    out = OUT / f"e1_audit_{stamp}.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nĐã ghi {out.relative_to(ROOT)}")
    print("\n| Dataset | Dòng | Câu hỏi | Tài liệu (link) | Có nguồn | Thiếu nguồn | Trùng khít | Gần trùng (nhóm) | Ngắn <100 | Rỗng |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for d in result["datasets"]:
        if d.get("missing"):
            print(f"| {d['file']} | (không tồn tại) | | | | | | | | |")
            continue
        print(f"| {d['file']} | {d['rows']} | {d['questions']} | {d['documents']} | "
              f"{d['with_link']} | {d['without_link']} | {d['exact_dup_questions']} | "
              f"{d['near_groups']} | {d['answer_len']['<100']} | {d['empty_answers']} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

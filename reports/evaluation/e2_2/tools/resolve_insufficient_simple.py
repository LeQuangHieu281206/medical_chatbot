"""Chấm lại MỘT lượt các candidate còn relevance=null (insufficient_context).

Bản đơn giản cho đồ án: một lượt AI, preview dài hơn (tối đa 600 ký tự), không
two-pass, không adjudication, không bootstrap/kappa/CI. Không sửa file cũ:
- vào:  silver_judgments/silver_adjudicated.jsonl
- ra :  silver_judgments/silver_resolved_simple.jsonl (+ _meta.json)

Chỉ dùng dữ liệu trong repository (pool + preview sẵn có). Không gọi ChromaDB.

    python reports/evaluation/e2_2/tools/resolve_insufficient_simple.py --dry-run
    python .../resolve_insufficient_simple.py --model qwen3.5:4b
    python .../resolve_insufficient_simple.py --selftest
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OUT = ROOT / "reports/evaluation/e2_2"
SILVER = OUT / "silver_judgments"
MERGED = SILVER / "silver_adjudicated.jsonl"
POOL = OUT / "benchmark_v2_pool.jsonl"
TARGET = SILVER / "silver_resolved_simple.jsonl"
META = SILVER / "silver_resolved_simple_meta.json"

MODEL = "qwen3.5:4b"
MAX_PREVIEW = 600
SEED = 101
TEMPERATURE = 0.0
PROMPT_VERSION = "e2.2-resolve-prompt-v1"
RUBRIC_VERSION = "e2.2-resolve-rubric-v1"
OLLAMA = "http://127.0.0.1:11434/api/generate"
NEW_SOURCE = "ai_silver_resolved_600_preview"
NUM_PREDICT = 120

RUBRIC_TEXT = """0 = KHÔNG hỗ trợ trả lời: lạc chủ đề, chỉ trùng từ khoá, nói về bệnh/tình huống/đối tượng khác.
1 = HỖ TRỢ MỘT PHẦN: có liên quan, cung cấp bối cảnh/cảnh báo/thông tin phụ, nhưng chưa trả lời trực tiếp trọng tâm.
2 = HỖ TRỢ TRỰC TIẾP: giải quyết câu hỏi hoặc phần cốt lõi, đủ thông tin để hình thành câu trả lời.
x = VẪN THIẾU NGỮ CẢNH: preview vẫn quá ngắn/mơ hồ để quyết định (KHÔNG ép thành 0).
Chỉ dựa vào nội dung tài liệu, không dùng kiến thức y khoa bên ngoài, không đánh giá đúng/sai y khoa."""


# ---------------- io ----------------

def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def rel_path(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------- chọn dòng cần chấm lại ----------------

def key_of(r: dict) -> tuple[str, str]:
    return (r["query_id"], r["candidate_document_id"])


def needs_resolve(r: dict) -> bool:
    """Chỉ dòng chưa có nhãn 0/1/2."""
    return r.get("relevance") not in (0, 1, 2)


def preview_index(pool: list[dict]) -> dict[tuple, dict]:
    """(query_id, doc_id) -> {text_preview, text_chars} lấy từ pool (không đụng ChromaDB)."""
    return {key_of(r): {"text_preview": r.get("text_preview") or "",
                        "text_chars": r.get("text_chars") or len(r.get("text_preview") or "")}
            for r in pool}


def preview_for(row: dict, idx: dict, max_preview: int) -> tuple[str, int]:
    """Preview dài nhất có trong repo cho cặp này (pool 600 > merged 320)."""
    pool_rec = idx.get(key_of(row)) or {}
    pool_text = (pool_rec.get("text_preview") or "").strip()
    old_text = (row.get("text_preview") or "").strip()
    text = pool_text if len(pool_text) > len(old_text) else old_text
    return text[:max_preview], int(pool_rec.get("text_chars") or 0)


def complete_case_queries(rows: list[dict]) -> int:
    """Query dùng được = mọi candidate của query đã có nhãn 0/1/2."""
    bad: set[str] = set()
    for r in rows:
        if needs_resolve(r):
            bad.add(r["query_id"])
    total = len({r["query_id"] for r in rows})
    return total - len(bad)


# ---------------- prompt + parse ----------------

def build_prompt(row: dict, preview: str) -> str:
    """Chấm mù: chỉ query, title, preview (không retrieved_by/rank/score)."""
    return (
        "Chấm mức độ tài liệu giúp trả lời câu hỏi.\n"
        f"{RUBRIC_TEXT}\n\n"
        f"CÂU HỎI: {row.get('query') or ''}\n"
        f"TIÊU ĐỀ: {row.get('title') or '-'}\n"
        f"TÀI LIỆU: {preview or '-'}\n\n"
        'Chỉ trả JSON, không giải thích thêm: '
        '{"r": 0|1|2|"x", "y": "lý do ngắn gọn"}'
    )


_REL_MAP = {"0": 0, "1": 1, "2": 2, "x": None}


def parse_label(text: str) -> dict:
    """Đọc relevance từ output model. Chấp nhận JSON (kể cả object phẳng) và dòng văn bản."""
    rel = "MISSING"
    reason = ""
    raw = (text or "").strip()

    def from_obj(obj: dict) -> bool:
        nonlocal rel, reason
        if not isinstance(obj, dict):
            return False
        val = obj.get("r", obj.get("relevance"))
        if val is None:
            return False
        rel = str(val).strip().lower()
        reason = str(obj.get("y", obj.get("reason")) or "").strip()[:200]
        return True

    for candidate in re.findall(r"\{[^{}]*\}", raw):
        try:
            obj = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if from_obj(obj):
            break
    if rel == "MISSING":
        m = re.search(r"\b(r|relevance)\b\s*[:=]\s*\"?([0-2x])\"?", raw, re.I)
        if m:
            rel = m.group(2).lower()

    if rel not in _REL_MAP:
        return {"relevance": None, "review_status": "insufficient_context",
                "reason": f"output không đọc được: {raw[:60]}", "parsed": False}
    relevance = _REL_MAP[rel]
    status = "insufficient_context" if relevance is None else "reviewed"
    return {"relevance": relevance, "review_status": status,
            "reason": reason or ("preview vẫn thiếu ngữ cảnh" if relevance is None else ""),
            "parsed": True}


def call_model(model: str, prompt: str, seed: int, temperature: float,
               num_predict: int = NUM_PREDICT) -> str:
    body = json.dumps({"model": model, "prompt": prompt, "stream": False,
                       "think": False, "keep_alive": "2h",
                       "options": {"temperature": temperature, "seed": seed,
                                   "num_predict": num_predict}}).encode()
    req = urllib.request.Request(OLLAMA, data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=600) as resp:
            return (json.loads(resp.read().decode()).get("response") or "").strip()
    except urllib.error.HTTPError as exc:            # model chưa pull
        detail = exc.read().decode("utf-8", "replace")[:200]
        raise SystemExit(f"Ollama lỗi {exc.code} cho model '{model}': {detail}")
    except urllib.error.URLError as exc:
        raise SystemExit(f"Không gọi được Ollama: {exc}. Chạy 'ollama serve' rồi thử lại.")


def model_available(model: str) -> bool:
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=5) as resp:
            names = {m.get("name") for m in json.loads(resp.read().decode()).get("models", [])}
        return model in names
    except (urllib.error.URLError, KeyError, json.JSONDecodeError):
        return False


# ---------------- chấm lại ----------------

def resolve(rows: list[dict], pool_idx: dict, model: str, max_preview: int = MAX_PREVIEW,
            limit: int | None = None, judge=None, retry=None,
            progress=None) -> tuple[list[dict], dict]:
    """Chấm lại các dòng null; trả (1560 dòng mới, thống kê)."""
    judge = judge or (lambda prompt: call_model(model, prompt, SEED, TEMPERATURE))
    retry = retry or (lambda prompt: call_model(model, prompt, SEED + 1, 0.2))
    todo = [r for r in rows if needs_resolve(r)]
    if limit is not None:
        todo = todo[:limit]
    stats = {"model": model, "max_preview": max_preview, "to_resolve": len(todo),
             "preview_longer": 0, "preview_same": 0, "preview_before_avg": 0,
             "preview_after_avg": 0, "parsed_fail": 0}
    labels: dict[tuple, dict] = {}
    before_len = after_len = 0
    for i, row in enumerate(todo, 1):
        preview, _chars = preview_for(row, pool_idx, max_preview)
        before_len += len((row.get("text_preview") or ""))
        after_len += len(preview)
        if len(preview) > len((row.get("text_preview") or "")):
            stats["preview_longer"] += 1
        else:
            stats["preview_same"] += 1
        prompt = build_prompt(row, preview)
        got = parse_label(judge(prompt))
        if not got["parsed"]:                    # thử lại 1 lần, không ép nhãn
            got = parse_label(retry(prompt))
        if not got["parsed"]:
            stats["parsed_fail"] += 1
        labels[key_of(row)] = {**got, "preview_chars": len(preview)}
        if progress and (i % 25 == 0 or i == len(todo)):
            progress(i, len(todo), got["relevance"])
    if todo:
        stats["preview_before_avg"] = round(before_len / len(todo), 1)
        stats["preview_after_avg"] = round(after_len / len(todo), 1)

    stamp = datetime.now().isoformat(timespec="seconds")
    out: list[dict] = []
    for row in rows:
        k = key_of(row)
        new = dict(row)
        if k in labels:
            got = labels[k]
            new["relevance"] = got["relevance"]
            new["review_status"] = got["review_status"]
            new["review_note"] = (got["reason"] or "")[:300]
            new["label_source"] = NEW_SOURCE
            new["resolved_model"] = model
            new["resolved_at"] = stamp
            new["resolved_preview_chars"] = got["preview_chars"]
        out.append(new)
    stats.update({
        "null_before": sum(1 for r in rows if needs_resolve(r)),
        "null_after": sum(1 for r in out if needs_resolve(r)),
        "newly_labeled": sum(1 for r in out
                              if r.get("label_source") == NEW_SOURCE and not needs_resolve(r)),
        "still_null": sum(1 for r in out
                          if r.get("label_source") == NEW_SOURCE and needs_resolve(r)),
        "complete_case_before": complete_case_queries(rows),
        "complete_case_after": complete_case_queries(out),
        "queries": len({r["query_id"] for r in out}),
        "relevance_after": {str(v): sum(1 for r in out if r.get("relevance") == v)
                            for v in (0, 1, 2, None)},
        "resolved_at": stamp,
        "prompt_version": PROMPT_VERSION,
        "rubric_version": RUBRIC_VERSION,
        "seed": SEED,
        "temperature": TEMPERATURE,
        "input": rel_path(MERGED),
        "input_sha256": sha256_file(MERGED),
        "pool": rel_path(POOL),
        "output": rel_path(TARGET),
    })
    return out, stats


# ---------------- selftest ----------------

def _selftest() -> int:
    cases = [
        ('{"r":2,"s":"reviewed","y":"trả lời trực tiếp"}', 2, "reviewed"),
        ('```json\n{"r":0,"s":"reviewed","y":"lạc đề"}\n```', 0, "reviewed"),
        ('{"relevance":1,"status":"reviewed"}', 1, "reviewed"),
        ('{"r":"x","s":"insufficient_context"}', None, "insufficient_context"),
        ('r: 2\ns: reviewed', 2, "reviewed"),
        ("tài liệu này không liên quan", None, "insufficient_context"),
    ]
    bad = 0
    for text, rel, status in cases:
        got = parse_label(text)
        if got["relevance"] != rel or got["review_status"] != status:
            bad += 1
            print(f"  SAI: {text!r} -> {got}")
    # pipeline giả: 3 dòng, 1 dòng null được chấm lại
    rows = [
        {"query_id": "Q1", "candidate_document_id": "d1", "query": "q", "title": "t",
         "text_preview": "ngắn", "relevance": 2, "review_status": "reviewed",
         "label_source": "ai_silver_agreed"},
        {"query_id": "Q1", "candidate_document_id": "d2", "query": "q", "title": "t",
         "text_preview": "ngắn", "relevance": None, "review_status": "insufficient_context",
         "label_source": "ai_silver_adjudicated"},
    ]
    pool = [{"query_id": "Q1", "candidate_document_id": "d2", "text_preview": "dài hơn " * 30,
             "text_chars": 400}]
    out, stats = resolve(rows, preview_index(pool), "fake", judge=lambda p: '{"r":1,"s":"reviewed"}')
    if out[1]["relevance"] != 1 or out[1]["label_source"] != NEW_SOURCE:
        bad += 1
        print(f"  SAI pipeline: {out[1]}")
    if stats["null_after"] != 0 or stats["complete_case_after"] != 1:
        bad += 1
        print(f"  SAI stats: {stats}")
    if out[0]["relevance"] != 2 or out[0]["label_source"] != "ai_silver_agreed":
        bad += 1
        print("  SAI: dòng đã có nhãn bị đổi")
    print("selftest:", "ĐẠT" if bad == 0 else f"THẤT BẠI ({bad} lỗi)")
    return 0 if bad == 0 else 1


# ---------------- main ----------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--max-preview", type=int, default=MAX_PREVIEW)
    ap.add_argument("--limit", type=int, default=None, help="chỉ chấm N dòng đầu (thử nghiệm)")
    ap.add_argument("--dry-run", action="store_true", help="chỉ in thống kê, không gọi model")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return _selftest()

    rows = load_jsonl(MERGED)
    if not rows:
        raise SystemExit(f"Không thấy {rel_path(MERGED)}")
    pool_idx = preview_index(load_jsonl(POOL))
    todo = [r for r in rows if needs_resolve(r)]
    print(f"đầu vào: {len(rows)} dòng | null trước: {len(todo)} | "
          f"query complete-case: {complete_case_queries(rows)}")

    if args.dry_run:
        lens_before = [len(r.get("text_preview") or "") for r in todo]
        lens_after = [len(preview_for(r, pool_idx, args.max_preview)[0]) for r in todo]
        longer = sum(1 for a, b in zip(lens_before, lens_after) if b > a)
        print(f"  preview dài hơn: {longer}/{len(todo)} | còn lại dùng preview cũ: "
              f"{len(todo) - longer}")
        print(f"  độ dài TB trước: {sum(lens_before)/max(1,len(lens_before)):.1f} | "
              f"sau: {sum(lens_after)/max(1,len(lens_after)):.1f}")
        print("dry-run: không ghi file, không gọi model")
        return 0

    if not model_available(args.model):
        raise SystemExit(f"Model '{args.model}' chưa có trong Ollama. "
                         f"Chạy: ollama pull {args.model}")

    if TARGET.exists():                    # không ghi đè: giữ 1 bản backup
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup = TARGET.with_name(f"{TARGET.name}.bak.{stamp}")
        backup.write_bytes(TARGET.read_bytes())
        print(f"đã backup file cũ -> {rel_path(backup)}")

    started = time.time()

    def progress(done: int, total: int, rel) -> None:
        print(f"  {done}/{total} | nhãn gần nhất: {rel} | {time.time() - started:.0f}s")

    out, stats = resolve(rows, pool_idx, args.model, args.max_preview,
                         limit=args.limit, progress=progress)
    write_jsonl(TARGET, out)
    write_json(META, stats)

    print(f"\nnhãn cuối: {stats['relevance_after']}")
    print(f"null: {stats['null_before']} -> {stats['null_after']} "
          f"(mới xử lý {stats['newly_labeled']}, còn thiếu {stats['still_null']})")
    print(f"query complete-case: {stats['complete_case_before']}/{stats['queries']} -> "
          f"{stats['complete_case_after']}/{stats['queries']}")
    print(f"preview TB: {stats['preview_before_avg']} -> {stats['preview_after_avg']} ký tự "
          f"(dài hơn ở {stats['preview_longer']}/{stats['to_resolve']} ca)")
    print(f"ghi: {rel_path(TARGET)} | {rel_path(META)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

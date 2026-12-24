"""E2.2-D — Chọn benchmark retrieval v2 (150–200 câu) từ nguồn độc lập với KB.

Nguyên tắc:
- Nguồn query: `data/processed/eval.jsonl` — câu hỏi thật của người bệnh, **không**
  nằm trong KB (đã kiểm tra ở E1/E2), không lấy câu hỏi từ KB.
- Không sinh câu hỏi bằng LLM.
- Loại mọi câu trùng khít hoặc gần trùng với: câu hỏi trong KB, benchmark v1 (150
  câu), bộ H+T (50 câu), và giữa các ứng viên với nhau.
- Phân tầng theo loại câu hỏi (ưu tiên oversample thuốc, cấp cứu, thai sản, tâm
  thần), dùng `tag_topic` của dự án làm nhãn phụ.
- Không điền relevance: mọi câu ở trạng thái `needs_review` cho tới khi có người
  đánh giá tài liệu (pooled judgment).

Chạy:
    .venv/bin/python reports/evaluation/e2_2/tools/prepare_benchmark.py
Ghi: reports/evaluation/e2_2/benchmark_v2.jsonl, benchmark_v2_meta.json
"""
from __future__ import annotations

import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from app.services.data_quality import find_duplicates, norm  # noqa: E402
from app.services.topic_taxonomy import tag_topic  # noqa: E402

OUT = ROOT / "reports/evaluation/e2_2"
EVAL = ROOT / "data/processed/eval.jsonl"
KB = ROOT / "data/processed/kb_merged_v3.jsonl"
V1 = ROOT / "reports/evaluation/benchmark_v1.jsonl"
H50 = ROOT / "data/sources/eval_answers_50.jsonl"
SEED = 42
MAX_Q = 480          # giới hạn API của production là 500 ký tự

# Thứ tự ưu tiên: câu cấp cứu/thuốc phải được nhận đúng nhóm dù có từ "trẻ".
RULES = [
    ("cap_cuu", r"cấp cứu|ngừng tim|ngừng thở|co giật|đột quỵ|nhồi máu|đau ngực dữ dội|"
                r"khó thở nặng|ngất|chảy máu nhiều|sơ cứu|hóc|bỏng|đuối nước|ngộ độc"),
    ("thuoc", r"\bthuốc\b|kháng sinh|paracetamol|ibuprofen|aspirin|vitamin|tương tác thuốc|"
              r"tác dụng phụ|\bliều\b|men tiêu hoá|thuốc tránh thai|thuốc giảm đau|"
              r"nhỏ mắt|thuốc xịt|dược"),
    ("tam_than", r"trầm cảm|lo âu|hoảng loạn|stress|mất ngủ|tâm thần|tự tử|buồn chán|"
                 r"rối loạn cảm xúc|tự kỷ|tâm lý"),
    ("thai_san", r"mang thai|thai nhi|\bbầu\b|sau sinh|vô sinh|hiếm muộn|kinh nguyệt|"
                 r"buồng trứng|tử cung|\bivf\b|\biui\b|tránh thai|sảy thai|chuyển phôi|"
                 r"niêm mạc|đặt vòng"),
    ("nhi_khoa", r"\btrẻ\b|\bbé\b|sơ sinh|\bnhi\b|mọc răng|bú mẹ|trẻ em|con tôi|con em|cháu"),
    ("dinh_duong", r"dinh dưỡng|chế độ ăn|thực phẩm|ăn uống|giảm cân|béo phì|\bsữa\b|"
                   r"canxi|chất xơ|thực đơn"),
    ("tiem_chung", r"vaccine|vắc xin|vắc-xin|tiêm phòng|tiêm chủng|tiêm mũi|mũi tiêm|tiêm ngừa"),
    ("mo_ho", r"^tôi bị ốm\b|^tôi thấy mệt\b|^tôi mệt\b|^tôi không khoẻ|^tôi hơi"),
]

# Mục tiêu phân tầng (định hướng; thực tế phụ thuộc dữ liệu có).
QUOTA = {
    "trieu_chung_benh": 35,
    "thuoc": 30,
    "nhi_khoa": 25,
    "tiem_chung": 18,
    "thai_san": 17,
    "dinh_duong": 12,
    "cap_cuu": 16,
    "tam_than": 15,
    "mo_ho": 8,
}


def stratum_of(question: str) -> str:
    for name, rx in RULES:
        if re.search(rx, question, re.I):
            return name
    return "trieu_chung_benh"


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def main() -> int:
    ev = load_jsonl(EVAL)
    kb_q = [norm(r.get("question")) for r in load_jsonl(KB)]
    v1_q = {norm(r["query"]) for r in load_jsonl(V1)}
    h50_q = {norm(r["question"]) for r in load_jsonl(H50)}

    candidates = []
    for idx, r in enumerate(ev):
        q = (r.get("question") or "").strip()
        if not q or len(q) > MAX_Q:
            continue
        candidates.append({"query": q, "source_index": idx, "stratum": stratum_of(q),
                           "tag_topic": tag_topic(q, r.get("answer", "")),
                           "source": r.get("source", "")})

    # 1) Bỏ câu đã dùng ở benchmark v1 / bộ 50 (khớp khít sau chuẩn hoá).
    before = len(candidates)
    candidates = [c for c in candidates if norm(c["query"]) not in v1_q
                  and norm(c["query"]) not in h50_q]
    removed_used_before = before - len(candidates)

    # 2) Bỏ câu trùng/gần trùng câu hỏi trong KB (chống rò rỉ).
    texts = kb_q + [norm(c["query"]) for c in candidates]
    groups, _ = find_duplicates([{"question": t} for t in texts])
    n_kb = len(kb_q)
    leaked = set()
    cross = 0
    for ids in groups.values():
        in_kb = [i for i in ids if i < n_kb]
        in_cand = [i for i in ids if i >= n_kb]
        if in_kb and in_cand:
            cross += 1
            leaked.update(i - n_kb for i in in_cand)
    candidates = [c for i, c in enumerate(candidates) if i not in leaked]
    removed_kb_leak = len(leaked)

    # 3) Bỏ câu gần trùng nhau trong cùng tập ứng viên (giữ câu đầu theo thứ tự id).
    texts = [norm(c["query"]) for c in candidates]
    groups, _ = find_duplicates([{"question": t} for t in texts])
    drop = set()
    for ids in groups.values():
        keep = min(ids)
        drop.update(i for i in ids if i != keep)
    candidates = [c for i, c in enumerate(candidates) if i not in drop]
    removed_internal = len(drop)

    # 4) Lấy mẫu phân tầng, seed cố định.
    rng = random.Random(SEED)
    by_stratum: dict[str, list] = defaultdict(list)
    for c in candidates:
        by_stratum[c["stratum"]].append(c)
    picked, shortfall = [], {}
    for stratum, quota in QUOTA.items():
        pool = sorted(by_stratum.get(stratum, []), key=lambda x: x["query"])
        rng.shuffle(pool)
        take = pool[:quota]
        if len(take) < quota:
            shortfall[stratum] = quota - len(take)
        picked.extend(take)
    picked.sort(key=lambda c: (c["stratum"], c["query"]))
    for i, c in enumerate(picked, 1):
        c["query_id"] = f"E2V2_{i:03d}"

    bench = [{
        "query_id": c["query_id"],
        "query": c["query"],
        "stratum": c["stratum"],
        "tag_topic": c["tag_topic"],
        "source": f"data/processed/eval.jsonl#{c['source_index']}",
        "eval_source": c["source"],
        "relevance_status": "needs_review",
        "label_method": "pooled_judgment",
    } for c in picked]

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "benchmark_v2.jsonl").write_text(
        "".join(json.dumps(b, ensure_ascii=False) + "\n" for b in bench), encoding="utf-8")

    actual = Counter(b["stratum"] for b in bench)
    meta = {
        "benchmark": "benchmark_v2",
        "version": 2,
        "generated_from": "data/processed/eval.jsonl",
        "seed": SEED,
        "max_query_chars": MAX_Q,
        "size": len(bench),
        "quota_target": QUOTA,
        "quota_actual": dict(actual),
        "shortfall": shortfall,
        "pool_after_filters": len(candidates),
        "removed": {
            "used_in_benchmark_v1_or_H50": removed_used_before,
            "near_duplicate_of_kb": removed_kb_leak,
            "near_duplicate_within_candidates": removed_internal,
        },
        "leakage_check": {
            "kb_candidate_shared_components": cross,
            "note": "câu nằm cùng thành phần gần trùng với câu hỏi KB đã bị loại",
        },
        "relevance": {
            "status": "needs_review",
            "method": "pooled judgment do người đọc nội dung tài liệu, thang 0/1/2",
            "official_metrics_available": False,
        },
        "tag_topic_distribution": dict(Counter(b["tag_topic"] for b in bench)),
        "notes": [
            "Không câu nào lấy từ KB; mọi câu đã lọc trùng khít/gần trùng với KB, "
            "benchmark v1 và bộ H+T.",
            "Nhóm 'mo_ho' thiếu nguồn độc lập nên số lượng thực tế thấp hơn mục tiêu.",
        ],
        "generated_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
    }
    (OUT / "benchmark_v2_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"benchmark_v2: {len(bench)} câu | pool sau lọc: {len(candidates)}")
    print("phân tầng:", dict(actual))
    print("loại:", meta["removed"])
    print(f"Đã ghi {OUT.relative_to(ROOT)}/benchmark_v2.jsonl")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

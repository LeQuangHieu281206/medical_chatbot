"""E2 — Trích 20 ca phân tích lỗi từ kết quả đã chạy (không truy vấn lại).

    .venv/bin/python reports/evaluation/tools/e2_error_cases.py

In bảng markdown: 10 ca đúng, 5 ca sai, 5 ca không có tài liệu phù hợp.
"""
from __future__ import annotations

import glob
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "reports/evaluation/tools"))

from app.services.data_quality import norm  # noqa: E402
from e2_analyze import STOP, title_matches, topic_tokens  # noqa: E402

OUT = ROOT / "reports/evaluation"


def relevance(r: dict, d: dict) -> bool:
    if r["tier"] == "P":
        return d["link"].rstrip("/") in {l.rstrip("/") for l in r["relevant_links"]}
    return title_matches(r["tier"], r, d["title"])


def load(pattern: str, key: str) -> list[dict]:
    files = sorted(glob.glob(str(OUT / pattern)), key=lambda p: Path(p).stat().st_mtime)
    for f in reversed(files):
        rows = [json.loads(l) for l in Path(f).read_text(encoding="utf-8").splitlines() if l.strip()]
        if rows and rows[0]["config"] == key:
            return rows
    return []


def main() -> int:
    rows = load("e2_runs_hybrid_C_*.jsonl", "C")
    if not rows:
        print("chưa có kết quả hybrid")
        return 1

    right, wrong, nodoc = [], [], []
    for r in rows:
        flags = [relevance(r, d) for d in r["docs"]]
        if any(flags) and (not right or len(right) < 40):
            right.append((r, flags))
        elif not any(flags) and r["tier"] in ("H", "T"):
            wrong.append((r, flags))
    # "Không có tài liệu phù hợp": tầng P (nhãn mức trang) + câu mà KB không có tiêu đề khớp.
    for r in rows:
        if r["tier"] == "P" and not any(relevance(r, d) for d in r["docs"]):
            nodoc.append((r, []))

    step_r = max(1, len(right) // 10)
    step_w = max(1, len(wrong) // 5)
    step_n = max(1, len(nodoc) // 5)

    print("## 10 ca truy hồi ĐÚNG (hybrid)\n")
    print("| # | Câu hỏi (rút gọn) | Hạng tài liệu đúng | Tài liệu đúng |")
    print("|---|---|---|---|")
    for i, (r, flags) in enumerate(right[::step_r][:10], 1):
        first = flags.index(True) + 1
        print(f"| {i} | {r['query'][:70]} | {first} | {r['docs'][first-1]['title'][:70]} |")

    print("\n## 5 ca truy hồi SAI (không có tài liệu đúng trong ngữ cảnh)\n")
    print("| # | Câu hỏi (rút gọn) | Chủ đề đúng | Top-1 trả về |")
    print("|---|---|---|---|")
    for i, (r, _f) in enumerate(wrong[::step_w][:5], 1):
        print(f"| {i} | {r['query'][:70]} | {r['expected_topic'][:40]} | {r['docs'][0]['title'][:60]} |")

    print("\n## 5 ca KHÔNG có tài liệu phù hợp (nhãn mức trang, KB không chứa bài nguồn)\n")
    print("| # | Câu hỏi (rút gọn) | Trang nguồn (gold) | Top-1 trả về |")
    print("|---|---|---|---|")
    for i, (r, _f) in enumerate(nodoc[::step_n][:5], 1):
        print(f"| {i} | {r['query'][:60]} | {r['relevant_links'][0][:45] if r['relevant_links'] else ''} | "
              f"{r['docs'][0]['title'][:55]} |")

    # Vì sao trượt: đo tỷ lệ từ khoá nội dung của câu hỏi có trong tiêu đề top-1.
    print("\n## Tín hiệu từ vựng: tỷ lệ từ khoá câu hỏi có trong tiêu đề tài liệu top-1\n")
    for label, group in (("đúng", right), ("sai", wrong)):
        rates = []
        for r, _f in group:
            if r["tier"] not in ("H", "T") or not r["docs"]:
                continue
            qt = {w for w in norm(r["query"]).split() if len(w) >= 4 and w not in STOP}
            tt = set(norm(r["docs"][0]["title"]).split())
            if qt:
                rates.append(len(qt & tt) / len(qt))
        if rates:
            print(f"- nhóm {label}: trung bình {sum(rates)/len(rates):.3f} "
                  f"(n={len(rates)}), cao nhất {max(rates):.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

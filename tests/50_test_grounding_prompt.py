"""Thí nghiệm: đổi prompt sang 'chỉ trả lời từ tài liệu' thì model nhỏ có giảm bịa không?

Đo bằng máy (không cần LLM chấm), dựa trên đúng kiểu lỗi quan sát được ở model nhỏ:
model nêu tên bệnh/thuốc KHÔNG có trong tài liệu tham khảo.

Với mỗi câu trả lời:
  * ``ten_ngoai_tl``  — số thực thể y tế được nêu mà KHÔNG xuất hiện trong tài liệu
  * ``tu_choi``       — có dùng câu "tài liệu chưa đề cập" (hành vi grounded)
  * ``so_cau``        — độ dài câu trả lời

Cách chạy::

    OLLAMA_MODEL=qwen3.5:0.8b .venv/bin/python -u tests/50_test_grounding_prompt.py qwen3.5:0.8b 5
"""

import importlib
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from app.services import pipeline  # noqa: E402
from app.services.ner import extract_entities  # noqa: E402

# Hai biến thể lấy trực tiếp từ module, không viết lại prompt bằng tay:
#   A = SYSTEM_PROMPT đang cấu hình (theo env GROUNDING_STRICT/ANSWER_BULLETS)
#   B = prompt gốc, KHÔNG có quy tắc grounding
GROUNDED = pipeline.SYSTEM_PROMPT
UNGROUNDED = (pipeline._BASE_SYSTEM_PROMPT
              + "\n\nGiới hạn độ dài: tối đa %s gạch đầu dòng."
              % getattr(pipeline, "ANSWER_BULLETS", "6"))

ABSTAIN_RE = re.compile(r"chưa đề cập|không đủ thông tin|không có trong tài liệu", re.I)


def norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9 ]+", " ", s)


def measure(answer: str, docs: list) -> dict:
    ctx = norm(" ".join((d.get("text") or "") for d in docs))
    ents = [e["text"] for e in extract_entities(answer) if e.get("text")]
    # tên riêng đã chuẩn hoá, bỏ tên quá ngắn (dễ trùng ngẫu nhiên)
    names = {n for n in (norm(e).strip() for e in ents) if len(n) >= 4}
    outside = [n for n in names if n not in ctx]
    return {
        "ten_ngoai_tl": len(outside),
        "ten_ngoai_tl_list": outside[:6],
        "so_ten": len(names),
        "tu_choi": bool(ABSTAIN_RE.search(answer)),
        "so_tu": len(answer.split()),
    }


def run(model, label, prompt, items, bot):
    pipeline.SYSTEM_PROMPT = prompt
    out = []
    print(f"\n===== {label} ({model}) =====", flush=True)
    for i, item in enumerate(items, 1):
        try:
            ans = bot.ask(item["question"])
            text, docs = ans.text or "", ans.sources or []
        except Exception as exc:  # noqa: BLE001
            text, docs = f"[LỖI] {type(exc).__name__}: {exc}", []
        m = measure(text, docs)
        rec = {"id": item["id"], "label": label, "model": model,
               "question": item["question"], "answer": text, "docs_n": len(docs), **m}
        out.append(rec)
        print(f"  {i:>2}/{len(items)} {rec['id']:<4} từ={rec['so_tu']:<4}"
              f"tên={rec['so_ten']:<3}ngoài_tl={rec['ten_ngoai_tl']:<3}"
              f"từ_chối={'CÓ' if rec['tu_choi'] else '-'}  {rec['ten_ngoai_tl_list']}",
              flush=True)
    return out


def main():
    model = sys.argv[1]
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    items = [json.loads(l) for l in
             open(ROOT / "data" / "sources" / "eval_answers_50.jsonl", encoding="utf-8")][:n]
    bot = pipeline.MedicalChatbot()
    bot.warmup()

    results = run(model, "không grounding", UNGROUNDED, items, bot)
    results += run(model, "grounding (đang bật)", GROUNDED, items, bot)

    print(f"\n{'biến thể':<24}{'từ/câu':>9}{'tên/câu':>9}{'ngoài TL':>10}{'từ chối':>9}")
    for label in ("không grounding", "grounding (đang bật)"):
        rs = [r for r in results if r["label"] == label]
        if not rs:
            continue
        print(f"{label:<24}{sum(r['so_tu'] for r in rs)/len(rs):>9.0f}"
              f"{sum(r['so_ten'] for r in rs)/len(rs):>9.1f}"
              f"{sum(r['ten_ngoai_tl'] for r in rs)/len(rs):>10.1f}"
              f"{sum(r['tu_choi'] for r in rs):>6}/{len(rs)}", flush=True)

    out = ROOT / "tests" / f"50_grounding_{model.replace(':', '_').replace('.', '')}.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Đã lưu: {out}")


if __name__ == "__main__":
    main()

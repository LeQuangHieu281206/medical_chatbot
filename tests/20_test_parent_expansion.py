# tests/20_test_parent_expansion.py
"""Đo parent expansion của truy xuất (dense) — không phải đo hybrid.

`expand` chỉ có tác dụng trên đường dense: khi bật, bài bách khoa hạng 1 được lấy
thêm các mục cùng bài. Đường hybrid (mặc định cho production) chọn bài bằng bể
ứng viên rộng + BM25-RRF nên bỏ qua `expand` — xem
tests/unit/test_retrieval_modes.py. Vì vậy script này ghim HYBRID_RETRIEVAL=0;
trước đây để mặc định (1) nên hai nhánh "cũ/mới" chạy cùng một hàm và ra kết quả
giống nhau, tức là không đo gì cả.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Phải đặt trước khi import pipeline: hằng số được đọc lúc import module.
os.environ["HYBRID_RETRIEVAL"] = "0"

import time  # noqa: E402

from app.services import pipeline  # noqa: E402
from app.services.ner import extract_entities  # noqa: E402
from app.services.pipeline import MedicalChatbot, sanitize_answer  # noqa: E402

QUESTIONS = [
    "Khi nào cần đi khám khi bị cúm?",
    "Suy thận cấp có thể biểu hiện ra ngoài như thế nào?",
    "Thuốc Atorlog có thể tương tác với thuốc nào?",
    "Tỳ bà diệp thường được dùng để chữa bệnh gì?",
    "Bệnh tiểu đường type 2 có triệu chứng gì?",
    "Paracetamol là thuốc gì?",
]
GEN_N = 2  # số câu đầu chạy qwen khi có --gen


def show(tag, docs, ms):
    total = sum(len(d["text"]) for d in docs)
    print(f"  [{tag}] {len(docs)} đoạn, {total} ký tự, truy xuất {ms} ms")
    for d in docs:
        print(f"     d={d['distance']:.3f} [{d['source'] or '-'}] {d['question'][:75]}")


def main():
    gen = "--gen" in sys.argv
    if pipeline.HYBRID_RETRIEVAL:
        print("CẢNH BÁO: HYBRID_RETRIEVAL đang bật, script này chỉ đo đường dense.")
    print(f"Chế độ: HYBRID_RETRIEVAL={int(pipeline.HYBRID_RETRIEVAL)}, "
          f"ENCYC_POOL={pipeline.ENCYC_POOL}, "
          f"ARTICLE_SECTIONS={pipeline.ARTICLE_SECTIONS}, "
          f"SECTION_MAX_DISTANCE={pipeline.SECTION_MAX_DISTANCE}")
    bot = MedicalChatbot()
    bot.warmup()
    changed = 0
    for idx, q in enumerate(QUESTIONS):
        print("=" * 100)
        print(f"Hỏi: {q}")
        ents = extract_entities(q)
        print("  Thực thể:", ", ".join(e["text"] for e in ents) or "không có")

        results = {}
        for tag, expand in (("cũ ", False), ("mới", True)):
            t0 = time.perf_counter()
            docs = bot.retrieve(q, ents, True, expand=expand)
            ms = round((time.perf_counter() - t0) * 1000)
            results[tag] = docs
            show(tag, docs, ms)

        same = [d["text"] for d in results["cũ "]] == [d["text"] for d in results["mới"]]
        if not same:
            changed += 1
        print(f"  → {'KHÁC nhau' if not same else 'GIỐNG nhau (expansion không đổi gì)'}")

        if gen and idx < GEN_N:
            for tag, docs in results.items():
                text, stats = bot.generate(q, ents, docs)
                print(f"\n  --- Câu trả lời [{tag}] ---")
                print(f"  prompt {stats.get('prompt_tokens')} token / {stats.get('prompt_s')}s, "
                      f"sinh {stats.get('gen_tokens')} token / {stats.get('gen_s')}s")
                print("  " + sanitize_answer(text, q).replace("\n", "\n  "))


    print("=" * 100)
    print(f"Kết luận: {changed}/{len(QUESTIONS)} câu có kết quả khác nhau khi bật "
          f"parent expansion.")
    if changed == 0:
        print("Không câu nào đổi: kiểm tra lại collection bách khoa có nhiều mục "
              "cùng 'link' hay không (đây là dấu hiệu dữ liệu, không phải test hỏng).")


if __name__ == "__main__":
    main()
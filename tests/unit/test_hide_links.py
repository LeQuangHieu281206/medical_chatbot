"""Ẩn URL/hyperlink khỏi câu trả lời người dùng thấy, giữ nguyên nguồn nội bộ.

Kiểm tra cả `ask()` và `ask_stream()`, cùng các dạng URL mà model có thể sinh ra.
Nguồn (`sources`, kèm `link`) phải còn nguyên để kiểm chứng và đánh giá RAG.

Chạy:
    .venv/bin/python -m unittest tests/unit/test_hide_links.py -v
"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.services import pipeline  # noqa: E402
from app.services.pipeline import (  # noqa: E402
    DOSE_NOTE,
    MedicalChatbot,
    SYSTEM_PROMPT,
    hide_source_links,
    sanitize_answer,
)

DOCS = [
    {"text": "Trào ngược dạ dày thực quản là tình trạng axit trào lên thực quản.",
     "question": "Trào ngược dạ dày thực quản", "link": "https://vnexpress.net/a-1",
     "source": "ViHealthQA", "distance": 0.08},
    {"text": "Chia nhỏ bữa ăn, tránh nằm ngay sau khi ăn.",
     "question": "Chế độ ăn khi trào ngược", "link": "https://vnexpress.net/a-2",
     "source": "ViHealthQA", "distance": 0.10},
]


def make_bot(answer: str, docs=None):
    """Chatbot thật nhưng thay phần model bằng chuỗi token cố định."""
    bot = object.__new__(MedicalChatbot)
    bot.normalizer = SimpleNamespace(normalize=lambda q: q)
    bot.topic = SimpleNamespace(check=lambda q: SimpleNamespace(
        allowed=True, distance=0.05, zone="pass", reason=None))
    bot.collection = SimpleNamespace(name="fake_kb")
    bot.encyc = None
    bot.retrieve = lambda *a, **k: list(DOCS if docs is None else docs)

    def fake_stream(*_a, **_k):
        for i in range(0, len(answer), 7):
            yield "token", answer[i:i + 7]
        yield "stats", {"model": "fake"}

    bot._chat_stream = fake_stream
    return bot


class HideSourceLinksTest(unittest.TestCase):
    """Từng dạng URL trong văn bản hiển thị."""

    def test_url_tran(self):
        text = "Bạn nên đi khám. Xem thêm tại https://example.com/medical-guide nhé."
        self.assertEqual(hide_source_links(text), "Bạn nên đi khám. Xem thêm tại nhé.")

    def test_url_o_cuoi_cau(self):
        self.assertEqual(hide_source_links("Triệu chứng kéo dài cần đi khám. https://a.vn/b"),
                         "Triệu chứng kéo dài cần đi khám.")

    def test_markdown_link_giu_nhan(self):
        text = "Tham khảo [hướng dẫn của Bộ Y tế](https://moh.gov.vn/x) để biết thêm."
        self.assertEqual(hide_source_links(text),
                         "Tham khảo hướng dẫn của Bộ Y tế để biết thêm.")

    def test_markdown_link_nhan_la_url_bi_bo(self):
        text = "Chi tiết: [https://a.vn/b](https://a.vn/b)."
        self.assertNotIn("http", hide_source_links(text))

    def test_markdown_image(self):
        text = "Sơ đồ\n\n![hình](https://a.vn/hinh.png)\n\nHết."
        self.assertEqual(hide_source_links(text), "Sơ đồ\n\nHết.")

    def test_html_anchor(self):
        text = 'Xem <a href="https://a.vn/b">tài liệu của Vinmec</a> nhé.'
        self.assertEqual(hide_source_links(text), "Xem tài liệu của Vinmec nhé.")

    def test_url_trong_ngoac(self):
        text = "Triệu chứng này cần theo dõi (https://a.vn/b)."
        self.assertEqual(hide_source_links(text), "Triệu chứng này cần theo dõi.")

    def test_url_trong_ngoac_co_nhan_nguon(self):
        text = "Nên chia nhỏ bữa ăn (Nguồn: https://a.vn/b)."
        self.assertEqual(hide_source_links(text), "Nên chia nhỏ bữa ăn.")

    def test_cau_khong_co_url_giu_nguyen(self):
        text = "- Ợ chua và nóng rát sau xương ức là triệu chứng trào ngược.\n- Nên đi khám nếu kéo dài."
        self.assertEqual(hide_source_links(text), text)

    def test_giu_ten_tai_lieu_trong_van_ban(self):
        text = "- Theo hướng dẫn của Bộ Y tế, người có bệnh nền ổn định vẫn tiêm được."
        self.assertEqual(hide_source_links(text), text)

    def test_khong_an_nham_noi_dung_y_te(self):
        text = "- Huyết áp 140/90 mmHg là tăng huyết áp độ 1, cần theo dõi."
        self.assertEqual(hide_source_links(text), text)

    def test_gach_dau_dong_rong_bi_bo(self):
        self.assertEqual(hide_source_links("- Ợ chua\n- https://a.vn/b\n- Đi khám khi nặng"),
                         "- Ợ chua\n- Đi khám khi nặng")

    def test_prompt_cam_url_va_hyperlink(self):
        self.assertIn("không viết URL", SYSTEM_PROMPT)
        self.assertIn("liên kết Markdown", SYSTEM_PROMPT)


class SanitizeWithLinksTest(unittest.TestCase):
    def test_loc_url_va_lieu_cung_luc(self):
        out = sanitize_answer("- Uống 2 viên mỗi ngày\n- Xem https://a.vn/b\n- Đi khám",
                              "đau đầu")
        self.assertNotIn("http", out)
        self.assertNotIn("2 viên", out)
        self.assertIn(DOSE_NOTE, out)
        self.assertIn("- Đi khám", out)


class AskKeepsSourcesTest(unittest.TestCase):
    def test_ask_khong_tra_url_va_giu_nguon(self):
        answer = ("- Ợ chua là triệu chứng trào ngược.\n"
                  "- Tham khảo https://vnexpress.net/a-1 để biết thêm.")
        bot = make_bot(answer)
        with mock.patch.object(pipeline, "extract_entities", return_value=[]):
            ans = bot.ask("ợ chua sau khi ăn")
        self.assertNotIn("http", ans.text)
        self.assertIn("Ợ chua là triệu chứng trào ngược", ans.text)
        self.assertEqual([s["link"] for s in ans.sources],
                         ["https://vnexpress.net/a-1", "https://vnexpress.net/a-2"])
        self.assertEqual(ans.sources[0]["question"], "Trào ngược dạ dày thực quản")
        self.assertEqual(ans.sources[0]["source"], "ViHealthQA")
        self.assertAlmostEqual(ans.sources[0]["distance"], 0.08)

    def test_ask_giu_markdown_link_nhan(self):
        bot = make_bot("- Theo [hướng dẫn của Bộ Y tế](https://moh.gov.vn/x), nên tiêm.")
        with mock.patch.object(pipeline, "extract_entities", return_value=[]):
            ans = bot.ask("tiêm vaccine")
        self.assertNotIn("http", ans.text)
        self.assertIn("hướng dẫn của Bộ Y tế", ans.text)


class AskStreamHidesUrlTest(unittest.TestCase):
    def _run(self, answer: str):
        bot = make_bot(answer)
        with mock.patch.object(pipeline, "extract_entities", return_value=[]):
            return list(bot.ask_stream("ợ chua sau khi ăn"))

    def test_tung_su_kien_text_khong_lo_url(self):
        events = self._run(
            "- Ợ chua là triệu chứng trào ngược [nguồn](https://vnexpress.net/a-1).\n"
            "- Xem https://vnexpress.net/a-2 để biết thêm.\n"
            "- Đi khám khi nuốt nghẹn.")
        texts = [e["text"] for e in events if e["type"] == "text"]
        self.assertTrue(texts, "phải có ít nhất một dòng text")
        for t in texts:
            self.assertNotIn("http", t)
            self.assertNotIn("www.", t)
            self.assertNotIn("vnexpress", t)
        joined = "".join(texts)
        self.assertIn("Ợ chua là triệu chứng trào ngược", joined)
        self.assertIn("Đi khám khi nuốt nghẹn", joined)
        self.assertNotIn("](https", joined)

    def test_su_kien_final_giu_nguyen_sources(self):
        events = self._run("- Triệu chứng trào ngược, xem https://vnexpress.net/a-1.")
        final = [e for e in events if e["type"] == "final"][-1]
        self.assertEqual([s["link"] for s in final["sources"]],
                         ["https://vnexpress.net/a-1", "https://vnexpress.net/a-2"])
        self.assertEqual(final["sources"][0]["source"], "ViHealthQA")
        self.assertTrue(final["allowed"])

    def test_url_bi_chia_nho_giua_cac_token_van_bi_loc(self):
        # Token cắt ngay giữa "https://" — dòng chỉ được phát khi đủ newline,
        # nhưng phải kiểm tra để chắc không lộ nửa đường dẫn.
        answer = "- Xem https://vnexpress.net/a-1 để biết thêm.\n- Đi khám."
        bot = make_bot(answer)
        seen = []
        with mock.patch.object(pipeline, "extract_entities", return_value=[]):
            for e in bot.ask_stream("ợ chua"):
                if e["type"] == "text":
                    seen.append(e["text"])
        for piece in seen:
            self.assertNotIn("http", piece)
            self.assertNotRegex(piece, r"vnexpress\.net$")


class MetadataUntouchedTest(unittest.TestCase):
    def test_hide_source_links_khong_cham_vao_metadata(self):
        docs = [dict(d) for d in DOCS]
        before = [dict(d) for d in docs]
        bot = make_bot("- Xem https://vnexpress.net/a-1.", docs=docs)
        with mock.patch.object(pipeline, "extract_entities", return_value=[]):
            bot.ask("ợ chua")
        self.assertEqual(docs, before, "docs/metadata truyền vào không được sửa")


if __name__ == "__main__":
    unittest.main(verbosity=2)

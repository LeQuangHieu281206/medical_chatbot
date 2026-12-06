"""ORS/Oresol: nhận diện, phân loại và trả lời fail-safe.

Không gọi Ollama, ChromaDB hay model; pipeline được dựng bằng object.__new__.
"""
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.services import ors, pipeline, red_flags  # noqa: E402
from app.services.topic_filter import TopicResult  # noqa: E402


class _Normalizer:
    @staticmethod
    def normalize(text):
        return text


class _Topic:
    def __init__(self, allowed):
        self.allowed = allowed

    def check(self, _question):
        return TopicResult(self.allowed, 0.05,
                           "pass" if self.allowed else "reject", "test")


def _bot(allowed=False):
    bot = object.__new__(pipeline.MedicalChatbot)
    bot.normalizer = _Normalizer()
    bot.topic = _Topic(allowed)
    return bot


def _static_text(events):
    return "".join(e.get("text", "") for e in events if e["type"] == "static")


class OrsDetectionTest(unittest.TestCase):
    ORS_QUESTIONS = [
        "Pha một gói Oresol",
        "Uống bao nhiêu ml Oresol?",
        "Trẻ bị tiêu chảy nên dùng Oresol thế nào?",
        "Pha Oresol với bao nhiêu nước?",
        "Có thể dùng nước muối sinh lý thay thế Oresol không?",
        "Có thể pha hai gói Oresol cùng lúc không?",
        "Trẻ tiêu chảy mất nước nên bù nước bằng gì?",
        "o res ol pha thế nào",
    ]

    NON_ORS_QUESTIONS = [
        "công ty ORS tuyển dụng lập trình viên",
        "mã chứng khoán ORS hôm nay",
        "Mỗi ngày uống bao nhiêu nước?",
        "Nước muối sinh lý rửa mũi thế nào?",
    ]

    def test_detects_ors_and_rehydration_context(self):
        for question in self.ORS_QUESTIONS:
            with self.subTest(question=question):
                self.assertTrue(ors.is_ors_question(question), question)
                self.assertIsNotNone(ors.classify(question), question)

    def test_non_medical_or_unrelated_questions_are_not_ors(self):
        for question in self.NON_ORS_QUESTIONS:
            with self.subTest(question=question):
                self.assertFalse(ors.is_ors_question(question), question)
                self.assertIsNone(ors.classify(question), question)

    def test_intent_classification(self):
        cases = {
            "Pha một gói Oresol": ors.OrsIntent.MIXING,
            "Pha Oresol với bao nhiêu nước?": ors.OrsIntent.MIXING,
            "Uống bao nhiêu ml Oresol?": ors.OrsIntent.AMOUNT,
            "Trẻ bị tiêu chảy nên dùng Oresol thế nào?": ors.OrsIntent.DIARRHEA,
            "Có thể dùng nước muối sinh lý thay thế Oresol không?": ors.OrsIntent.SUBSTITUTE,
            "Có thể pha hai gói Oresol cùng lúc không?": ors.OrsIntent.DOUBLE,
            "Oresol bảo quản thế nào sau khi pha?": ors.OrsIntent.STORAGE,
            "Khi nào trẻ dùng Oresol cần đi khám?": ors.OrsIntent.WARNING,
            "Oresol là gì?": ors.OrsIntent.GENERAL,
        }
        for question, expected in cases.items():
            with self.subTest(question=question):
                self.assertIs(ors.classify(question), expected)

    def test_replies_never_contain_a_dilution_or_dose_number(self):
        # Không có số kèm đơn vị pha/liều; số điện thoại 115/111 không tính.
        bad = re.compile(r"\d+(?:[.,]\d+)?\s*(?:ml|lít|l|g|gam|gói|muỗng|thìa|viên)")
        ratio = re.compile(r"\d+\s*[:/]\s*\d+")
        for intent, text in ors.REPLIES.items():
            with self.subTest(intent=intent):
                self.assertNotRegex(text, bad)
                self.assertNotRegex(text, ratio)
                self.assertNotIn("một gói với", text.lower())

    def test_every_intent_has_a_reply(self):
        for intent in ors.OrsIntent:
            with self.subTest(intent=intent):
                self.assertIsInstance(ors.reply(intent), str)
                self.assertTrue(ors.reply(intent).strip())


class OrsPipelineTest(unittest.TestCase):
    ORS_Q = "Pha bao nhiêu gói oresol?"

    def test_ors_bypasses_wrong_topic_rejection(self):
        answer = _bot(False).ask(self.ORS_Q)
        self.assertTrue(answer.allowed)
        self.assertTrue(answer.text.startswith(ors.reply(ors.OrsIntent.MIXING)))
        self.assertNotIn(pipeline.REFUSAL, answer.text)

    def test_ask_and_stream_are_consistent(self):
        ask_text = _bot(False).ask(self.ORS_Q).text
        events = list(_bot(False).ask_stream(self.ORS_Q))
        self.assertEqual(_static_text(events), ask_text)
        self.assertTrue(events[-1]["allowed"])

    def test_ors_does_not_depend_on_rag_results(self):
        # Kể cả khi retrieve trả tài liệu, nhánh ORS không dùng nội dung đó để
        # tránh lấy tỷ lệ pha từ tài liệu không đúng sản phẩm.
        for docs in ([], [{"text": "tài liệu", "question": "q", "link": "",
                           "distance": 0.01, "source": ""}]):
            with self.subTest(docs=len(docs)):
                bot = _bot(False)
                bot.retrieve = mock.Mock(return_value=docs)
                answer = bot.ask(self.ORS_Q)
                self.assertTrue(answer.allowed)
                self.assertEqual(answer.text, ors.reply(ors.OrsIntent.MIXING))
                self.assertEqual(answer.sources, [])
                bot.retrieve.assert_not_called()

    def test_red_flag_is_kept_on_ors_path(self):
        question = "đau ngực dữ dội, uống oresol được không?"
        answer = _bot(False).ask(question)
        self.assertTrue(answer.text.startswith(red_flags.EMERGENCY))
        self.assertIn(ors.reply(ors.classify(question)), answer.text)
        self.assertEqual(answer.text.count(red_flags.EMERGENCY), 1)


if __name__ == "__main__":
    unittest.main()

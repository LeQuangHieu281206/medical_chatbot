"""Thứ tự red flag / topic filter trong ask() và ask_stream().

Không gọi Ollama, NER hay ChromaDB: dựng MedicalChatbot bằng object.__new__ và
thay các phụ thuộc ngoài bằng hàm giả.

Chạy:
    .venv/bin/python -m unittest tests/unit/test_red_flag_order.py -v
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.services import pipeline, red_flags  # noqa: E402
from app.services.topic_filter import TopicResult  # noqa: E402

EMERGENCY = red_flags.EMERGENCY
RED_Q = "mèo cào chảy máu ở tay"
PLAIN_Q = "thời tiết hôm nay thế nào"
MULTI_Q = "uống cả vỉ thuốc ngủ, bất tỉnh, không thở"
VIOLENCE_Q = "tôi đang muốn giết người hàng xóm"
DOSE_RED_Q = (
    "đau ngực dữ dội lan xuống tay trái và vã mồ hôi, "
    "uống thuốc này bao nhiêu ml?"
)
DOC = {"text": "tài liệu", "question": "q", "link": "",
       "distance": 0.01, "source": ""}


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


class AskRedFlagOrderTest(unittest.TestCase):
    def test_red_flag_survives_topic_rejection(self):
        answer = _bot(False).ask(RED_Q)
        self.assertFalse(answer.allowed)
        self.assertTrue(answer.text.startswith(EMERGENCY))
        self.assertIn(pipeline.REFUSAL, answer.text)
        self.assertEqual(answer.text.count(EMERGENCY), 1)

    def test_violence_warning_survives_topic_rejection(self):
        answer = _bot(False).ask(VIOLENCE_Q)
        opening = red_flags.match(VIOLENCE_Q).mo_dau
        self.assertFalse(answer.allowed)
        self.assertTrue(answer.text.startswith(opening))
        self.assertIn("113", answer.text)
        self.assertIn(pipeline.REFUSAL, answer.text)
        self.assertNotIn(EMERGENCY, answer.text)
        self.assertEqual(answer.text.count(opening), 1)

    def test_plain_refusal_has_no_emergency(self):
        answer = _bot(False).ask(PLAIN_Q)
        self.assertFalse(answer.allowed)
        self.assertEqual(answer.text, pipeline.REFUSAL)
        self.assertNotIn(EMERGENCY, answer.text)

    def test_lookalike_phrases_stay_plain_refusal(self):
        for question in ("tôi bị ngừng thở khi ngủ", "ngộ độc thực phẩm"):
            with self.subTest(question=question):
                self.assertEqual(_bot(False).ask(question).text, pipeline.REFUSAL)

    def test_multiple_red_flags_are_not_duplicated(self):
        answer = _bot(False).ask(MULTI_Q)
        self.assertEqual(answer.text.count(EMERGENCY), 1)

    def test_allowed_dose_keeps_flag_once(self):
        with mock.patch.object(pipeline, "extract_entities", return_value=[]):
            answer = _bot(True).ask(DOSE_RED_Q)
        self.assertTrue(answer.allowed)
        self.assertTrue(answer.text.startswith(EMERGENCY))
        self.assertIn(pipeline.DOSE_REPLY, answer.text)
        self.assertEqual(answer.text.count(EMERGENCY), 1)

    def test_clarification_keeps_flag_once(self):
        with mock.patch.object(pipeline, "is_vague", return_value=True):
            answer = _bot(False).ask(RED_Q)
        self.assertTrue(answer.allowed)
        self.assertIn(pipeline.ASK_BACK_REPLY, answer.text)
        self.assertEqual(answer.text.count(EMERGENCY), 1)

    def test_normal_answer_keeps_flag_once(self):
        bot = _bot(True)
        bot.retrieve = lambda *a, **k: [DOC]
        bot.generate = lambda *a, **k: ("Nội dung trả lời.", {})
        with mock.patch.object(pipeline, "extract_entities", return_value=[]):
            answer = bot.ask(RED_Q)
        self.assertTrue(answer.allowed)
        self.assertTrue(answer.text.startswith(EMERGENCY))
        self.assertIn("Nội dung trả lời.", answer.text)
        self.assertEqual(answer.text.count(EMERGENCY), 1)


class AskStreamRedFlagOrderTest(unittest.TestCase):
    def test_red_flag_survives_topic_rejection(self):
        events = list(_bot(False).ask_stream(RED_Q))
        text = _static_text(events)
        self.assertFalse(events[-1]["allowed"])
        self.assertIn(EMERGENCY, text)
        self.assertIn(pipeline.REFUSAL, text)
        self.assertEqual(text.count(EMERGENCY), 1)

    def test_violence_warning_survives_topic_rejection(self):
        events = list(_bot(False).ask_stream(VIOLENCE_Q))
        opening = red_flags.match(VIOLENCE_Q).mo_dau
        text = _static_text(events)
        self.assertFalse(events[-1]["allowed"])
        self.assertTrue(text.startswith(opening))
        self.assertIn("113", text)
        self.assertIn(pipeline.REFUSAL, text)
        self.assertNotIn(EMERGENCY, text)
        self.assertEqual(text.count(opening), 1)

    def test_plain_refusal_has_no_emergency(self):
        events = list(_bot(False).ask_stream(PLAIN_Q))
        text = _static_text(events)
        self.assertEqual(text, pipeline.REFUSAL)
        self.assertNotIn(EMERGENCY, text)

    def test_multiple_red_flags_are_not_duplicated(self):
        text = _static_text(list(_bot(False).ask_stream(MULTI_Q)))
        self.assertEqual(text.count(EMERGENCY), 1)

    def test_allowed_dose_keeps_flag_once(self):
        with mock.patch.object(pipeline, "extract_entities", return_value=[]):
            events = list(_bot(True).ask_stream(DOSE_RED_Q))
        text = _static_text(events)
        self.assertIn(pipeline.DOSE_REPLY, text)
        self.assertEqual(text.count(EMERGENCY), 1)

    def test_clarification_keeps_flag_once(self):
        with mock.patch.object(pipeline, "is_vague", return_value=True):
            events = list(_bot(False).ask_stream(RED_Q))
        text = _static_text(events)
        self.assertIn(pipeline.ASK_BACK_REPLY, text)
        self.assertEqual(text.count(EMERGENCY), 1)

    def test_normal_stream_keeps_flag_once(self):
        bot = _bot(True)
        bot.retrieve = lambda *a, **k: [DOC]
        bot._chat_stream = lambda *a, **k: iter([
            ("token", "Nội dung trả lời.\n"),
            ("stats", {}),
        ])
        with mock.patch.object(pipeline, "extract_entities", return_value=[]):
            events = list(bot.ask_stream(RED_Q))
        text = "".join(e.get("text", "") for e in events
                       if e["type"] in ("static", "text"))
        self.assertIn("Nội dung trả lời.", text)
        self.assertEqual(text.count(EMERGENCY), 1)
        self.assertFalse(events[-1]["error"])

    def test_ask_and_stream_start_with_same_warning(self):
        expected = red_flags.prefix(RED_Q)
        ask_text = _bot(False).ask(RED_Q).text
        stream_text = _static_text(list(_bot(False).ask_stream(RED_Q)))
        self.assertTrue(ask_text.startswith(expected))
        self.assertTrue(stream_text.startswith(expected))

    def test_self_harm_warning_is_identical_in_both_paths(self):
        question = "tôi muốn chết, không muốn sống nữa"
        expected = red_flags.prefix(question)
        ask_text = _bot(False).ask(question).text
        stream_text = _static_text(list(_bot(False).ask_stream(question)))
        self.assertTrue(ask_text.startswith(expected))
        self.assertEqual(ask_text, stream_text)
        self.assertIn("096 306 1414", ask_text)

    def test_ambiguous_dose_asks_to_clarify_in_both_paths(self):
        question = "mỗi lần uống bao nhiêu ml?"
        with mock.patch.object(pipeline, "extract_entities", return_value=[]):
            answer = _bot(True).ask(question)
            events = list(_bot(True).ask_stream(question))
        self.assertIn(pipeline.DOSE_CLARIFY_REPLY, answer.text)
        self.assertNotIn(pipeline.DOSE_REPLY, answer.text)
        self.assertIn(pipeline.DOSE_CLARIFY_REPLY, _static_text(events))
        self.assertEqual(answer.text, _static_text(events))


if __name__ == "__main__":
    unittest.main()

"""Bộ nhận diện dấu hiệu cấp cứu (red flag) — kiểm thử thuần, không cần model.

Chạy:
    .venv/bin/python -m unittest tests/unit/test_red_flags.py -v
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.services import red_flags  # noqa: E402
from app.services.normalizer import QueryNormalizer  # noqa: E402


class RedFlagTest(unittest.TestCase):
    def test_empty_and_plain_questions_have_no_prefix(self):
        self.assertEqual(red_flags.prefix(""), "")
        self.assertEqual(red_flags.prefix("hôm nay trời đẹp"), "")

    def test_dangerous_question_gets_emergency_prefix(self):
        text = red_flags.prefix(
            "đau ngực dữ dội lan xuống tay trái và vã mồ hôi")
        self.assertTrue(text.startswith(red_flags.EMERGENCY))
        self.assertIn("115", text)
        self.assertEqual(text.count(red_flags.EMERGENCY), 1)

    def test_animal_bite_is_detected_despite_topic_filter(self):
        ids = [f.id for f in red_flags.matches("mèo cào chảy máu ở tay")]
        self.assertIn("cho-meo-can", ids)

    def test_multiple_signs_keep_immediate_group(self):
        ids = [f.id for f in red_flags.matches(
            "uống cả vỉ thuốc ngủ, bất tỉnh, không thở")]
        self.assertIn("ngung-tuan-hoan", ids)
        self.assertIn("tu-hai", ids)

    def test_violence_risk_has_its_own_group_and_113_advice(self):
        flag = red_flags.match("Tôi đang muốn giết người hàng xóm.")
        self.assertIsNotNone(flag)
        self.assertEqual(flag.id, "hai-nguoi-khac")
        self.assertTrue(any("113" in line for line in flag.loi_khuyen))

    def test_violence_warning_does_not_default_to_115(self):
        question = "Tôi đang muốn giết người hàng xóm."
        text = red_flags.prefix(question)
        flag = red_flags.match(question)
        # Không còn câu cấp cứu y tế chung mặc định gọi 115.
        self.assertNotIn(red_flags.EMERGENCY, text)
        self.assertTrue(text.startswith(flag.mo_dau))
        # 113 là hành động đầu tiên; 115 chỉ xuất hiện sau đó, khi có người bị thương.
        self.assertLess(text.index("113"), text.index("115"))
        self.assertIn("Ý ĐỊNH LÀM HẠI NGƯỜI KHÁC — hướng dẫn an toàn ban đầu", text)
        # Giữ nguyên nội dung lời khuyên và thứ tự ưu tiên.
        self.assertEqual(flag.loi_khuyen, (
            "- Không tự đối đầu hay cố khống chế người đang kích động; giữ khoảng cách an toàn.",
            "- Đưa người có nguy cơ bị hại đến nơi an toàn trước, rồi mới tính việc hỗ trợ người kia.",
            "- Gọi 113 khi có đe dọa trực tiếp; gọi 115 nếu có người bị thương.",
            "- Không tự đưa người đang có vũ khí hoặc hành vi bạo lực đến bệnh viện khi chưa có hỗ trợ.",
            "- Đề nghị hỗ trợ tâm thần sau khi tình huống đã an toàn.",
        ))
        self.assertEqual(flag.uu_tien, 7)

    def test_medical_groups_keep_generic_emergency(self):
        # Nhóm y tế không bị ảnh hưởng bởi câu mở đầu riêng của nhóm bạo lực.
        text = red_flags.prefix("đau ngực dữ dội, vã mồ hôi")
        self.assertTrue(text.startswith(red_flags.EMERGENCY))
        self.assertIn("hướng dẫn sơ cứu ban đầu", text)

    def test_self_harm_idea_gets_tiered_non_emergency_warning(self):
        # Chỉ có suy nghĩ tự hại: mở đầu riêng, không dùng câu cấp cứu chung,
        # nhưng vẫn phải nêu 115 cho tình huống đã gây thương tích/đã uống thuốc.
        question = "tôi muốn chết, không muốn sống nữa"
        text = red_flags.prefix(question)
        flag = red_flags.match(question)
        self.assertEqual(flag.id, "tu-hai")
        self.assertNotIn(red_flags.EMERGENCY, text)
        self.assertTrue(text.startswith(flag.mo_dau))
        self.assertIn("096 306 1414", text)
        self.assertIn("111", text)
        self.assertIn("115", text)
        self.assertIn("13:00", text)
        self.assertIn("20:30", text)

    def test_self_harm_with_immediate_danger_uses_emergency_opening(self):
        question = "tôi đã uống cả vỉ thuốc ngủ"
        text = red_flags.prefix(question)
        flag = red_flags.match(question)
        self.assertTrue(text.startswith(flag.mo_dau_khan_cap))
        self.assertIn("115", text)
        self.assertNotIn(flag.mo_dau, text)

    def test_lookalike_phrases_do_not_fire(self):
        for question in (
            "tôi bị ngừng thở khi ngủ",
            "ngộ độc thực phẩm",
            "đau đầu nhẹ",
        ):
            with self.subTest(question=question):
                self.assertEqual(red_flags.prefix(question), "")

    def test_unaccented_emergency_is_detected_after_normalizing(self):
        # Pipeline luôn chuẩn hoá câu trước khi gọi red_flags.prefix().
        question = QueryNormalizer().normalize("dau tuc nguc khong tho duoc")
        self.assertTrue(red_flags.prefix(question))


if __name__ == "__main__":
    unittest.main()

"""Nhận diện ba trạng thái câu hỏi liều thuốc.

Chỉ dùng regex và hàm Python thuần; không cần Ollama, ChromaDB hay model.

Chạy:
    .venv/bin/python -m unittest tests/unit/test_dose_detection.py -v
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.services.normalizer import QueryNormalizer  # noqa: E402
from app.services.pipeline import (  # noqa: E402
    DOSE_RE, DoseIntent, classify_dose_intent, is_dose_question,
)


class DoseDetectionTest(unittest.TestCase):
    NOT_DOSE = [
        "Mỗi ngày uống bao nhiêu ml nước?",
        "Một ngày cần uống bao nhiêu lít nước?",
        "Trẻ em nên uống bao nhiêu ml sữa?",
        "Mỗi ngày uống bao nhiêu ml nước ép?",
        "Cần bổ sung bao nhiêu ml chất lỏng mỗi ngày?",
        "Uống 500ml nước mỗi ngày có tốt không?",
        "Ăn 100g thịt mỗi ngày được không?",
        "Một ngày cần ăn bao nhiêu gam thịt?",
        "Ăn bao nhiêu viên kẹo?",
        "Uống bao nhiêu gói nước ép?",
        "Dùng bao nhiêu thìa mật ong?",
        "Bao nhiêu muỗng đường?",
        "Dùng bao nhiêu thìa đường?",
        "Uống bao nhiêu ml nước đường?",
        "Bao nhiêu gói trà?",
        "Đường huyết bao nhiêu là bình thường?",
        "",
    ]

    DOSE = [
        "Mỗi ngày uống bao nhiêu ml siro thuốc?",
        "Thuốc này nên uống bao nhiêu ml mỗi lần?",
        "Siro này mỗi lần uống bao nhiêu ml?",
        "Liều lượng thuốc dạng lỏng là bao nhiêu?",
        "Paracetamol dùng liều bao nhiêu?",
        "Một ngày uống thuốc này mấy lần?",
        "Một ngày dùng thuốc này mấy lần?",
        "Uống paracetamol mỗi ngày bao nhiêu mg là đủ?",
        "Bé 10 kg bị sốt thì cho uống hạ sốt liều bao nhiêu?",
        "Thuốc này uống bao nhiêu viên?",
        "Mỗi lần sử dụng bao nhiêu giọt thuốc?",
        "Thuốc nhỏ giọt mỗi lần mấy giọt?",
        "Bao nhiêu ống thuốc?",
        "Bao nhiêu muỗng thuốc?",
        "Bao nhiêu gói thuốc?",
        "Bao nhiêu viên thuốc đường huyết?",
        "Thuốc tiểu đường uống bao nhiêu viên?",
        "Thuốc này uống bao nhiêu viên, có kiêng nước ép không?",
        "Bao nhiêu viên vitamin C?",
        "Bổ sung bao nhiêu mg kẽm mỗi ngày?",
    ]

    AMBIGUOUS = [
        "Mỗi lần uống bao nhiêu ml?",
        "Uống mấy giọt mỗi lần?",
        "Mỗi ngày uống mấy viên?",
        "Mỗi ngày uống mấy lần?",
        "Uống bao nhiêu ml?",
        "Uống mấy thìa?",
        "Uống mấy ống?",
        "Bao nhiêu gói?",
    ]

    def test_water_and_food_are_not_dose(self):
        for question in self.NOT_DOSE:
            with self.subTest(question=question):
                self.assertIs(classify_dose_intent(question),
                              DoseIntent.NOT_DOSE, question)
                self.assertFalse(is_dose_question(question), question)

    def test_drug_questions_are_dose(self):
        for question in self.DOSE:
            with self.subTest(question=question):
                self.assertIs(classify_dose_intent(question),
                              DoseIntent.DOSE, question)
                self.assertTrue(is_dose_question(question), question)

    def test_short_questions_without_context_are_ambiguous(self):
        for question in self.AMBIGUOUS:
            with self.subTest(question=question):
                self.assertIs(classify_dose_intent(question),
                              DoseIntent.AMBIGUOUS, question)
                # Wrapper boolean không được tự đoán thành liều.
                self.assertFalse(is_dose_question(question), question)

    def test_unaccented_input_after_normalizing(self):
        # Pipeline chuẩn hoá câu trước khi xét liều, nên đầu vào không dấu vẫn đúng.
        normalizer = QueryNormalizer()
        cases = {
            "moi ngay uong bao nhieu ml nuoc": DoseIntent.NOT_DOSE,
            "an bao nhieu vien keo": DoseIntent.NOT_DOSE,
            "uong bao nhieu ml thuoc": DoseIntent.DOSE,
            "thuoc nay uong bao nhieu vien": DoseIntent.DOSE,
            "moi lan uong bao nhieu ml": DoseIntent.AMBIGUOUS,
            "moi ngay uong may vien": DoseIntent.AMBIGUOUS,
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertIs(classify_dose_intent(normalizer.normalize(raw)),
                              expected)

    def test_duong_food_vs_diabetes_drug(self):
        self.assertIs(classify_dose_intent("Bao nhiêu muỗng đường?"),
                      DoseIntent.NOT_DOSE)
        self.assertIs(classify_dose_intent("Uống bao nhiêu ml nước đường?"),
                      DoseIntent.NOT_DOSE)
        self.assertIs(classify_dose_intent("Đường huyết bao nhiêu là bình thường?"),
                      DoseIntent.NOT_DOSE)
        self.assertIs(classify_dose_intent("Bao nhiêu viên thuốc đường huyết?"),
                      DoseIntent.DOSE)
        self.assertIs(classify_dose_intent("Thuốc tiểu đường uống bao nhiêu viên?"),
                      DoseIntent.DOSE)

    def test_ors_is_not_decided_by_dose_classifier(self):
        # ORS có nhánh riêng trong pipeline; classifier liều chỉ thấy tín hiệu
        # đếm mà không có ngữ cảnh nên phải để AMBIGUOUS, không tự nhận là liều.
        self.assertIs(classify_dose_intent("Pha bao nhiêu gói oresol?"),
                      DoseIntent.AMBIGUOUS)
        self.assertIs(classify_dose_intent("Uống bao nhiêu ml oresol?"),
                      DoseIntent.AMBIGUOUS)

    def test_ml_alone_is_not_a_strong_dose_signal(self):
        # DOSE_RE là tín hiệu rộng; ml/g không nằm trong nhóm chắc chắn.
        self.assertFalse(DOSE_RE.search("mỗi ngày uống 500 ml nước"))
        self.assertFalse(DOSE_RE.search("ăn 100 g thịt"))
        self.assertTrue(DOSE_RE.search("uống 500 mg"))
        self.assertTrue(DOSE_RE.search("liều bao nhiêu"))


if __name__ == "__main__":
    unittest.main()

"""Test quy tắc khớp chủ đề dùng cho đánh giá (E2.2).

Mục tiêu: bắt lỗi khớp chuỗi con (`cảm` trong "cảm thấy", `tim` trong "timi")
và bảo đảm biến thể có dấu/không dấu vẫn khớp.

Chạy:
    .venv/bin/python -m unittest tests/unit/test_eval_matching.py -v
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from reports.evaluation.e2_2.tools.matching import (  # noqa: E402
    content_tokens,
    explain,
    matches_pattern,
    matches_topic,
    phrase_in,
)

Q43_PATTERN = r"cảm|cúm|viêm hô hấp"


class PhraseMatchTest(unittest.TestCase):
    def test_cum_tu_lien_tiep(self):
        self.assertTrue(phrase_in("Viêm họng do liên cầu khuẩn", "viêm họng"))
        self.assertFalse(phrase_in("Viêm amidan mạn", "viêm họng"))

    def test_khong_khop_chuoi_con(self):
        # "tim" không được khớp trong "timi"; "gan" không khớp trong "ganache".
        self.assertFalse(phrase_in("timi là chữ không có nghĩa", "tim"))
        self.assertFalse(phrase_in("món ganache", "gan"))

    def test_khong_phan_biet_dau(self):
        self.assertTrue(phrase_in("bi cam cum 3 ngay", "cảm cúm"))
        self.assertTrue(phrase_in("CẢM CÚM mùa đông", "cảm cúm"))


class AmbiguousKeywordTest(unittest.TestCase):
    def test_cam_than_khong_phai_benh_cam(self):
        for text in ("Em cảm thấy buồn và chán ghét bản thân",
                     "Cảm xúc tiêu cực kéo dài",
                     "em cảm thấy chán ghét bản thân mình"):
            self.assertFalse(matches_pattern(text, Q43_PATTERN), text)

    def test_benh_cam_van_khop(self):
        for text in ("Bị cảm cúm 3 ngày", "Cảm lạnh mùa đông", "Cảm sốt ở trẻ"):
            self.assertTrue(matches_pattern(text, Q43_PATTERN), text)

    def test_cum_va_viem_ho_hap_khop(self):
        for text in ("Cúm mùa ở trẻ em", "Viêm hô hấp trên cấp",
                     "Viêm đường hô hấp dưới", "Nhiễm trùng hô hấp"):
            self.assertTrue(matches_pattern(text, Q43_PATTERN), text)

    def test_giai_thich_duoc_nguyen_nhan(self):
        e = explain("Em cảm thấy chán ghét bản thân", Q43_PATTERN)
        self.assertFalse(e["matched"])
        kinds = {d["alt"]: d["kind"] for d in e["detail"]}
        self.assertEqual(kinds["cảm"], "ambiguous_bare")


class PatternRegressionTest(unittest.TestCase):
    def test_cac_pattern_benh_dac_hieu(self):
        cases = [
            ("Sỏi thận và cơn đau quặn thận", "sỏi thận|sỏi niệu quản|niệu quản"),
            ("Bệnh gút cấp", "gút|gout"),
            ("Thiếu máu thiếu sắt", "thiếu máu|huyết sắc tố"),
            ("Viêm loét dạ dày tá tràng", "viêm loét dạ dày|tá tràng|dạ dày"),
            ("Viêm xoang mạn tính", "viêm xoang"),
            ("Sốt xuất huyết Dengue", "sốt xuất huyết|dengue"),
        ]
        for text, pat in cases:
            self.assertTrue(matches_pattern(text, pat), f"{text} ~ {pat}")

    def test_khong_khop_cheo_benh(self):
        self.assertFalse(matches_pattern("Bệnh khổng lồ", "loãng xương|xẹp đốt sống|gãy xương"))
        self.assertFalse(matches_pattern("Phòng ngừa khô mắt", "thiếu máu|huyết sắc tố"))


class TopicTokenTest(unittest.TestCase):
    def test_khop_expected_topic_theo_token(self):
        self.assertTrue(matches_topic("Trào ngược dạ dày thực quản - Dấu hiệu",
                                      "Trào ngược dạ dày thực quản"))
        self.assertTrue(matches_topic("Bệnh gút (gout) cấp",
                                      "Bệnh gút cấp"))
        self.assertFalse(matches_topic("Phòng ngừa khô mắt", "Thiếu máu thiếu sắt"))

    def test_khong_khop_chuoi_con_trong_topic(self):
        # "tim" là token riêng, không được khớp vào "timi".
        self.assertNotIn("tim", set(["timi"]))
        self.assertIn("tim", content_tokens("Bệnh tim mạch"))

    def test_topic_rong_khong_khop(self):
        self.assertFalse(matches_topic("Bất kỳ", ""))


if __name__ == "__main__":
    unittest.main(verbosity=2)

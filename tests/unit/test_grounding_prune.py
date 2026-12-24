"""`app/services/grounding.py` là công cụ ĐO offline, không chạy trong pipeline.

Test ở đây chốt đúng hành vi đang có (bỏ câu không bám ngữ cảnh, ngưỡng giữ
câu) để phần mô tả trong `data/DATA_CONTRACT.md` §3 khớp với code. Không đặt
ngưỡng mới, không nối module này vào pipeline.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services import grounding  # noqa: E402

CTX = [
    "Cúm là bệnh nhiễm trùng đường hô hấp do virus cúm gây ra. "
    "Sốt và ho là triệu chứng thường gặp."
]
ANSWER = (
    "- Cúm do virus cúm gây ra.\n"
    "- Sốt và ho là triệu chứng thường gặp.\n"
    "- Uống kháng sinh 500mg mỗi ngày để diệt virus."
)


class TokenTest(unittest.TestCase):
    def test_bo_dau_va_tu_dung(self):
        self.assertEqual(grounding.tokens("Đau đầu"), {"dau"})
        # Từ dừng phải lọc được cả khi câu có dấu (bộ lọc lưu dạng không dấu).
        self.assertEqual(grounding.tokens("là gì có không"), set())

    def test_tu_mot_ky_tu_bi_loai(self):
        self.assertEqual(grounding.tokens("a b c"), set())


class PruneTest(unittest.TestCase):
    def test_bo_cau_khong_bam_ngu_canh(self):
        out, ratio = grounding.prune(ANSWER, CTX)
        self.assertNotIn("kháng sinh", out)
        self.assertNotIn("500mg", out)
        self.assertIn("Cúm do virus cúm gây ra", out)
        self.assertAlmostEqual(ratio, 2 / 3)

    def test_giu_nguyen_thu_tu_va_dau_gach(self):
        out, _ = grounding.prune("- Một: cúm do virus cúm.\n- Hai: sốt và ho.", CTX)
        self.assertEqual(out.splitlines()[0].startswith("- "), True)
        self.assertLess(out.index("Một"), out.index("Hai"))

    def test_ti_le_thap_thi_tra_rong(self):
        out, ratio = grounding.prune("Hôm nay trời đẹp và nhiều mây.", CTX)
        self.assertEqual(out, "")
        self.assertLess(ratio, grounding.MIN_KEEP)

    def test_ngu_canh_rong_thi_tra_rong(self):
        self.assertEqual(grounding.prune(ANSWER, []), ("", 0.0))

    def test_nguong_tuy_chinh(self):
        strict, ratio_strict = grounding.prune(ANSWER, CTX, min_support=1.01)
        loose, ratio_loose = grounding.prune(ANSWER, CTX, min_support=0.1)
        self.assertEqual(strict, "", "ngưỡng cao thì không câu nào đủ")
        self.assertGreater(ratio_loose, ratio_strict)
        self.assertIn("kháng sinh", loose, "ngưỡng rất thấp thì giữ hết")

    def test_report_khop_voi_prune(self):
        _, ratio = grounding.prune(ANSWER, CTX)
        rep = grounding.report(ANSWER, CTX)
        self.assertEqual(rep["n"], 3)
        self.assertEqual(rep["kept"], 2)
        self.assertAlmostEqual(rep["ratio"], ratio)
        self.assertGreater(rep["mean"], rep["min"])


class NotWiredTest(unittest.TestCase):
    """Chống hồi quy tài liệu: module này không được import ở runtime."""

    def test_pipeline_khong_import_grounding(self):
        source = (ROOT / "app" / "services" / "pipeline.py").read_text(encoding="utf-8")
        self.assertNotIn("import grounding", source)
        self.assertNotIn("from app.services.grounding", source)


if __name__ == "__main__":
    unittest.main(verbosity=2)

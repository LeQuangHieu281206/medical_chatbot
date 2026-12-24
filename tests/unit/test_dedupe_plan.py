"""Kế hoạch gộp trùng của `scripts/dedupe_kb.py`.

Quy tắc (sau khi siết an toàn):

1. Thành phần liên thông (union-find của `find_duplicates` + nhóm trùng khít) dùng
   để **phát hiện nhóm ứng viên**. Mỗi dòng chỉ thuộc một thành phần.
2. Trùng khít (cùng câu sau chuẩn hoá) luôn được gộp.
3. Gần trùng chỉ bị xoá khi **Jaccard trực tiếp với bản giữ** >= `JACCARD_MIN`
   (0,70). Jaccard không bắc cầu nên dòng chỉ "nối qua dây chuyền" được **giữ
   lại** và báo cần xem tay, không bị xoá.

`find_duplicates` được thay bằng stub ở các test cấu trúc; test bắc cầu dùng câu
thật + shingle thật.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.data_quality import JACCARD_MIN, find_duplicates  # noqa: E402
from scripts import dedupe_kb  # noqa: E402


def row(question: str, answer: str = "đáp án", link: str = "") -> dict:
    return {"question": question, "answer": answer, "source": "test", "link": link}


def members(keep, drops, hold):
    return sorted([keep, *drops, *hold])


class PlanExactTest(unittest.TestCase):
    def test_gop_trung_khit_giu_ban_co_nguon(self):
        rows = [row("Đau đầu", "ngắn"), row("đau  đầu!", "dài hơn", "http://x"),
                row("Đau đầu ", "vừa", "")]
        plan = dedupe_kb.plan(rows, near=False)
        self.assertEqual(len(plan), 1)
        keep, drop_ids, why, hold = plan[0]
        self.assertEqual(keep, 1, "giữ bản có nguồn")
        self.assertEqual(drop_ids, [0, 2])
        self.assertEqual(hold, [])
        self.assertEqual(why, "trùng khít")

    def test_khong_co_trung_thi_khong_lam_gi(self):
        self.assertEqual(dedupe_kb.plan([row("a"), row("b")], near=False), [])


class PlanOverlapTest(unittest.TestCase):
    """Cấu trúc chồng lấn: mọi cặp trong thành phần đều được coi là đủ giống."""

    def setUp(self):
        self.rows = [
            row("đau đầu kéo dài", "a"), row("đau đầu kéo dài", "b"),
            row("đau đầu kéo dài kèm sốt", "c"), row("sốt cao", "d"),
            row("sốt cao kèm ho", "e"), row("ho khan", "f"),
            row("ho khan về đêm", "g"),
        ]

    def _plan(self, near_groups, near=True, similarity=0.9):
        with mock.patch.object(dedupe_kb, "find_duplicates",
                               return_value=(near_groups, [])), \
                mock.patch.object(dedupe_kb, "near_similarity",
                                  side_effect=lambda *a, **k: similarity):
            return dedupe_kb.plan(self.rows, near=near)

    def test_trung_khit_ab_va_gan_trung_abc(self):
        plan = self._plan({0: [0, 1, 2]})
        self.assertEqual(len(plan), 1)
        keep, drops, why, hold = plan[0]
        self.assertEqual(members(keep, drops, hold), [0, 1, 2])
        self.assertEqual(len(drops), 2, "cả hai bản còn lại đều đủ giống bản giữ")
        self.assertEqual(hold, [])
        self.assertEqual(why, "gần trùng")

    def test_trung_khit_ab_va_gan_trung_acd(self):
        plan = self._plan({0: [0, 2, 3]})
        keep, drops, _why, hold = plan[0]
        self.assertEqual(members(keep, drops, hold), [0, 1, 2, 3])
        self.assertEqual(hold, [])

    def test_gan_trung_ab_va_bc(self):
        plan = self._plan({0: [0, 1], 1: [1, 2]})
        self.assertEqual(len(plan), 1)
        keep, drops, _why, hold = plan[0]
        self.assertEqual(members(keep, drops, hold), [0, 1, 2])

    def test_gan_trung_abc_va_cde(self):
        plan = self._plan({0: [3, 4, 5], 1: [5, 6, 3]})
        self.assertEqual([members(k, d, h) for k, d, _w, h in plan], [[0, 1], [3, 4, 5, 6]])

    def test_mot_id_trong_nhieu_nhom_chi_bi_xoa_mot_lan(self):
        plan = self._plan({0: [0, 1], 1: [1, 2], 2: [2, 3], 3: [3, 4]})
        dropped = [i for _, drops, _w, _h in plan for i in drops]
        self.assertEqual(len(dropped), len(set(dropped)))
        self.assertEqual([members(k, d, h) for k, d, _w, h in plan], [[0, 1, 2, 3, 4]])

    def test_con_quan_he_hop_le_khac_khong_bi_bo(self):
        plan = self._plan({0: [0, 1], 1: [0, 1, 2, 3]})
        keep, drops, _why, hold = plan[0]
        self.assertEqual(members(keep, drops, hold), [0, 1, 2, 3])

    def test_nhom_gan_trung_roi_nhau_van_tach(self):
        plan = self._plan({2: [3, 4], 3: [5, 6]})
        self.assertEqual([members(k, d, h) for k, d, _w, h in plan],
                         [[0, 1], [3, 4], [5, 6]])

    def test_thu_tu_on_dinh_theo_chi_so_nho_nhat(self):
        plan = self._plan({2: [5, 6], 3: [3, 4]})
        self.assertEqual([min(members(k, d, h)) for k, d, _w, h in plan], [0, 3, 5])

    def test_khong_du_giong_ban_giu_thi_giu_lai(self):
        plan = self._plan({2: [3, 4]}, similarity=0.5)
        self.assertEqual(len(plan), 2)
        for keep, drops, _why, hold in plan:
            if keep == 3:
                self.assertEqual(drops, [], "4 không đủ giống 3 nên không bị xoá")
                self.assertEqual(hold, [4])


    def test_near_tat_thi_bo_qua_nhom_gan_trung(self):
        plan = self._plan({0: [3, 4]}, near=False)
        self.assertEqual([members(k, d, h) for k, d, _w, h in plan], [[0, 1]])


class TransitivityTest(unittest.TestCase):
    """A~B và B~C nhưng A không đủ giống C: C phải được giữ lại."""

    TOKENS = [f"x{i}" for i in range(1, 31)]
    A = " ".join(TOKENS[:30])
    B = " ".join(TOKENS[:26] + ["y"])
    C = " ".join(TOKENS[:22] + ["y", "z"])

    def setUp(self):
        # A là bản giữ: có nguồn (pick_keeper ưu tiên link).
        self.rows = [row(self.A, "a" * 10, "http://a"),
                     row(self.B, "b" * 30),
                     row(self.C, "c" * 20)]

    def test_ba_cau_dung_nguong_bac_cau(self):
        ab = dedupe_kb.near_similarity(self.rows, 0, 1)
        bc = dedupe_kb.near_similarity(self.rows, 1, 2)
        ac = dedupe_kb.near_similarity(self.rows, 0, 2)
        self.assertGreaterEqual(ab, JACCARD_MIN)
        self.assertGreaterEqual(bc, JACCARD_MIN)
        self.assertLess(ac, JACCARD_MIN)
        self.assertGreater(cbc := bc, 0)  # noqa: F841 - giữ rõ ràng cho người đọc
        self.assertAlmostEqual(ab, 0.828, places=3)
        self.assertAlmostEqual(bc, 0.741, places=3)
        self.assertAlmostEqual(ac, 0.667, places=3)

    def test_find_duplicates_gom_ca_ba_thanh_mot_thanh_phan(self):
        groups, _pairs = find_duplicates(self.rows)
        self.assertEqual(len(groups), 1)
        self.assertEqual(sorted(next(iter(groups.values()))), [0, 1, 2])

    def test_chi_xoa_khi_du_giong_ban_giu(self):
        plan = dedupe_kb.plan(self.rows, near=True)
        self.assertEqual(len(plan), 1)
        keep, drops, why, hold = plan[0]
        self.assertEqual(keep, 0, "pick_keeper ưu tiên bản có nguồn")
        self.assertEqual(drops, [1], "B đủ giống A (0,83) nên bị gộp")
        self.assertEqual(hold, [2], "C chỉ giống A 0,67 → giữ lại để xem tay")
        self.assertIn("giữ 1 bản", why)

    def test_khong_co_dong_nao_bi_xoa_hai_lan(self):
        plan = dedupe_kb.plan(self.rows, near=True)
        dropped = [i for _k, d, _w, _h in plan for i in d]
        self.assertEqual(len(dropped), len(set(dropped)))

    def test_ke_hoach_on_dinh_giua_nhieu_lan_chay(self):
        first = dedupe_kb.plan(self.rows, near=True)
        second = dedupe_kb.plan(self.rows, near=True)
        self.assertEqual(first, second)

    def test_apply_giu_lai_dong_khong_du_giong(self):
        tmp = Path(tempfile.mkdtemp(prefix="dedupe-"))
        path = tmp / "kb.jsonl"
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n"
                                for r in self.rows), encoding="utf-8")
        backup_dir = tmp / "backup"
        with mock.patch.object(dedupe_kb, "BACKUP", backup_dir), \
                mock.patch.object(dedupe_kb, "ROOT", tmp):
            kept = dedupe_kb.apply(path, self.rows,
                                   dedupe_kb.plan(self.rows, near=True))
        self.assertEqual(kept, 2, "chỉ bỏ B, giữ A và C")
        saved = [json.loads(l)["question"]
                 for l in path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(saved, [self.A, self.C])
        self.assertEqual(len(list(backup_dir.glob("kb.jsonl.*.bak"))), 1)


class FindDuplicatesEvidenceTest(unittest.TestCase):
    def test_cac_nhom_gan_trung_khong_chong_lan(self):
        rows = [row("Sốt cao kéo dài ở trẻ em có nguy hiểm không"),
                row("Sốt cao kéo dài ở trẻ em có nguy hiểm gì"),
                row("Trẻ em sốt cao kéo dài có nguy hiểm không"),
                row("Ho khan về đêm nên uống thuốc gì"),
                row("Ho khan về đêm nên dùng thuốc gì"),
                row("Đau dạ dày sau khi ăn đồ cay")]
        groups, _ = find_duplicates(rows)
        seen = [i for ids in groups.values() for i in ids]
        self.assertEqual(len(seen), len(set(seen)))
        self.assertGreaterEqual(len(groups), 1)

    def test_trung_khit_nam_trong_nhom_gan_trung(self):
        rows = [row("Đau đầu kéo dài"), row("đau  đầu kéo dài!"),
                row("Đau đầu kéo dài kèm sốt")]
        groups, _ = find_duplicates(rows)
        union = {i for ids in groups.values() for i in ids}
        self.assertTrue({0, 1} <= union)


class ApplyTest(unittest.TestCase):
    def test_apply_chi_xoa_id_trong_ke_hoach_va_co_backup(self):
        tmp = Path(tempfile.mkdtemp(prefix="dedupe-"))
        path = tmp / "kb.jsonl"
        rows = [row("a", "1"), row("a", "2", "http://x"), row("b", "3")]
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                        encoding="utf-8")
        backup_dir = tmp / "backup"
        with mock.patch.object(dedupe_kb, "BACKUP", backup_dir), \
                mock.patch.object(dedupe_kb, "ROOT", tmp):
            kept = dedupe_kb.apply(path, rows, dedupe_kb.plan(rows, near=False))
        self.assertEqual(kept, 2)
        saved = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["answer"] for r in saved], ["2", "3"])
        self.assertEqual(len(list(backup_dir.glob("kb.jsonl.*.bak"))), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)

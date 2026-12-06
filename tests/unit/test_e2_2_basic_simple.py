"""Test cho pipeline đơn giản: resolve 326 ca null + validator + metric cơ bản.

Không gọi Ollama, không ghi vào artifact thật: dùng judge giả và thư mục tạm.
"""
from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "reports/evaluation/e2_2/tools"


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ris = load("resolve_insufficient_simple")
vrs = load("validate_resolved_simple")
bms = load("calculate_basic_metrics")


def row(qid="Q1", doc="d1", rel=None, status="insufficient_context", preview="ngắn",
        source="ai_silver_adjudicated", **extra):
    r = {"query_id": qid, "candidate_document_id": doc, "query": f"câu {qid}",
         "title": f"tiêu đề {doc}", "text_preview": preview, "relevance": rel,
         "review_status": status, "label_source": source, "review_note": ""}
    r.update(extra)
    return r


def pool_row(qid="Q1", doc="d1", preview="dài " * 40, dense=1, expansion=2, hybrid=3,
             rel=None):
    return {"query_id": qid, "candidate_document_id": doc, "query": f"câu {qid}",
            "title": f"tiêu đề {doc}", "text_preview": preview, "text_chars": 200,
            "rank_dense": dense, "rank_expansion": expansion, "rank_hybrid": hybrid,
            "relevance": rel}


class ParseLabelTest(unittest.TestCase):
    def test_json_label(self):
        self.assertEqual(ris.parse_label('{"r":2,"y":"ok"}')["relevance"], 2)

    def test_json_string_number(self):
        got = ris.parse_label('{"r":"1"}')
        self.assertEqual(got["relevance"], 1)
        self.assertEqual(got["review_status"], "reviewed")

    def test_code_fence(self):
        self.assertEqual(ris.parse_label('```json\n{"r":0}\n```')["relevance"], 0)

    def test_flat_object_with_relevance_key(self):
        self.assertEqual(ris.parse_label('{"relevance":2,"reason":"x"}')["relevance"], 2)

    def test_x_means_insufficient(self):
        got = ris.parse_label('{"r":"x"}')
        self.assertIsNone(got["relevance"])
        self.assertEqual(got["review_status"], "insufficient_context")

    def test_plain_text_fallback(self):
        self.assertEqual(ris.parse_label("r: 1")["relevance"], 1)

    def test_garbage_not_forced_to_zero(self):
        got = ris.parse_label("tôi không biết")
        self.assertIsNone(got["relevance"])
        self.assertFalse(got["parsed"])

    def test_status_is_derived_not_trusted(self):
        # model tự ghi status sai vẫn suy ra từ r
        got = ris.parse_label('{"r":0,"s":"insufficient_context"}')
        self.assertEqual(got["relevance"], 0)
        self.assertEqual(got["review_status"], "reviewed")


class PreviewTest(unittest.TestCase):
    def test_needs_resolve(self):
        self.assertTrue(ris.needs_resolve(row(rel=None)))
        for v in (0, 1, 2):
            self.assertFalse(ris.needs_resolve(row(rel=v)))

    def test_prefers_longer_pool_preview(self):
        idx = ris.preview_index([pool_row(preview="x" * 500)])
        text, chars = ris.preview_for(row(preview="ngắn"), idx, 600)
        self.assertEqual(len(text), 500)

    def test_keeps_old_when_pool_shorter(self):
        idx = ris.preview_index([pool_row(preview="ngắn")])
        text, _ = ris.preview_for(row(preview="y" * 400), idx, 600)
        self.assertEqual(len(text), 400)

    def test_respects_max_preview(self):
        idx = ris.preview_index([pool_row(preview="z" * 900)])
        text, _ = ris.preview_for(row(), idx, 600)
        self.assertEqual(len(text), 600)

    def test_missing_pool_record_falls_back(self):
        text, _ = ris.preview_for(row(preview="abc"), {}, 600)
        self.assertEqual(text, "abc")


class CompleteCaseTest(unittest.TestCase):
    def test_counts_queries_without_null(self):
        rows = [row("Q1", "d1", rel=2), row("Q1", "d2", rel=0),
                row("Q2", "d1", rel=None), row("Q3", "d1", rel=1)]
        self.assertEqual(ris.complete_case_queries(rows), 2)

    def test_all_complete(self):
        rows = [row("Q1", "d1", rel=0), row("Q2", "d1", rel=2)]
        self.assertEqual(ris.complete_case_queries(rows), 2)


class ResolveTest(unittest.TestCase):
    def setUp(self):
        self.rows = [
            row("Q1", "d1", rel=2, status="reviewed", source="ai_silver_agreed"),
            row("Q1", "d2", rel=None, source="ai_silver_adjudicated"),
            row("Q2", "d1", rel=None, source="ai_silver_resolved_600_preview"),
        ]
        self.pool = ris.preview_index([
            pool_row("Q1", "d2", preview="p" * 500),
            pool_row("Q2", "d1", preview="q" * 100),
        ])

    def test_labels_only_null_rows(self):
        out, stats = ris.resolve(self.rows, self.pool, "fake",
                                 judge=lambda p: '{"r":1,"y":"một phần"}')
        self.assertEqual(out[0]["relevance"], 2)
        self.assertEqual(out[0]["label_source"], "ai_silver_agreed")
        self.assertEqual(out[1]["relevance"], 1)
        self.assertEqual(out[1]["label_source"], ris.NEW_SOURCE)
        self.assertEqual(out[1]["resolved_preview_chars"], 500)

    def test_stats_before_after(self):
        _out, stats = ris.resolve(self.rows, self.pool, "fake", judge=lambda p: '{"r":2}')
        self.assertEqual(stats["null_before"], 2)
        self.assertEqual(stats["null_after"], 0)
        self.assertEqual(stats["newly_labeled"], 2)
        self.assertEqual(stats["complete_case_before"], 0)   # cả Q1, Q2 đều còn null
        self.assertEqual(stats["complete_case_after"], 2)
        self.assertEqual(stats["preview_longer"], 2)

    def test_null_result_kept_as_null(self):
        out, stats = ris.resolve(self.rows, self.pool, "fake", judge=lambda p: '{"r":"x"}')
        self.assertIsNone(out[1]["relevance"])
        self.assertEqual(out[1]["review_status"], "insufficient_context")
        self.assertEqual(stats["still_null"], 2)
        self.assertEqual(stats["null_after"], 2)

    def test_retry_used_when_output_unreadable(self):
        calls = {"n": 0}

        def judge(prompt):
            return "rác"

        def retry(prompt):
            calls["n"] += 1
            return '{"r":0}'

        out, _ = ris.resolve(self.rows, self.pool, "fake", judge=judge, retry=retry)
        self.assertEqual(calls["n"], 2)
        self.assertEqual(out[1]["relevance"], 0)

    def test_limit_only_resolves_first_rows(self):
        out, stats = ris.resolve(self.rows, self.pool, "fake", limit=1,
                                 judge=lambda p: '{"r":1}')
        self.assertEqual(stats["to_resolve"], 1)
        self.assertEqual(stats["null_after"], 1)
        self.assertEqual(out[2]["relevance"], None)

    def test_original_rows_never_get_new_source(self):
        out, _ = ris.resolve(self.rows, self.pool, "fake", judge=lambda p: '{"r":1}')
        self.assertEqual(out[0]["label_source"], "ai_silver_agreed")


class ValidatorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.pool = [pool_row("Q1", "d1", preview="p" * 100),
                     pool_row("Q1", "d2", preview="q" * 100)]
        self.merged = [row("Q1", "d1", rel=2, status="reviewed"),
                       row("Q1", "d2", rel=None)]
        self.good = [row("Q1", "d1", rel=2, status="reviewed", source="ai_silver_agreed",
                         preview="p" * 100),
                     row("Q1", "d2", rel=1, status="reviewed", source=ris.NEW_SOURCE,
                         preview="q" * 100)]
        self._old = (vrs.META, vrs.TARGET)
        vrs.META = self.dir / "meta.json"
        vrs.TARGET = self.dir / "labels.jsonl"

    def tearDown(self):
        vrs.META, vrs.TARGET = self._old
        self.tmp.cleanup()

    def test_good_file_passes(self):
        rep = vrs.validate(self.good, self.merged, self.pool)
        self.assertTrue(rep["PASSED"], rep["errors"])
        self.assertEqual(rep["new_labels"], 1)
        self.assertEqual(rep["complete_case_queries"], 1)

    def test_detects_duplicate(self):
        rep = vrs.validate(self.good + [self.good[0]], self.merged, self.pool)
        self.assertFalse(rep["PASSED"])
        self.assertEqual(rep["duplicate_keys"], 1)

    def test_detects_unknown_and_missing(self):
        bad = [self.good[0], row("Q1", "dx", rel=0, preview="p" * 100)]
        rep = vrs.validate(bad, self.merged, self.pool)
        self.assertFalse(rep["PASSED"])
        self.assertEqual(rep["unknown_candidates"], 1)
        self.assertEqual(rep["missing_candidates"], 1)

    def test_detects_invalid_label(self):
        bad = [self.good[0], row("Q1", "d2", rel=5, preview="q" * 100)]
        rep = vrs.validate(bad, self.merged, self.pool)
        self.assertFalse(rep["PASSED"])

    def test_detects_changed_old_label(self):
        bad = [row("Q1", "d1", rel=0, status="reviewed", source="ai_silver_agreed",
                   preview="p" * 100), self.good[1]]
        rep = vrs.validate(bad, self.merged, self.pool)
        self.assertFalse(rep["PASSED"])
        self.assertTrue(any("nhãn cũ" in e for e in rep["errors"]))

    def test_detects_null_with_reviewed_status(self):
        bad = [self.good[0], row("Q1", "d2", rel=None, status="reviewed",
                                 source=ris.NEW_SOURCE, preview="q" * 100)]
        rep = vrs.validate(bad, self.merged, self.pool)
        self.assertFalse(rep["PASSED"])

    def test_meta_mismatch_warns(self):
        vrs.META.write_text(json.dumps({"null_after": 99}), encoding="utf-8")
        rep = vrs.validate(self.good, self.merged, self.pool)
        self.assertTrue(rep["warnings"])


class BasicMetricsTest(unittest.TestCase):
    def build(self):
        pool = []
        labels = {}
        # Q1: hybrid đúng ngay hạng 1, dense ở hạng 3
        for doc, d, e, h, rel in [("a", 3, 1, 1, 2), ("b", 1, 2, 2, 0), ("c", 2, 3, 3, 1)]:
            pool.append(pool_row("Q1", doc, dense=d, expansion=e, hybrid=h))
            labels[("Q1", doc)] = rel
        # Q2: cả ba đều 0
        for doc, d, e, h in [("a", 1, 1, 1), ("b", 2, 2, 2)]:
            pool.append(pool_row("Q2", doc, dense=d, expansion=e, hybrid=h))
            labels[("Q2", doc)] = 0
        return pool, labels

    def test_hybrid_hit_at_1(self):
        pool, labels = self.build()
        m = bms.query_metrics([r for r in pool if r["query_id"] == "Q1"], labels, "hybrid")
        self.assertEqual(m["hit@1"], 1.0)
        self.assertEqual(m["strict_hit@1"], 1.0)
        self.assertAlmostEqual(m["mrr"], 1.0)
        self.assertAlmostEqual(m["precision@5"], 2 / 3)

    def test_dense_miss_at_1_hit_at_3(self):
        pool, labels = self.build()
        m = bms.query_metrics([r for r in pool if r["query_id"] == "Q1"], labels, "dense")
        self.assertEqual(m["hit@1"], 0.0)
        self.assertEqual(m["hit@3"], 1.0)
        self.assertAlmostEqual(m["mrr"], 0.5)   # hạng 1 là 0, hạng 2 là 1

    def test_unlabeled_query_returns_none(self):
        pool, labels = self.build()
        labels[("Q1", "b")] = None
        self.assertIsNone(bms.query_metrics([r for r in pool if r["query_id"] == "Q1"],
                                            labels, "dense"))

    def test_evaluate_counts_complete_case(self):
        pool, labels = self.build()
        res = bms.evaluate(pool, labels)
        self.assertEqual(res["n_queries_total"], 2)
        self.assertEqual(res["n_queries_complete_case"], 2)
        self.assertEqual(res["complete_case"]["hybrid"]["hit@1"], 0.5)
        self.assertEqual(res["complete_case"]["dense"]["hit@1"], 0.0)

    def test_query_with_null_is_dropped(self):
        pool, labels = self.build()
        labels[("Q2", "a")] = None
        res = bms.evaluate(pool, labels)
        self.assertEqual(res["n_queries_complete_case"], 1)
        self.assertEqual(res["n_queries_dropped"], 1)

    def test_examples_collects_good_and_bad(self):
        pool, labels = self.build()
        ex = bms.examples(pool, labels, "hybrid", n=2)
        self.assertEqual(len(ex["good"]), 1)          # Q1 hạng 1 = 2
        self.assertEqual(len(ex["bad"]), 1)           # Q2 cả top-5 = 0

    def test_report_contains_required_sections(self):
        pool, labels = self.build()
        res = bms.evaluate(pool, labels)
        md = bms.build_report(res, {"model": "fake", "null_after": 0,
                                    "null_before": 2, "complete_case_before": 0,
                                    "complete_case_after": 2, "max_preview": 600,
                                    "preview_before_avg": 100, "preview_after_avg": 200,
                                    "preview_longer": 1, "to_resolve": 2},
                             bms.examples(pool, labels))
        for needle in ("## 1. Dữ liệu", "## 2. Cách chấm", "## 5. Số query",
                       "Hit@1", "MRR", "## 9. Giới hạn", "không có bác sĩ"):
            self.assertIn(needle, md)


if __name__ == "__main__":
    unittest.main()

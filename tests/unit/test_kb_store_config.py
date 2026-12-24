"""Nhóm B #3: một nguồn cấu hình duy nhất cho tên collection.

Kiểm tra `kb_store` (nguồn duy nhất), `topic_filter`/`pipeline` (phía đọc) và
`ingest_vimedaqa` (phía ghi) không tự ghép tên collection bằng hậu tố.

Không cần model, ChromaDB hay mạng.

Chạy:
    .venv/bin/python -m unittest tests/unit/test_kb_store_config.py -v
"""
import importlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.services import ingest_kb, ingest_vimedaqa, kb_store, topic_filter  # noqa: E402
from app.services import pipeline  # noqa: E402


class KbStoreConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="kb-store-test-"))
        self._patches = [
            mock.patch.object(kb_store, "_DB_DIR", self.tmp),
            mock.patch.object(kb_store, "EMBED_STAMP", self.tmp / "embed_model.txt"),
        ]
        for patcher in self._patches:
            patcher.start()
        env = {k: v for k, v in os.environ.items()
               if k not in ("KB_COLLECTION", "KB_ENCY_COLLECTION")}
        self._env = mock.patch.dict(os.environ, env, clear=True)
        self._env.start()

    def tearDown(self):
        self._env.stop()
        for patcher in reversed(self._patches):
            patcher.stop()

    # ---------- thứ tự ưu tiên ----------

    def test_defaults_when_nothing_configured(self):
        self.assertEqual(kb_store.active_name("kb"), "medical_kb_v3")
        self.assertEqual(kb_store.active_name("ency"), "medical_kb_vimedaqa")
        self.assertEqual(kb_store.active_base("kb"), "medical_kb_v3")

    def test_env_overrides_kb_without_touching_ency(self):
        with mock.patch.dict(os.environ, {"KB_COLLECTION": "medical_kb_thu"}):
            self.assertEqual(kb_store.active_name("kb"), "medical_kb_thu")
            self.assertEqual(kb_store.active_name("ency"), "medical_kb_vimedaqa")

    def test_env_overrides_ency_without_touching_kb(self):
        with mock.patch.dict(os.environ, {"KB_ENCY_COLLECTION": "ency_thu"}):
            self.assertEqual(kb_store.active_name("ency"), "ency_thu")
            self.assertEqual(kb_store.active_name("kb"), "medical_kb_v3")

    def test_manifest_drives_active_and_base(self):
        name = kb_store.build_name("medical_kb_v3")
        kb_store.write_manifest("kb", {"active": name, "base": "medical_kb_v3",
                                       "previous": "medical_kb_v3"})
        self.assertEqual(kb_store.active_name("kb"), name)
        self.assertEqual(kb_store.active_base("kb"), "medical_kb_v3")
        # Kho bách khoa không bị ảnh hưởng bởi con trỏ KB.
        self.assertEqual(kb_store.active_name("ency"), "medical_kb_vimedaqa")

    def test_env_wins_over_manifest(self):
        kb_store.write_manifest("kb", {"active": "tu-con-tro", "base": "medical_kb_v3"})
        with mock.patch.dict(os.environ, {"KB_COLLECTION": "tu-env"}):
            self.assertEqual(kb_store.active_name("kb"), "tu-env")

    # ---------- nguồn cấu hình ----------

    def test_config_source_reports_env_pointer_default(self):
        self.assertEqual(kb_store.config("kb"), ("default", "medical_kb_v3"))
        self.assertEqual(kb_store.config_source("kb"), "default")

        name = kb_store.build_name("medical_kb_v3")
        kb_store.write_manifest("kb", {"active": name, "base": "medical_kb_v3"})
        self.assertEqual(kb_store.config("kb"), ("pointer", name))

        with mock.patch.dict(os.environ, {"KB_COLLECTION": "env-kb"}):
            self.assertEqual(kb_store.config("kb"), ("env", "env-kb"))

    def test_active_embed_model_only_when_pointer_is_authoritative(self):
        name = kb_store.build_name("medical_kb_v3")
        kb_store.write_manifest("kb", {"active": name, "base": "medical_kb_v3",
                                       "embed_model": "model-cu"})
        self.assertEqual(kb_store.active_embed_model("kb"), "model-cu")
        # env ghi đè sang collection khác: model của con trỏ không còn đúng.
        with mock.patch.dict(os.environ, {"KB_COLLECTION": "env-kb"}):
            self.assertEqual(kb_store.active_embed_model("kb"), "")

    def test_corrupt_manifest_falls_back_to_default(self):
        kb_store.manifest_path("kb").write_text("{không phải json", encoding="utf-8")
        self.assertEqual(kb_store.read_manifest("kb"), {})
        self.assertEqual(kb_store.active_name("kb"), "medical_kb_v3")

    def test_manifest_write_is_atomic_and_leaves_no_tmp(self):
        kb_store.write_manifest("kb", {"active": "a", "base": "b"})
        leftovers = [p.name for p in self.tmp.iterdir() if p.name.endswith(".tmp")]
        self.assertEqual(leftovers, [])
        self.assertEqual(json.loads(kb_store.manifest_path("kb").read_text())["active"], "a")

    def test_unknown_kind_is_rejected(self):
        with self.assertRaises(ValueError):
            kb_store.manifest_path("khong-co")

    # ---------- tên staging ----------

    def test_build_name_has_build_suffix_and_is_valid(self):
        name = kb_store.build_name("medical_kb_v3")
        self.assertTrue(name.startswith("medical_kb_v3__build_"))
        self.assertTrue(kb_store.is_build_name(name))
        self.assertFalse(kb_store.is_build_name("medical_kb_v3"))

    def test_build_name_respects_chroma_length_limit(self):
        name = kb_store.build_name("x" * 80)
        self.assertLessEqual(len(name), 63)
        self.assertTrue(kb_store.is_build_name(name))
        self.assertRegex(name, r"^[A-Za-z0-9][A-Za-z0-9._-]*[A-Za-z0-9]$")

    def test_build_name_sanitizes_and_never_uses_suffix_concat(self):
        name = kb_store.build_name("kho bách khoa!")
        self.assertNotRegex(name, r"[^A-Za-z0-9._-]")
        self.assertNotIn("_vimedaqa", name)

    # ---------- phía đọc dùng chung cấu hình ----------

    def test_topic_filter_reads_from_kb_store(self):
        # topic_filter đọc cấu hình lúc import, nên nạp lại để so với kb_store hiện tại.
        mod = importlib.reload(topic_filter)
        self.assertEqual(mod.COLLECTION, kb_store.active_name("kb"))
        self.assertEqual(mod.ENCY_COLLECTION, kb_store.active_name("ency"))
        self.assertEqual(mod.DB_PATH, kb_store.DB_PATH)
        self.assertEqual(mod.EMBED_STAMP, kb_store.EMBED_STAMP)
        self.assertEqual(mod.EMBED_MODEL, kb_store.EMBED_MODEL)

    def test_pipeline_does_not_redefine_ency_collection(self):
        self.assertEqual(pipeline.ENCY_COLLECTION, topic_filter.ENCY_COLLECTION)
        self.assertEqual(pipeline.COLLECTION, topic_filter.COLLECTION)

    def test_kb_env_does_not_change_ency_in_topic_filter(self):
        try:
            with mock.patch.dict(os.environ, {"KB_COLLECTION": "medical_kb_thu"}):
                mod = importlib.reload(topic_filter)
                self.assertEqual(mod.COLLECTION, "medical_kb_thu")
                self.assertEqual(mod.ENCY_COLLECTION, "medical_kb_vimedaqa")
        finally:
            importlib.reload(topic_filter)

    def test_ency_env_does_not_change_kb_in_topic_filter(self):
        try:
            with mock.patch.dict(os.environ, {"KB_ENCY_COLLECTION": "ency_thu"}):
                mod = importlib.reload(topic_filter)
                self.assertEqual(mod.ENCY_COLLECTION, "ency_thu")
                self.assertEqual(mod.COLLECTION, "medical_kb_v3")
        finally:
            importlib.reload(topic_filter)

    # ---------- phía ghi dùng chung cấu hình ----------

    def test_ingest_vimedaqa_targets_ency_collection(self):
        # Bản cũ tạo f"{COLLECTION}_vimedaqa"; thuộc tính đó phải biến mất.
        self.assertFalse(hasattr(ingest_vimedaqa, "NEW_COLLECTION"))
        self.assertEqual(kb_store.active_base("ency"), "medical_kb_vimedaqa")
        self.assertEqual(kb_store.build_name(kb_store.active_base("ency"))
                         .split("__build_")[0], "medical_kb_vimedaqa")

    def test_ingest_vimedaqa_metadata_is_usable(self):
        meta = ingest_vimedaqa._metadata({
            "title": "", "keyword": "cúm", "url": "http://x", "topic": "disease"})
        self.assertEqual(meta["source"], "ViMedAQA")
        self.assertEqual(meta["question"], "cúm")
        self.assertEqual(meta["link"], "http://x")

    def test_topic_filter_prefers_manifest_over_stamp(self):
        # File dấu cũ ghi model khác, nhưng con trỏ (nguồn mới) khớp cấu hình:
        # không được báo lệch vì collection mới đã có embed_model đúng.
        from app.services import topic_filter as tf

        kb_store.EMBED_STAMP.write_text("model-rat-cu", encoding="utf-8")
        name = kb_store.build_name("medical_kb_v3")
        kb_store.write_manifest("kb", {"active": name, "base": "medical_kb_v3",
                                       "embed_model": kb_store.EMBED_MODEL})

        class _Col:
            metadata = {}

        bot = tf.TopicFilter.__new__(tf.TopicFilter)
        bot.collection = _Col()
        with mock.patch.object(tf, "COLLECTION", name):
            self.assertIsNone(bot._check_embed_model())

    def test_topic_filter_reports_mismatch_from_manifest(self):
        from app.services import topic_filter as tf

        name = kb_store.build_name("medical_kb_v3")
        kb_store.write_manifest("kb", {"active": name, "base": "medical_kb_v3",
                                       "embed_model": "model-khac"})

        class _Col:
            metadata = {}

        bot = tf.TopicFilter.__new__(tf.TopicFilter)
        bot.collection = _Col()
        with mock.patch.object(tf, "COLLECTION", name):
            msg = bot._check_embed_model()
        self.assertIn("model-khac", msg)

    def test_ingest_kb_cli_help_works_from_repo_root(self):
        # Tài liệu hướng dẫn chạy trực tiếp `python app/services/ingest_kb.py`
        # nên script phải tự thêm repo root vào sys.path.
        proc = subprocess.run(
            [sys.executable, "app/services/ingest_kb.py", "--help"],
            cwd=str(ROOT), capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("--rollback", proc.stdout)
        self.assertIn("--status", proc.stdout)

    def test_ingest_kb_defaults_follow_active_config(self):
        self.assertEqual(kb_store.active_base("kb"), "medical_kb_v3")
        # ingest_kb không còn hard-code DB_PATH riêng.
        self.assertEqual(ingest_kb.kb_store.DB_PATH, kb_store.DB_PATH)


if __name__ == "__main__":
    unittest.main()

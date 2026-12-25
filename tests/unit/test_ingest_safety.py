"""Nhóm B #4: nạp KB theo Build → Validate → Activate, không làm mất KB đang chạy.

Chỉ dùng ChromaDB ở thư mục tạm và embedder giả (vector 8 chiều, không tải model).
Không kết nối vào `app/db/chroma_db` của dự án.

Chạy:
    .venv/bin/python -m unittest tests/unit/test_ingest_safety.py -v
"""
import contextlib
import io
import itertools
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import chromadb  # noqa: E402

from app.services import ingest_kb, kb_store  # noqa: E402


class _Arr:
    def __init__(self, values):
        self._values = values

    def tolist(self):
        return self._values


class FakeEmbedder:
    """Vector tất định, đủ để ChromaDB chạy thật mà không cần torch."""

    def __init__(self, dim=8, fail_at_call=None, raise_on_encode=False):
        self.dim = dim
        self.calls = 0
        self.fail_at_call = fail_at_call
        self.raise_on_encode = raise_on_encode

    def get_sentence_embedding_dimension(self):
        return self.dim

    def encode(self, texts, normalize_embeddings=True, batch_size=64):
        self.calls += 1
        if self.raise_on_encode or (
                self.fail_at_call is not None and self.calls >= self.fail_at_call):
            raise RuntimeError("hết RAM khi nhúng")
        out = []
        for text in texts:
            base = sum(map(ord, text)) % 13
            out.append([float((base + i) % 7) + 0.1 for i in range(self.dim)])
        return _Arr(out)


def _rows(n, source="test"):
    return [{"question": f"câu hỏi {i}", "answer": f"câu trả lời {i}",
             "source": source, "link": f"http://x/{i}"} for i in range(n)]


class _FlakyCollection:
    """Bọc collection thật, lỗi khi ghi sau `fail_after` bản ghi."""

    def __init__(self, real, fail_after):
        self._real = real
        self._fail_after = fail_after
        self._written = 0

    def __getattr__(self, item):
        return getattr(self._real, item)

    def add(self, ids, embeddings, documents, metadatas):
        if self._written >= self._fail_after:
            raise RuntimeError("ChromaDB ghi lỗi (đĩa đầy)")
        self._written += len(ids)
        return self._real.add(ids=ids, embeddings=embeddings,
                              documents=documents, metadatas=metadatas)


class _FlakyClient:
    def __init__(self, real, fail_after):
        self._real = real
        self._fail_after = fail_after

    def __getattr__(self, item):
        return getattr(self._real, item)

    def create_collection(self, name, metadata=None):
        return _FlakyCollection(
            self._real.create_collection(name, metadata=metadata), self._fail_after)


class IngestSafetyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="kb-ingest-test-"))
        cls.client = chromadb.PersistentClient(path=str(cls.tmp))
        cls._names = itertools.count()

    def setUp(self):
        # Các hàm ingest log bằng print; giữ output test gọn.
        self._quiet = contextlib.redirect_stdout(io.StringIO())
        self._quiet.__enter__()
        self._patches = [
            mock.patch.object(kb_store, "_DB_DIR", self.tmp),
            mock.patch.object(kb_store, "EMBED_STAMP", self.tmp / "embed_model.txt"),
        ]
        for patcher in self._patches:
            patcher.start()
        (self.tmp / "active_kb.json").unlink(missing_ok=True)
        (self.tmp / "active_ency.json").unlink(missing_ok=True)

    def tearDown(self):
        for patcher in reversed(self._patches):
            patcher.stop()
        self._quiet.__exit__(None, None, None)

    def name(self, prefix="kb"):
        return f"{prefix}-{next(self._names):03d}"

    # ---------- build + validate ----------

    def test_build_then_validate_passes(self):
        name = self.name()
        written = ingest_kb.build(self.client, FakeEmbedder(), _rows(5), name)
        self.assertEqual(written, 5)
        self.assertEqual(self.client.get_collection(name).count(), 5)
        self.assertEqual(ingest_kb.validate(self.client, name, FakeEmbedder()), [])

    def test_empty_collection_is_rejected(self):
        name = self.name()
        self.client.create_collection(name, metadata={"hnsw:space": "cosine"})
        problems = ingest_kb.validate(self.client, name, FakeEmbedder())
        self.assertTrue(any("rỗng" in p for p in problems), problems)

    def test_missing_collection_is_rejected(self):
        problems = ingest_kb.validate(self.client, "khong-ton-tai", FakeEmbedder())
        self.assertTrue(any("không mở được" in p for p in problems), problems)

    def test_count_mismatch_is_rejected(self):
        name = self.name()
        ingest_kb.build(self.client, FakeEmbedder(), _rows(4), name)
        col = self.client.get_collection(name)
        col.delete(ids=["kb_0"])
        problems = ingest_kb.validate(self.client, name, FakeEmbedder(), expected=4)
        self.assertTrue(any("số bản ghi" in p for p in problems), problems)

    def test_bad_metadata_is_rejected(self):
        name = self.name()
        ingest_kb.build(self.client, FakeEmbedder(), _rows(2), name)
        col = self.client.get_collection(name)
        col.add(ids=["rác"], embeddings=[[0.1] * 8], documents=["x"],
                metadatas=[{"source": "", "question": ""}])
        problems = ingest_kb.validate(self.client, name, FakeEmbedder(), expected=3)
        self.assertTrue(any("metadata" in p for p in problems), problems)

    def test_wrong_vector_dimension_is_rejected(self):
        name = self.name()
        ingest_kb.build(self.client, FakeEmbedder(dim=8), _rows(3), name)
        problems = ingest_kb.validate(self.client, name, FakeEmbedder(dim=99))
        # ChromaDB báo lỗi ngay ở truy vấn; nếu nó chấp nhận thì kiểm tra số chiều
        # của mình phải bắt được. Cả hai đường đều phải chặn activate.
        self.assertTrue(
            any("chiều" in p or "dimension" in p for p in problems), problems)

    def test_query_failure_is_rejected(self):
        name = self.name()
        ingest_kb.build(self.client, FakeEmbedder(), _rows(3), name)
        problems = ingest_kb.validate(
            self.client, name, FakeEmbedder(raise_on_encode=True))
        self.assertTrue(any("truy vấn kiểm tra lỗi" in p for p in problems), problems)

    # ---------- lỗi giữa chừng không làm mất KB đang chạy ----------

    def test_embed_failure_keeps_live_collection_and_pointer(self):
        live = self.name("live")
        ingest_kb.build(self.client, FakeEmbedder(), _rows(5), live)
        ingest_kb.activate("kb", live, {"rows": 5, "base": "kb"})
        before = kb_store.read_manifest("kb")

        staging = self.name("staging")
        with self.assertRaises(ingest_kb.EmbedError) as ctx:
            ingest_kb.build(self.client, FakeEmbedder(fail_at_call=2), _rows(20),
                            staging, batch=4)
        self.assertIn("batch 2", str(ctx.exception))
        self.assertEqual(self.client.get_collection(live).count(), 5)
        self.assertEqual(kb_store.read_manifest("kb"), before)

    def test_write_failure_keeps_live_collection_and_pointer(self):
        live = self.name("live")
        ingest_kb.build(self.client, FakeEmbedder(), _rows(5), live)
        ingest_kb.activate("kb", live, {"rows": 5, "base": "kb"})
        before = kb_store.read_manifest("kb")

        flaky = _FlakyClient(self.client, fail_after=4)
        with self.assertRaises(ingest_kb.WriteError) as ctx:
            ingest_kb.build(flaky, FakeEmbedder(), _rows(20), self.name("staging"),
                            batch=4)
        self.assertIn("ChromaDB ghi lỗi", str(ctx.exception))
        self.assertEqual(self.client.get_collection(live).count(), 5)
        self.assertEqual(kb_store.read_manifest("kb"), before)

    def test_data_error_is_distinguished_from_embed_error(self):
        bad = self.tmp / "bad.jsonl"
        bad.write_text('{"question": "a", "answer": "b", "source": "c"}\n'
                       '{không phải json}\n', encoding="utf-8")
        with self.assertRaises(ingest_kb.DataError):
            ingest_kb.load_rows(bad)
        good = self.tmp / "good.jsonl"
        good.write_text('{"question": "a", "answer": "b", "source": "c"}\n'
                        '{"question": "", "answer": "b", "source": "c"}\n',
                        encoding="utf-8")
        rows, skipped = ingest_kb.load_rows(good)
        self.assertEqual((len(rows), skipped), (1, 1))

    def test_append_mode_does_not_check_unknown_total(self):
        name = self.name("append")
        ingest_kb.build(self.client, FakeEmbedder(), _rows(3), name)
        ingest_kb.build(self.client, FakeEmbedder(), _rows(3), name,
                        append=True, id_prefix="them")
        self.assertEqual(self.client.get_collection(name).count(), 6)
        self.assertEqual(
            ingest_kb.validate(self.client, name, FakeEmbedder(), expected=None), [])

    # ---------- activate / rollback ----------

    def test_activate_then_rollback_restores_previous(self):
        old = self.name("old")
        ingest_kb.build(self.client, FakeEmbedder(), _rows(5), old)
        ingest_kb.activate("kb", old, {"rows": 5, "base": "medical_kb_v3"})
        new = self.name("new")
        ingest_kb.build(self.client, FakeEmbedder(), _rows(7), new)

        data = ingest_kb.activate("kb", new, {"rows": 7, "base": "medical_kb_v3"})
        self.assertEqual(data["active"], new)
        self.assertEqual(data["previous"], old)
        self.assertEqual(kb_store.active_name("kb"), new)

        rolled = ingest_kb.rollback("kb", self.client)
        self.assertEqual(rolled["active"], old)
        self.assertEqual(kb_store.active_name("kb"), old)
        # Không xoá gì: cả hai collection còn nguyên.
        self.assertEqual(self.client.get_collection(old).count(), 5)
        self.assertEqual(self.client.get_collection(new).count(), 7)

    # ---------- ENV override vs con trỏ ----------

    def test_activate_warns_when_env_would_win_at_runtime(self):
        name = self.name("moi")
        ingest_kb.build(self.client, FakeEmbedder(), _rows(3), name)
        logs = []
        with mock.patch.dict(os.environ, {"KB_COLLECTION": "medical_kb_cu"}):
            data = ingest_kb.activate("kb", name, {"rows": 3, "base": "medical_kb_v3"},
                                      log=logs.append)
            # Con trỏ đã đổi nhưng runtime vẫn đọc collection do env ép.
            self.assertEqual(data["active"], name)
            self.assertEqual(kb_store.active_name("kb"), "medical_kb_cu")
        text = "\n".join(logs)
        self.assertIn("CẢNH BÁO", text)
        self.assertIn("medical_kb_cu", text)
        self.assertNotIn("Khởi động lại server", text)

    def test_activate_says_restart_when_env_not_set(self):
        name = self.name("moi2")
        ingest_kb.build(self.client, FakeEmbedder(), _rows(3), name)
        logs = []
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("KB_COLLECTION", None)
            ingest_kb.activate("kb", name, {"rows": 3, "base": "medical_kb_v3"},
                               log=logs.append)
        self.assertIn("Khởi động lại server", "\n".join(logs))

    def test_status_distinguishes_pointer_from_runtime(self):
        name = self.name("ct")
        ingest_kb.build(self.client, FakeEmbedder(), _rows(2), name)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("KB_COLLECTION", None)
            ingest_kb.activate("kb", name, {"rows": 2, "base": "medical_kb_v3"})
        with mock.patch.dict(os.environ, {"KB_COLLECTION": "env-ep"}):
            lines = []
            ingest_kb.status(self.client, "kb", log=lines.append)
        text = "\n".join(lines)
        self.assertIn("con trỏ     : " + name, text)
        self.assertIn("runtime đọc : env-ep", text)
        self.assertIn("(nguồn: ENV)", text)
        self.assertIn("đang ghi đè con trỏ", text)

    def test_status_reports_pointer_source(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("KB_COLLECTION", None)
            name = self.name("ct2")
            ingest_kb.build(self.client, FakeEmbedder(), _rows(2), name)
            ingest_kb.activate("kb", name, {"rows": 2, "base": "medical_kb_v3"})
            lines = []
            ingest_kb.status(self.client, "kb", log=lines.append)
        self.assertIn("(nguồn: POINTER)", "\n".join(lines))

    # ---------- lỗi giữa các bước ghi metadata ----------

    def test_manifest_write_failure_leaves_no_half_state(self):
        old = self.name("old3")
        ingest_kb.build(self.client, FakeEmbedder(), _rows(4), old)
        ingest_kb.activate("kb", old, {"rows": 4, "base": "medical_kb_v3",
                                       "embed_model": kb_store.EMBED_MODEL})
        before = kb_store.read_manifest("kb")
        stamp = self.tmp / "embed_model.txt"
        stamp_before = stamp.read_text(encoding="utf-8")

        new = self.name("new3")
        ingest_kb.build(self.client, FakeEmbedder(), _rows(5), new)
        with mock.patch.object(kb_store, "write_manifest",
                               side_effect=OSError("đĩa đầy")):
            with self.assertRaises(ingest_kb.IngestError):
                ingest_kb.activate("kb", new, {"rows": 5, "base": "medical_kb_v3"})
        self.assertEqual(kb_store.read_manifest("kb"), before)
        self.assertEqual(stamp.read_text(encoding="utf-8"), stamp_before)
        self.assertEqual(ingest_kb.collection_count(self.client, old), 4)

    def test_stamp_write_failure_still_activates_because_manifest_has_model(self):
        name = self.name("stamp")
        ingest_kb.build(self.client, FakeEmbedder(), _rows(3), name)
        broken = self.tmp / "stamp-la-thu-muc"
        broken.mkdir()
        logs = []
        with mock.patch.object(kb_store, "EMBED_STAMP", broken), \
                mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("KB_COLLECTION", None)
            data = ingest_kb.activate("kb", name, {
                "rows": 3, "base": "medical_kb_v3",
                "embed_model": kb_store.EMBED_MODEL, "dimension": 8}, log=logs.append)
        # Con trỏ (nguồn quyết định) đã ghi đủ metadata model + số chiều.
        self.assertEqual(data["active"], name)
        self.assertEqual(data["embed_model"], kb_store.EMBED_MODEL)
        self.assertEqual(data["dimension"], 8)
        self.assertEqual(kb_store.active_embed_model("kb"), kb_store.EMBED_MODEL)
        self.assertIn("CẢNH BÁO", "\n".join(logs))

    def test_rollback_restores_previous_model_metadata(self):
        first = self.name("m1")
        ingest_kb.build(self.client, FakeEmbedder(), _rows(2), first)
        ingest_kb.activate("kb", first, {"rows": 2, "base": "medical_kb_v3",
                                         "embed_model": "model-cu", "dimension": 8})
        second = self.name("m2")
        ingest_kb.build(self.client, FakeEmbedder(), _rows(2), second)
        ingest_kb.activate("kb", second, {"rows": 2, "base": "medical_kb_v3",
                                          "embed_model": "model-moi", "dimension": 8})
        self.assertEqual(kb_store.active_embed_model("kb"), "model-moi")
        ingest_kb.rollback("kb", self.client)
        # Quay lại bản cũ thì metadata model cũng phải quay lại theo.
        self.assertEqual(kb_store.read_manifest("kb").get("embed_model"), "model-moi")
        self.assertEqual(kb_store.active_name("kb"), first)

    def test_rollback_without_previous_fails(self):
        ingest_kb.activate("kb", self.name("x"), {"rows": 1, "base": "kb"})
        with self.assertRaises(ingest_kb.IngestError):
            ingest_kb.rollback("kb", self.client)

    def test_rollback_refuses_missing_target(self):
        ingest_kb.activate("kb", self.name("x"), {"rows": 1, "base": "kb"})
        manifest = kb_store.read_manifest("kb")
        manifest["previous"] = "collection-da-bi-xoa"
        kb_store.write_manifest("kb", manifest)
        with self.assertRaises(ingest_kb.IngestError):
            ingest_kb.rollback("kb", self.client)

    def test_status_reports_active_and_collections(self):
        name = self.name("st")
        ingest_kb.build(self.client, FakeEmbedder(), _rows(3), name)
        ingest_kb.activate("kb", name, {"rows": 3, "base": "medical_kb_v3"})
        lines = []
        ingest_kb.status(self.client, "kb", log=lines.append)
        text = "\n".join(lines)
        self.assertIn(name, text)
        self.assertIn("đang dùng", text)
        self.assertIn("← đang dùng", text)

    def test_activate_writes_embed_stamp_only_on_success(self):
        stamp = self.tmp / "embed_model.txt"
        stamp.unlink(missing_ok=True)
        name = self.name("s")
        ingest_kb.build(self.client, FakeEmbedder(), _rows(2), name)
        self.assertFalse(stamp.exists())
        ingest_kb.activate("kb", name, {"rows": 2, "base": "kb"})
        self.assertTrue(stamp.exists())

    # ---------- chạy lại / khóa ----------

    def test_second_build_does_not_touch_first(self):
        first = self.name("a")
        ingest_kb.build(self.client, FakeEmbedder(), _rows(5), first)
        ids_first = set(self.client.get_collection(first).get(include=[])["ids"])
        second = self.name("b")
        ingest_kb.build(self.client, FakeEmbedder(), _rows(5), second)
        ids_second = set(self.client.get_collection(second).get(include=[])["ids"])
        self.assertEqual(self.client.get_collection(first).count(), 5)
        self.assertEqual(ids_first, ids_second)     # cùng id, khác collection
        self.assertEqual(len(ids_second), 5)        # không ghi trùng

    def test_lock_blocks_concurrent_ingestion(self):
        lock = self.tmp / ".ingest.lock"
        with ingest_kb.ingestion_lock(path=lock):
            with self.assertRaises(ingest_kb.IngestError) as ctx:
                with ingest_kb.ingestion_lock(path=lock):
                    pass
            self.assertIn("tiến trình nạp khác", str(ctx.exception))
        self.assertFalse(lock.exists())

    def test_stale_lock_is_taken_over(self):
        lock = self.tmp / ".ingest.lock"
        lock.write_text("999999", encoding="utf-8")     # pid gần như chắc chắn đã chết
        with ingest_kb.ingestion_lock(path=lock):
            self.assertTrue(lock.exists())
        self.assertFalse(lock.exists())

    def test_run_refuses_shrinking_kb(self):
        big = self.name("big")
        ingest_kb.build(self.client, FakeEmbedder(), _rows(20), big)
        kb_store.write_manifest("kb", {"active": big, "base": "medical_kb_v3",
                                       "rows": 20})
        small_file = self.tmp / "small.jsonl"
        small_file.write_text(
            "\n".join(json.dumps(r, ensure_ascii=False) for r in _rows(2)),
            encoding="utf-8")
        args = SimpleNamespace(
            kb=str(small_file), kind="kb", collection="medical_kb_v3",
            db=str(self.tmp), batch=8, no_smoke_test=True, no_activate=False,
            allow_shrink=False, append=False, rollback=False, status=False)
        with self.assertRaises(ingest_kb.IngestError) as ctx:
            ingest_kb.run(args, log=lambda *a, **k: None, embedder=FakeEmbedder())
        self.assertIn("nhỏ hơn", str(ctx.exception))
        self.assertEqual(kb_store.active_name("kb"), big)

    def test_run_activates_and_reports_status(self):
        args = SimpleNamespace(
            kb=str(self._write_rows(6)), kind="kb", collection="medical_kb_v3",
            db=str(self.tmp), batch=8, no_smoke_test=True, no_activate=False,
            allow_shrink=True, append=False, rollback=False, status=False)
        logs = []
        code = ingest_kb.run(args, log=logs.append, embedder=FakeEmbedder())
        self.assertEqual(code, 0)
        active = kb_store.active_name("kb")
        self.assertTrue(kb_store.is_build_name(active), active)
        self.assertEqual(self.client.get_collection(active).count(), 6)
        self.assertTrue(any("activate" in line for line in logs), logs)

    def test_run_with_no_activate_keeps_pointer(self):
        before = kb_store.read_manifest("kb")
        args = SimpleNamespace(
            kb=str(self._write_rows(3)), kind="kb", collection="medical_kb_v3",
            db=str(self.tmp), batch=8, no_smoke_test=True, no_activate=True,
            allow_shrink=False, append=False, rollback=False, status=False)
        code = ingest_kb.run(args, log=lambda *a, **k: None, embedder=FakeEmbedder())
        self.assertEqual(code, 0)
        self.assertEqual(kb_store.read_manifest("kb"), before)

    def test_run_rejects_ency_base_as_kb(self):
        args = SimpleNamespace(
            kb=str(self._write_rows(2)), kind="kb",
            collection=kb_store.active_base("ency"), db=str(self.tmp), batch=8,
            no_smoke_test=True, no_activate=False, allow_shrink=False,
            append=False, rollback=False, status=False)
        with self.assertRaises(ingest_kb.IngestError) as ctx:
            ingest_kb.run(args, log=lambda *a, **k: None, embedder=FakeEmbedder())
        self.assertIn("kho bách khoa", str(ctx.exception))

    # ---------- --append qua staging ----------

    def _append_args(self, path, **over):
        args = SimpleNamespace(
            kb=str(path), kind="kb", collection="medical_kb_v3",
            db=str(self.tmp), batch=8, no_smoke_test=True, no_activate=False,
            allow_shrink=True, append=True, rollback=False, status=False)
        for key, value in over.items():
            setattr(args, key, value)
        return args

    def test_append_builds_staging_then_activates_without_touching_live(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("KB_COLLECTION", None)
            live = self.name("live-append")
            ingest_kb.build(self.client, FakeEmbedder(), _rows(3), live)
            ingest_kb.activate("kb", live, {"rows": 3, "base": "medical_kb_v3"})
            docs_before = self.client.get_collection(live).get(include=["documents"])["documents"]

            path = self._write_rows(2)
            code = ingest_kb.run(self._append_args(path),
                                 log=lambda *a, **k: None, embedder=FakeEmbedder())
            self.assertEqual(code, 0)

            active = kb_store.active_name("kb")
            self.assertNotEqual(active, live)
            self.assertEqual(ingest_kb.collection_count(self.client, active), 5)
            # Collection cũ không bị sửa và vẫn dùng để rollback.
            self.assertEqual(ingest_kb.collection_count(self.client, live), 3)
            self.assertEqual(
                self.client.get_collection(live).get(include=["documents"])["documents"],
                docs_before)
            ingest_kb.rollback("kb", self.client)
            self.assertEqual(kb_store.active_name("kb"), live)

    def test_append_upserts_same_ids_instead_of_duplicating(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("KB_COLLECTION", None)
            live = self.name("live-upsert")
            ingest_kb.build(self.client, FakeEmbedder(), _rows(3), live)
            ingest_kb.activate("kb", live, {"rows": 3, "base": "medical_kb_v3"})
            path = self.tmp / "f-rows.jsonl"
            path.write_text("\n".join(json.dumps(r, ensure_ascii=False)
                                      for r in _rows(3)), encoding="utf-8")
            # Lần 1: 3 bản ghi cũ + 3 bản ghi mới (id f-rows-<i>).
            ingest_kb.run(self._append_args(path), log=lambda *a, **k: None,
                          embedder=FakeEmbedder())
            self.assertEqual(ingest_kb.collection_count(
                self.client, kb_store.active_name("kb")), 6)
            # Lần 2 cùng file: id "f-rows-<i>" đã có nên upsert, không nhân đôi.
            ingest_kb.run(self._append_args(path), log=lambda *a, **k: None,
                          embedder=FakeEmbedder())
            self.assertEqual(ingest_kb.collection_count(
                self.client, kb_store.active_name("kb")), 6)

    def test_append_without_existing_collection_just_builds(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("KB_COLLECTION", None)
            code = ingest_kb.run(self._append_args(self._write_rows(2)),
                                 log=lambda *a, **k: None, embedder=FakeEmbedder())
            self.assertEqual(code, 0)
            self.assertEqual(ingest_kb.collection_count(
                self.client, kb_store.active_name("kb")), 2)

    def test_append_copy_failure_does_not_activate(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("KB_COLLECTION", None)
            live = self.name("live-copyfail")
            ingest_kb.build(self.client, FakeEmbedder(), _rows(3), live)
            ingest_kb.activate("kb", live, {"rows": 3, "base": "medical_kb_v3"})
            before = kb_store.read_manifest("kb")
            with mock.patch.object(ingest_kb, "copy_collection",
                                   side_effect=ingest_kb.WriteError("đọc lỗi")):
                with self.assertRaises(ingest_kb.WriteError):
                    ingest_kb.run(self._append_args(self._write_rows(1)),
                                  log=lambda *a, **k: None, embedder=FakeEmbedder())
            self.assertEqual(kb_store.read_manifest("kb"), before)
            self.assertEqual(ingest_kb.collection_count(self.client, live), 3)

    def _write_rows(self, n):
        path = self.tmp / f"rows-{next(self._names)}.jsonl"
        path.write_text("\n".join(json.dumps(r, ensure_ascii=False)
                                  for r in _rows(n)), encoding="utf-8")
        return path


if __name__ == "__main__":
    unittest.main()

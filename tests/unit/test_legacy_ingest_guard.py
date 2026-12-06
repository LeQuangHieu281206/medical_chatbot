"""Script nạp cũ không được xoá collection đang chạy (hạng mục #16).

Hai script `ingest.py` và `ingest_kb_v2.py` xoá collection đích trước khi nhúng
lại. Test ở đây chốt ba lớp bảo vệ:

1. Không có `--force-legacy` → từ chối, không mở ChromaDB.
2. Collection đích đang là collection runtime (qua ENV hoặc con trỏ active) →
   từ chối, kể cả khi có `--force-legacy`.
3. Khi được phép chạy, chỉ xoá đúng collection cũ của nó, không chạm collection
   đang phục vụ.

Không nạp model, không mở ChromaDB thật.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services import ingest, ingest_kb_v2, kb_store  # noqa: E402


class _ExplodingClient:
    """Nếu script mở ChromaDB ở nhánh bị chặn thì test sẽ nổ ngay."""

    def __init__(self, *a, **kw):  # noqa: ARG002
        raise AssertionError("không được mở ChromaDB trước khi qua guard")


def _exploding_chromadb() -> ModuleType:
    fake = ModuleType("chromadb")
    fake.PersistentClient = _ExplodingClient
    return fake


class _FakeCollection:
    def __init__(self):
        self.added = 0
        self.queried = 0

    def add(self, ids=None, documents=None, embeddings=None, metadatas=None):  # noqa: ARG002
        self.added += len(ids)

    def count(self):
        return self.added


class _FakeModel:
    def __init__(self, *a, **kw):  # noqa: ARG002
        self.max_seq_length = 512

    def encode(self, texts, **kw):  # noqa: ARG002
        return SimpleNamespace(tolist=lambda: [[0.1] * 4 for _ in texts])


def _fake_chromadb(created: list, deleted: list) -> ModuleType:
    fake = ModuleType("chromadb")

    class Client:
        def __init__(self, *a, **kw):  # noqa: ARG002
            pass

        def delete_collection(self, name):
            deleted.append(name)

        def create_collection(self, name, metadata=None):  # noqa: ARG002
            col = _FakeCollection()
            created.append((name, col))
            return col

        def get_collection(self, name):  # noqa: ARG002
            return SimpleNamespace(count=lambda: 42)

    fake.PersistentClient = Client
    return fake


def _fake_st() -> ModuleType:
    fake = ModuleType("sentence_transformers")
    fake.SentenceTransformer = _FakeModel
    return fake


class LegacyIngestGuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="legacy-ingest-"))
        self.addCleanup(lambda: [p.unlink() for p in self.tmp.glob("*")])
        self.created: list = []
        self.deleted: list = []

    def tearDown(self):
        os.environ.pop("KB_COLLECTION", None)

    def test_ingest_refuses_without_force_flag(self):
        with mock.patch.dict(sys.modules, {"chromadb": _exploding_chromadb()}):
            code = ingest.main([])
        self.assertEqual(code, 2)
        self.assertEqual(self.deleted, [])

    def test_ingest_refuses_when_target_is_runtime_collection(self):
        # Mặc định medical_kb không phải runtime, nhưng ENV có thể trỏ tới nó.
        with mock.patch.dict(os.environ, {"KB_COLLECTION": ingest.COLLECTION}), \
                mock.patch.dict(sys.modules, {"chromadb": _exploding_chromadb()}):
            self.assertTrue(kb_store.is_active_name(ingest.COLLECTION))
            code = ingest.main(["--force-legacy"])
        self.assertEqual(code, 3)
        self.assertEqual(self.deleted, [])

    def test_ingest_refuses_when_pointer_is_target(self):
        with mock.patch.object(kb_store, "read_manifest",
                               return_value={"active": ingest.COLLECTION}), \
                mock.patch.dict(os.environ, {}, clear=False), \
                mock.patch.dict(sys.modules, {"chromadb": _exploding_chromadb()}):
            os.environ.pop("KB_COLLECTION", None)
            self.assertEqual(ingest.main(["--force-legacy"]), 3)

    def test_ingest_runs_only_for_non_runtime_collection(self):
        (self.tmp / "a.txt").write_text("Đoạn một.\n\nĐoạn hai.", encoding="utf-8")
        with mock.patch.object(ingest, "DATA_DIR", self.tmp), \
                mock.patch.object(ingest, "COLLECTION", "medical_kb_legacy"), \
                mock.patch.dict(os.environ, {}, clear=False), \
                mock.patch.dict(sys.modules, {"chromadb": _fake_chromadb(
                    self.created, self.deleted),
                    "sentence_transformers": _fake_st()}):
            os.environ.pop("KB_COLLECTION", None)
            active_before = kb_store.active_name("kb")
            code = ingest.main(["--force-legacy"])
        self.assertEqual(code, 0)
        self.assertEqual(self.deleted, ["medical_kb_legacy"])
        self.assertEqual([name for name, _ in self.created], ["medical_kb_legacy"])
        self.assertEqual(kb_store.active_name("kb"), active_before)

    def test_v2_refuses_without_force_flag(self):
        with mock.patch.dict(sys.modules, {"chromadb": _exploding_chromadb()}):
            self.assertEqual(ingest_kb_v2.main([]), 2)

    def test_v2_refuses_when_target_is_runtime_collection(self):
        with mock.patch.dict(os.environ, {"KB_COLLECTION": ingest_kb_v2.NEW_COLLECTION}), \
                mock.patch.dict(sys.modules, {"chromadb": _exploding_chromadb()}):
            self.assertEqual(ingest_kb_v2.main(["--force-legacy"]), 3)
        self.assertEqual(self.deleted, [])

    def test_v2_runs_only_for_non_runtime_collection(self):
        src = self.tmp / "chunked.jsonl"
        src.write_text(json.dumps({
            "question": "hỏi", "text": "đáp", "source": "s",
            "link": "", "section": "", "parent_id": 1,
        }, ensure_ascii=False) + "\n", encoding="utf-8")
        with mock.patch.object(ingest_kb_v2, "SRC", src), \
                mock.patch.object(ingest_kb_v2, "NEW_COLLECTION", "medical_kb_v2_x"), \
                mock.patch.dict(os.environ, {}, clear=False), \
                mock.patch.dict(sys.modules, {"chromadb": _fake_chromadb(
                    self.created, self.deleted),
                    "sentence_transformers": _fake_st(),
                    "tqdm": ModuleType("tqdm")}):
            os.environ.pop("KB_COLLECTION", None)
            import_module_sys = sys.modules["tqdm"]
            import_module_sys.tqdm = lambda it, **kw: it  # noqa: ARG005
            code = ingest_kb_v2.main(["--force-legacy"])
        self.assertEqual(code, 0)
        self.assertEqual(self.deleted, ["medical_kb_v2_x"])
        self.assertEqual([name for name, _ in self.created], ["medical_kb_v2_x"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

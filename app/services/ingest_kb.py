"""Nạp KB hỏi đáp vào ChromaDB theo quy trình Build → Validate → Activate.

Không xoá collection đang hoạt động. Mỗi lần nạp tạo collection staging
`<base>__build_YYYYmmdd_HHMMSS`, chỉ khi kiểm tra đạt mới ghi con trỏ
`app/db/active_kb.json`. Con trỏ được ghi nguyên tử (file tạm + `os.replace`) nên
không có trạng thái nửa chừng. Collection cũ không bao giờ bị xoá tự động: muốn
quay lại thì chạy `--rollback`.

Ứng dụng đọc con trỏ lúc import (`app/services/kb_store.py`), nên sau khi activate
cần khởi động lại server để dùng collection mới.

Chạy:
    .venv/bin/python app/services/ingest_kb.py                  # build + activate
    .venv/bin/python app/services/ingest_kb.py --no-activate     # chỉ build + kiểm tra
    .venv/bin/python app/services/ingest_kb.py --status
    .venv/bin/python app/services/ingest_kb.py --rollback
    .venv/bin/python app/services/ingest_kb.py --help

`--append` cũng đi qua staging: sao chép collection đang chạy sang bản mới, thêm
dữ liệu mới vào đó, kiểm tra rồi mới activate — nên vẫn rollback được và KB đang
chạy không bị sửa.
"""
import argparse
import contextlib
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.services import kb_store  # noqa: E402

DEFAULT_KB = Path("data/processed/kb.jsonl")
BATCH = 64
# Giữ nguyên danh sách câu kiểm tra nhanh của bản cũ.
PROBE_QUESTIONS = [
    "Khi nào cần đi khám khi bị cúm?",
    "Trẻ bị sốt cao co giật thì xử lý thế nào?",
    "Paracetamol tương tác với thuốc nào?",
    "Công thức nấu phở bò",
    "Giá bitcoin hôm nay bao nhiêu?",
]
# Chặn activate khi KB mới nhỏ hơn nửa KB đang chạy: dấu hiệu nạp sai file nguồn.
SHRINK_MIN_RATIO = 0.5


class IngestError(RuntimeError):
    """Lỗi chung của quá trình nạp."""


class DataError(IngestError):
    """Dữ liệu nguồn sai/hỏng (không phải lỗi model hay database)."""


class EmbedError(IngestError):
    """Nhúng vector thất bại (thiếu RAM, model lỗi...)."""


class WriteError(IngestError):
    """Ghi vào ChromaDB thất bại."""


# ============================================================
# ĐỌC DỮ LIỆU NGUỒN
# ============================================================

def load_rows(path: Path) -> tuple[list[dict], int]:
    """Đọc JSONL; bỏ qua dòng thiếu trường bắt buộc, đếm số dòng bị bỏ.

    Lỗi JSON là lỗi dữ liệu nguồn nên dừng ngay kèm số dòng, không đoán.
    """
    rows: list[dict] = []
    skipped = 0
    with Path(path).open(encoding="utf-8") as fh:
        for line_no, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise DataError(f"{path}:{line_no} JSON lỗi: {exc.msg}") from exc
            if not isinstance(row, dict):
                skipped += 1
                continue
            if not all(isinstance(row.get(k), str) and row[k].strip()
                       for k in ("question", "answer", "source")):
                skipped += 1
                continue
            rows.append(row)
    return rows, skipped


# ============================================================
# BUILD
# ============================================================

def _embed_text(row: dict) -> str:
    return f"passage: {row['question']}\n{row['answer']}"


def _document_text(row: dict) -> str:
    return f"Hỏi: {row['question']}\nĐáp: {row['answer']}"


def _metadata(row: dict) -> dict:
    return {"source": row["source"], "question": row["question"],
            "link": row.get("link", "")}


def load_embedder(model_name: str = ""):
    """Nạp model nhúng. Tách riêng để test truyền embedder giả, không cần torch."""
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(model_name or kb_store.EMBED_MODEL)
    model.max_seq_length = 512
    return model


def build(client, embedder, rows: list[dict], name: str, batch: int = BATCH,
          append: bool = False, id_prefix: str = "", id_of=None,
          embed_text=_embed_text, document=_document_text, metadata=_metadata,
          log=print) -> int:
    """Nhúng và ghi toàn bộ rows vào collection `name`; trả về số bản ghi đã ghi.

    `id_of`, `embed_text`, `document`, `metadata` cho phép kho bách khoa dùng lại
    cùng vòng lặp này mà không phải viết một pipeline nạp thứ hai.
    """
    if append:
        col = client.get_or_create_collection(
            name, metadata={"hnsw:space": "cosine",
                            "embed_model": kb_store.EMBED_MODEL})
    else:
        # create_collection (không dùng get_or_create) để không ghi đè collection
        # đã có: trùng tên là lỗi, không phải ghi đè.
        col = client.create_collection(
            name, metadata={"hnsw:space": "cosine",
                            "embed_model": kb_store.EMBED_MODEL})

    written = 0
    for start in range(0, len(rows), batch):
        chunk = rows[start:start + batch]
        last = start + len(chunk) - 1
        try:
            embeddings = embedder.encode(
                [embed_text(r) for r in chunk],
                normalize_embeddings=True, batch_size=batch).tolist()
        except Exception as exc:  # noqa: BLE001 - giữ nguyên loại lỗi gốc bên dưới
            raise EmbedError(
                f"nhúng lỗi ở batch {start // batch + 1} (dòng {start}-{last}): "
                f"{type(exc).__name__}: {exc}") from exc
        if id_of is not None:
            ids = [id_of(start + j, r) for j, r in enumerate(chunk)]
        elif append:
            ids = [f"{id_prefix}-{start + j}" for j in range(len(chunk))]
        else:
            ids = [f"kb_{start + j}" for j in range(len(chunk))]
        write = col.upsert if append else col.add
        try:
            write(
                ids=ids,
                embeddings=embeddings,
                documents=[document(r) for r in chunk],
                metadatas=[metadata(r) for r in chunk],
            )
        except Exception as exc:  # noqa: BLE001
            raise WriteError(
                f"ghi ChromaDB lỗi ở batch {start // batch + 1} (dòng {start}-{last}): "
                f"{type(exc).__name__}: {exc}") from exc
        written += len(chunk)
        log(f"  đã ghi {written}/{len(rows)}")
    return written


# ============================================================
# SAO CHÉP COLLECTION (cho --append an toàn)
# ============================================================

def copy_collection(client, source: str, dest: str, batch: int = 1000,
                    log=print) -> int:
    """Sao chép nguyên trạng id/vector/document/metadata sang collection mới.

    Dùng cho `--append`: staging có đủ dữ liệu cũ rồi mới thêm dữ liệu mới, nên
    không phải nhúng lại toàn bộ KB và collection đang chạy không bị chạm tới.
    Trả về số bản ghi đã sao chép.
    """
    try:
        src = client.get_collection(source)
    except Exception as exc:  # noqa: BLE001
        raise WriteError(
            f"không đọc được collection nguồn '{source}': "
            f"{type(exc).__name__}: {exc}") from exc
    metadata = dict(src.metadata or {})
    metadata.setdefault("hnsw:space", "cosine")
    metadata.setdefault("embed_model", kb_store.EMBED_MODEL)
    col = client.create_collection(dest, metadata=metadata)

    total = src.count()
    offset = 0
    while offset < total:
        try:
            got = src.get(limit=batch, offset=offset,
                          include=["embeddings", "documents", "metadatas"])
        except Exception as exc:  # noqa: BLE001
            raise WriteError(
                f"đọc '{source}' lỗi ở bản ghi {offset}: "
                f"{type(exc).__name__}: {exc}") from exc
        ids = got.get("ids") or []
        if not ids:
            break
        embeddings = _to_lists(got.get("embeddings"))
        try:
            col.add(ids=ids, embeddings=embeddings,
                    documents=got.get("documents"),
                    metadatas=got.get("metadatas"))
        except Exception as exc:  # noqa: BLE001
            raise WriteError(
                f"ghi '{dest}' lỗi ở bản ghi {offset}: "
                f"{type(exc).__name__}: {exc}") from exc
        offset += len(ids)
        log(f"  đã sao chép {offset}/{total}")
    return offset


def _to_lists(embeddings):
    """ChromaDB có thể trả numpy array; đổi về list để ghi lại."""
    if embeddings is None:
        return None
    if hasattr(embeddings, "tolist"):
        return embeddings.tolist()
    return [e.tolist() if hasattr(e, "tolist") else e for e in embeddings]


# ============================================================
# VALIDATE
# ============================================================

def validate(client, name: str, embedder, expected: int | None = None,
             model_name: str = "", page: int = 1000) -> list[str]:
    """Kiểm tra collection trước khi activate; trả về danh sách lỗi (rỗng = đạt).

    Không có exception không đủ để kết luận: phải kiểm cả số bản ghi, id, metadata,
    số chiều vector và một truy vấn thật.
    """
    problems: list[str] = []
    try:
        col = client.get_collection(name)
    except Exception as exc:  # noqa: BLE001
        return [f"không mở được collection '{name}': {type(exc).__name__}: {exc}"]

    count = col.count()
    if count == 0:
        problems.append("collection rỗng (0 bản ghi)")
    if expected is not None and count != expected:
        problems.append(f"số bản ghi {count} != số dòng đã nạp {expected}")

    seen: set[str] = set()
    duplicated = 0
    bad_metadata = 0
    bad_link = 0
    offset = 0
    while offset < count:
        got = col.get(limit=page, offset=offset, include=["metadatas"])
        ids = got.get("ids") or []
        if not ids:
            break
        metadatas = got.get("metadatas") or [None] * len(ids)
        for doc_id, meta in zip(ids, metadatas):
            if doc_id in seen:
                duplicated += 1
            seen.add(doc_id)
            if not isinstance(meta, dict) or not str(meta.get("source") or "").strip() \
                    or not str(meta.get("question") or "").strip():
                bad_metadata += 1
            elif not isinstance(meta.get("link", ""), str):
                bad_link += 1
        offset += len(ids)
    if duplicated:
        problems.append(f"{duplicated} id bị trùng")
    if bad_metadata:
        problems.append(f"{bad_metadata} bản ghi thiếu metadata source/question")
    if bad_link:
        problems.append(f"{bad_link} bản ghi có link không phải chuỗi")

    built_model = (col.metadata or {}).get("embed_model")
    want_model = model_name or kb_store.EMBED_MODEL
    if built_model and built_model != want_model:
        problems.append(
            f"collection nhúng bằng '{built_model}' nhưng cấu hình đang là '{want_model}'")

    # Vector phải đúng số chiều của model đang dùng, và truy vấn phải trả kết quả.
    try:
        dim = embedder.get_sentence_embedding_dimension()
    except Exception:  # noqa: BLE001 - embedder giả có thể không có hàm này
        dim = None
    try:
        probes = embedder.encode(
            [f"query: {q}" for q in PROBE_QUESTIONS[:2]],
            normalize_embeddings=True).tolist()
        res = col.query(query_embeddings=probes, n_results=1,
                        include=["embeddings", "distances", "metadatas"])
    except Exception as exc:  # noqa: BLE001
        problems.append(f"truy vấn kiểm tra lỗi: {type(exc).__name__}: {exc}")
        return problems

    vectors = (res.get("embeddings") or [])
    if not vectors or not len(vectors[0]):
        problems.append("truy vấn kiểm tra không trả về vector nào")
    elif dim is not None and len(vectors[0][0]) != dim:
        problems.append(
            f"vector {len(vectors[0][0])} chiều, model đang dùng {dim} chiều")
    if not (res.get("metadatas") or [[]])[0]:
        problems.append("truy vấn kiểm tra không trả về metadata")
    distances = (res.get("distances") or [[]])[0]
    if not distances or any(d != d for d in distances):   # NaN
        problems.append("khoảng cách truy vấn không hợp lệ")
    return problems


# ============================================================
# ACTIVATE / ROLLBACK
# ============================================================

def collection_count(client, name: str) -> int | None:
    """Số bản ghi của collection, None nếu collection không tồn tại."""
    try:
        return client.get_collection(name).count()
    except Exception:  # noqa: BLE001 - không có collection là trạng thái hợp lệ
        return None


def activate(kind: str, name: str, payload: dict, stamp: bool = True,
             log=print) -> dict:
    """Ghi con trỏ phiên bản sang collection đã kiểm tra đạt (một lần ghi nguyên tử).

    Con trỏ chứa luôn `embed_model` và `dimension` của collection được activate, nên
    không có trạng thái "collection mới nhưng metadata model vẫn là bản cũ": cả hai
    nằm trong cùng một lần ghi `os.replace()`. File `embed_model.txt` (bản cũ) chỉ
    được ghi thêm cho tương thích, không phải nguồn quyết định.
    """
    previous = kb_store.read_manifest(kind).get("active") or ""
    data = dict(payload)
    data.update({
        "active": name,
        "previous": "" if previous == name else previous,
        "base": payload.get("base") or kb_store.active_base(kind),
        "embed_model": payload.get("embed_model") or kb_store.EMBED_MODEL,
        "dimension": payload.get("dimension"),
        "activated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    })
    try:
        kb_store.write_manifest(kind, data)
    except OSError as exc:
        # Không ghi được con trỏ = chưa activate; collection cũ vẫn là bản đang dùng.
        raise IngestError(
            f"không ghi được con trỏ {kb_store.manifest_path(kind)}: {exc}") from exc
    if stamp and kind == "kb":
        try:
            kb_store.EMBED_STAMP.parent.mkdir(parents=True, exist_ok=True)
            kb_store.EMBED_STAMP.write_text(kb_store.EMBED_MODEL, encoding="utf-8")
        except OSError as exc:  # noqa: BLE001 - file dấu chỉ để tương thích
            log(f"CẢNH BÁO: không ghi được {kb_store.EMBED_STAMP} ({exc}); "
                f"con trỏ đã có embed_model nên truy xuất không bị ảnh hưởng.")
    log(f"Đã activate [{kind}] → '{name}'"
        + (f" (bản trước: '{data['previous']}')" if data["previous"] else ""))

    # Activate xong vẫn có thể KHÔNG phải collection runtime đọc, nếu env đang ép.
    source, runtime = kb_store.config(kind)
    if source == "env" and runtime != name:
        log(f"CẢNH BÁO: {kb_store.ENV_VAR[kind]}={runtime} đang được đặt, nên runtime "
            f"sẽ dùng '{runtime}' chứ KHÔNG dùng '{name}' vừa activate. "
            f"Bỏ biến môi trường này rồi khởi động lại nếu muốn dùng bản mới.")
    else:
        log("Khởi động lại server để dùng collection mới.")
    return data


def rollback(kind: str, client, log=print) -> dict:
    """Quay về collection của lần activate trước; không xoá gì."""
    manifest = kb_store.read_manifest(kind)
    previous = (manifest.get("previous") or "").strip()
    active = (manifest.get("active") or "").strip()
    if not previous:
        raise IngestError(
            f"[{kind}] không có phiên bản trước trong {kb_store.manifest_path(kind)}")
    count = collection_count(client, previous)
    if count is None:
        raise IngestError(f"[{kind}] collection trước '{previous}' không còn tồn tại")
    if count == 0:
        raise IngestError(f"[{kind}] collection trước '{previous}' rỗng, không rollback")
    data = dict(manifest)
    data.update({
        "active": previous,
        "previous": active,
        "activated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    })
    try:
        kb_store.write_manifest(kind, data)
    except OSError as exc:
        raise IngestError(
            f"không ghi được con trỏ {kb_store.manifest_path(kind)}: {exc}") from exc
    log(f"Đã rollback [{kind}] → '{previous}' ({count} bản ghi)")
    log("Khởi động lại server để dùng collection mới.")
    return data


def status(client, kind: str, log=print) -> None:
    """In con trỏ hiện tại và các collection đang có (để biết bản nào còn giữ).

    Phân biệt rõ: collection vừa được activate (con trỏ) và collection runtime thực
    sự đọc (có thể bị env ghi đè).
    """
    manifest = kb_store.read_manifest(kind)
    source, runtime = kb_store.config(kind)
    log(f"[{kind}] manifest    : {kb_store.manifest_path(kind)}")
    log(f"[{kind}] con trỏ     : {manifest.get('active') or '(chưa có)'}")
    log(f"[{kind}] runtime đọc : {runtime}  (nguồn: {source.upper()})")
    if source == "env" and manifest.get("active"):
        log(f"[{kind}] CẢNH BÁO    : {kb_store.ENV_VAR[kind]} đang ghi đè con trỏ.")
    log(f"[{kind}] base        : {kb_store.active_base(kind)}")
    if manifest:
        log(f"[{kind}] bản trước   : {manifest.get('previous') or '(không có)'}")
        log(f"[{kind}] embed_model : {manifest.get('embed_model') or '(không ghi)'}"
            f" | {manifest.get('dimension') or '?'} chiều"
            f" | {kb_store.EMBED_MODEL} đang cấu hình")
        log(f"[{kind}] nguồn       : {manifest.get('source')} | "
            f"{manifest.get('rows')} dòng | {manifest.get('activated_at')}")
    names = sorted(getattr(c, "name", c) for c in client.list_collections())
    log("Collection trong DB:")
    for name in names:
        mark = " ← đang dùng" if name == kb_store.active_name(kind) else ""
        log(f"  {name:<48} {collection_count(client, name)}{mark}")


# ============================================================
# KHÓA MỘT TIẾN TRÌNH
# ============================================================

@contextlib.contextmanager
def ingestion_lock(path: Path | None = None, log=print):
    """Chặn hai tiến trình nạp cùng lúc (cả hai đều ghi chung một con trỏ)."""
    lock = path or (kb_store.EMBED_STAMP.parent / ".ingest.lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    fd = None
    for _ in range(2):
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            pid = _read_lock_pid(lock)
            if pid and _pid_alive(pid):
                raise IngestError(
                    f"đang có tiến trình nạp khác chạy (pid {pid}); "
                    f"xóa {lock} nếu chắc chắn tiến trình đó đã chết")
            lock.unlink(missing_ok=True)     # khóa cũ do tiến trình đã chết
    else:
        raise IngestError(f"không giữ được khóa {lock}")
    try:
        os.write(fd, str(os.getpid()).encode("ascii"))
        yield
    finally:
        os.close(fd)
        lock.unlink(missing_ok=True)


def _read_lock_pid(path: Path) -> int | None:
    try:
        return int(path.read_text(encoding="utf-8").strip() or 0) or None
    except (OSError, ValueError):
        return None


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


# ============================================================
# KIỂM TRA NHANH SAU KHI ACTIVATE
# ============================================================

def smoke_test(client, name: str, embedder, log=print) -> None:
    col = client.get_collection(name)
    for question in PROBE_QUESTIONS:
        vector = embedder.encode(
            [f"query: {question}"], normalize_embeddings=True).tolist()
        res = col.query(query_embeddings=vector, n_results=3)
        log(f"\nQ: {question}")
        for distance, meta in zip(res["distances"][0], res["metadatas"][0]):
            log(f"  {distance:.3f} | {meta['source'][:18]:<18} | "
                f"{meta['question'][:70]}")


# ============================================================
# CLI
# ============================================================

def _embedding_dimension(embedder) -> int | None:
    try:
        return int(embedder.get_sentence_embedding_dimension())
    except Exception:  # noqa: BLE001 - embedder giả có thể không có hàm này
        return None


def unique_build_name(client, base: str) -> str:
    """Tên staging chưa tồn tại (hai lần nạp trong cùng một giây không đụng nhau)."""
    names = {getattr(c, "name", c) for c in client.list_collections()}
    for seconds in range(0, 5):
        name = kb_store.build_name(base)
        if name not in names:
            return name
        time.sleep(1)
    raise WriteError(f"không tạo được tên staging mới cho base '{base}'")


def run(args, log=print, embedder=None) -> int:
    import chromadb

    client = chromadb.PersistentClient(path=args.db)

    if args.status:
        status(client, args.kind, log=log)
        return 0
    if args.rollback:
        rollback(args.kind, client, log=log)
        return 0

    base = (args.collection or kb_store.active_base(args.kind)).strip()
    ency_base = kb_store.active_base("ency")
    if args.kind == "kb" and not args.append and base == ency_base:
        raise IngestError(
            f"base '{base}' là kho bách khoa; dùng --kind ency để nạp kho bách khoa")

    kb_path = Path(args.kb)
    rows, skipped = load_rows(kb_path)
    log(f"Nguồn     : {kb_path}")
    log(f"Đọc       : {len(rows)} dòng hợp lệ, bỏ qua {skipped} dòng thiếu trường")
    if not rows:
        raise DataError(f"{kb_path}: không có dòng hợp lệ nào để nạp")

    with ingestion_lock(log=log):
        embedder = embedder or load_embedder()
        previous_count = None
        if args.append:
            # Append an toàn: sao chép KB đang chạy sang staging, thêm dữ liệu mới
            # vào staging, rồi mới activate. Collection đang chạy không bị sửa.
            source = kb_store.active_name(args.kind)
            previous_count = collection_count(client, source)
            name = unique_build_name(client, base)
            log(f"Append    : sao chép '{source}' ({previous_count or 0} bản ghi) "
                f"sang staging '{name}', sau đó thêm dữ liệu mới")
            if previous_count:
                copied = copy_collection(client, source, name,
                                         batch=max(1000, args.batch), log=log)
                if copied != previous_count:
                    raise WriteError(
                        f"sao chép thiếu: '{source}' có {previous_count} bản ghi "
                        f"nhưng chỉ chép được {copied}")
        else:
            name = unique_build_name(client, base)
            log(f"Staging   : '{name}' (collection đang chạy không bị chạm tới)")

        written = build(client, embedder, rows, name, batch=args.batch,
                        append=args.append, id_prefix=kb_path.stem, log=log)
        log(f"Đã ghi    : {written} bản ghi mới vào '{name}'")

        # --append đè lên id cũ nên không biết trước tổng số bản ghi cuối cùng;
        # vẫn phải giữ được toàn bộ dữ liệu cũ (không được ít hơn trước).
        problems = validate(client, name, embedder,
                            expected=None if args.append else written)
        if args.append and previous_count is not None:
            final_count = collection_count(client, name) or 0
            if final_count < previous_count:
                problems.append(
                    f"staging có {final_count} bản ghi, ít hơn {previous_count} "
                    f"bản ghi của collection đang chạy")
        if problems:
            log(f"KIỂM TRA KHÔNG ĐẠT ({len(problems)} lỗi) — không activate:")
            for problem in problems:
                log(f"  - {problem}")
            log(f"Collection '{name}' được giữ lại để kiểm tra nguyên nhân; "
                f"KB đang chạy vẫn nguyên vẹn.")
            return 1

        if not args.no_smoke_test:
            smoke_test(client, name, embedder, log=log)

        if args.no_activate:
            log(f"Đã build và kiểm tra xong '{name}'; chưa đổi collection đang dùng.")
            return 0

        current = collection_count(client, kb_store.active_name(args.kind))
        if (current and not args.allow_shrink
                and written < current * SHRINK_MIN_RATIO):
            raise IngestError(
                f"KB mới có {written} bản ghi, nhỏ hơn {SHRINK_MIN_RATIO:.0%} của "
                f"{kb_store.active_name(args.kind)} ({current}). Có thể nạp nhầm file "
                f"nguồn; dùng --allow-shrink nếu thật sự muốn thu nhỏ KB.")

        activate(args.kind, name, {
            "base": base,
            "rows": collection_count(client, name),
            "source": str(kb_path),
            "embed_model": kb_store.EMBED_MODEL,
            "dimension": _embedding_dimension(embedder),
        }, log=log)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Nạp KB vào ChromaDB theo quy trình Build → Validate → Activate")
    parser.add_argument("--kb", default=str(DEFAULT_KB), help="file JSONL đầu vào")
    parser.add_argument("--kind", choices=kb_store.KINDS, default="kb",
                        help="kb = kho hỏi đáp, ency = kho bách khoa")
    parser.add_argument("--collection", default=None,
                        help="tên base; mặc định lấy theo cấu hình đang dùng")
    parser.add_argument("--db", default=kb_store.DB_PATH)
    parser.add_argument("--batch", type=int, default=BATCH)
    parser.add_argument("--no-smoke-test", action="store_true",
                        help="bỏ các câu kiểm tra nhanh sau khi nạp")
    parser.add_argument("--no-activate", action="store_true",
                        help="chỉ build + kiểm tra, không đổi collection đang dùng")
    parser.add_argument("--allow-shrink", action="store_true",
                        help="cho phép activate dù KB mới nhỏ hơn nhiều KB đang chạy")
    parser.add_argument("--append", action="store_true",
                        help="thêm/upsert vào collection đang có thay vì tạo bản mới")
    parser.add_argument("--rollback", action="store_true",
                        help="quay lại collection của lần activate trước")
    parser.add_argument("--status", action="store_true",
                        help="in con trỏ hiện tại và các collection đang có")
    args = parser.parse_args(argv)
    try:
        return run(args)
    except IngestError as exc:
        print(f"\nLỖI: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

"""Gộp câu hỏi trùng trong kb.jsonl / eval.jsonl, giữ bản có nguồn và đáp án dài nhất.

Mặc định chỉ in kế hoạch. Ghi thật khi có `--apply` (có backup trước khi ghi).

Hai chế độ:
  - mặc định: trùng **khít** (cùng câu sau khi chuẩn hoá NFC + chữ thường + bỏ dấu câu)
  - `--near`: thêm cả gần trùng (Jaccard >= 0.70). Cần người duyệt danh sách loại
    trước, vì câu hỏi khác nhau một chút có thể là hai ý khác nhau.

Sau khi sửa kb.jsonl phải chạy lại chunk + nạp lại ChromaDB, vì `parent_id` trong
kb_chunked.jsonl trỏ theo chỉ số dòng:

    .venv/bin/python scripts/dedupe_kb.py data/processed/kb.jsonl --apply
    .venv/bin/python scripts/rechunk_qa.py
    .venv/bin/python app/services/ingest_kb.py

Chạy:
    .venv/bin/python scripts/dedupe_kb.py data/processed/kb.jsonl            # xem kế hoạch
    .venv/bin/python scripts/dedupe_kb.py data/processed/kb.jsonl --apply    # ghi thật
"""
import argparse
import csv
import json
import shutil
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.services.data_quality import (  # noqa: E402
    JACCARD_MIN, find_duplicates, norm, pick_keeper, shingles,
)

AUDIT = ROOT / "data/audit"
BACKUP = AUDIT / "backup"
DROP_CSV = AUDIT / "dropped_duplicates.csv"
DROP_COLUMNS = ["file", "group", "keep_id", "drop_id", "link_keep", "answer_len_keep",
                "answer_len_drop", "question"]


def load(path: Path) -> list:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def near_similarity(rows: list, a: int, b: int) -> float:
    """Jaccard trên shingle của hai câu hỏi — đúng thước đo `find_duplicates` dùng.

    Jaccard **không bắc cầu**: A~B và B~C không có nghĩa A~C. Vì vậy kế hoạch gộp
    luôn so trực tiếp từng bản với bản được giữ, không dựa vào quan hệ dây chuyền.
    """
    sa = shingles(rows[a].get("question") or "")
    sb = shingles(rows[b].get("question") or "")
    denom = len(sa | sb)
    return len(sa & sb) / denom if denom else 0.0


def _merge_groups(n: int, *group_lists) -> list:
    """Gộp các nhóm chồng lấn thành thành phần liên thông (union-find).

    Mỗi chỉ số dòng chỉ thuộc đúng một thành phần, nên không thể vừa bỏ sót quan
    hệ (nếu hai nhóm có chung một id thì chúng là một nhóm) vừa không xoá trùng
    một dòng hai lần. Trả về các thành phần có từ 2 dòng, sắp theo chỉ số nhỏ nhất.
    """
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    touched = set()
    for groups in group_lists:
        for ids in groups:
            if not ids:
                continue
            touched.update(ids)
            for i in ids[1:]:
                union(ids[0], i)

    comps = defaultdict(list)
    for i in sorted(touched):
        comps[find(i)].append(i)
    return sorted((ids for ids in comps.values() if len(ids) > 1),
                  key=lambda ids: ids[0])


def plan(rows: list, near: bool) -> list:
    """Trả về [(keep_id, [drop_id, ...], lý do)] cho từng nhóm trùng."""
    groups = defaultdict(list)
    for i, r in enumerate(rows):
        groups[norm(r.get("question") or "")].append(i)
    exact = [ids for key, ids in groups.items() if key and len(ids) > 1]

    if near:
        # `find_duplicates` đã trả về thành phần liên thông của quan hệ Jaccard,
        # nên các nhóm gần trùng rời nhau; chỗ chồng lấn duy nhất là với nhóm
        # trùng khít. Gộp lại theo thành phần liên thông để một dòng nằm giữa hai
        # nhóm vẫn được xử lý một lần, và phần còn lại của nhóm không bị bỏ sót.
        near_groups, _ = find_duplicates(rows)
        comps = _merge_groups(len(rows), exact, list(near_groups.values()))
    else:
        comps = _merge_groups(len(rows), exact)

    out = []
    for ids in comps:
        # Bản giữ vẫn do pick_keeper() quyết định trên cả nhóm ứng viên.
        keep = pick_keeper(rows, ids)
        keep_key = norm(rows[keep].get("question") or "")
        # Trùng khít: cùng câu sau chuẩn hoá. Luôn gộp, vì đây là bản sao thật.
        subgroups: dict[str, list[int]] = {}
        for i in ids:
            subgroups.setdefault(norm(rows[i].get("question") or ""), []).append(i)

        drops, hold = [], []
        for key, group_ids in sorted(subgroups.items()):
            if key == keep_key:
                drops.extend(i for i in group_ids if i != keep)
                continue
            rep = pick_keeper(rows, group_ids)          # đại diện của nhóm trùng khít
            drops.extend(i for i in group_ids if i != rep)
            # Gần trùng chỉ bị xoá khi BẢN THÂN nó đủ giống bản giữ. Không dựa vào
            # bắc cầu của thành phần liên thông, nên không mất dòng khác biệt.
            if near_similarity(rows, rep, keep) >= JACCARD_MIN:
                drops.append(rep)
            else:
                hold.append(rep)

        if len(subgroups) == 1:
            why = "trùng khít"
        elif hold:
            why = f"gần trùng (giữ {len(hold)} bản cần xem lại)"
        else:
            why = "gần trùng"
        out.append((keep, sorted(drops), why, sorted(hold)))
    return out


def show(rows, drops, path: Path):
    print(f"\n== {path.relative_to(ROOT)} ({len(rows)} dòng) ==")
    if not drops:
        print("  không có câu trùng — không cần sửa")
        return
    for gid, (keep, drop_ids, why, hold) in enumerate(drops, 1):
        k = rows[keep]
        print(f"\n  [{gid}] {why}: giữ dòng {keep} "
              f"({len(k['answer'])} ký tự, {'có' if k['link'] else 'KHÔNG'} nguồn)")
        print(f"      {k['question'][:100]}")
        for i in drop_ids:
            d = rows[i]
            print(f"      - xoá dòng {i} ({len(d['answer'])} ký tự, "
                  f"{'có' if d['link'] else 'KHÔNG'} nguồn): {d['question'][:80]}")
            if d["answer"].strip() != k["answer"].strip():
                print(f"        đáp án khác 60 ký tự đầu: {d['answer'][:60]!r}")
        for i in hold:
            d = rows[i]
            print(f"      ? GIỮ LẠI dòng {i} (giống bản giữ "
                  f"{near_similarity(rows, i, keep):.2f} < {JACCARD_MIN:.2f}): "
                  f"{d['question'][:80]}")


def write_drops(path: Path, drops, rows):
    AUDIT.mkdir(parents=True, exist_ok=True)
    new = not DROP_CSV.exists()
    with DROP_CSV.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(DROP_COLUMNS)
        for gid, (keep, drop_ids, _why, _hold) in enumerate(drops, 1):
            for i in drop_ids:
                w.writerow([path.name, gid, keep, i, int(bool(rows[keep]["link"])),
                            len(rows[keep]["answer"]), len(rows[i]["answer"]),
                            rows[i]["question"][:200]])


def apply(path: Path, rows, drops) -> int:
    drop_ids = {i for _keep, ids, _why, _hold in drops for i in ids}
    keep_rows = [r for i, r in enumerate(rows) if i not in drop_ids]

    BACKUP.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = BACKUP / f"{path.name}.{stamp}.bak"
    shutil.copy2(path, backup)

    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in keep_rows),
                    encoding="utf-8")
    print(f"\n  ghi {path.relative_to(ROOT)}: {len(rows)} -> {len(keep_rows)} dòng "
          f"(xoá {len(drop_ids)})")
    print(f"  backup: {backup.relative_to(ROOT)}")
    return len(keep_rows)


def main():
    ap = argparse.ArgumentParser(description="Gộp câu hỏi trùng trong KB")
    ap.add_argument("files", nargs="+", help="file .jsonl cần gộp trùng")
    ap.add_argument("--near", action="store_true", help="gộp cả câu gần trùng (Jaccard >= 0.70)")
    ap.add_argument("--apply", action="store_true", help="ghi thật (mặc định chỉ xem kế hoạch)")
    args = ap.parse_args()

    for name in args.files:
        path = (ROOT / name) if not Path(name).is_absolute() else Path(name)
        rows = load(path)
        drops = plan(rows, args.near)
        show(rows, drops, path)
        if not drops:
            continue
        if args.apply:
            write_drops(path, drops, rows)
            apply(path, rows, drops)

    held = [(keep, i) for keep, _ids, _why, hold in drops for i in hold]
    if held:
        print(f"\n{len(held)} dòng gần trùng nhưng KHÔNG đủ giống bản giữ "
              f"(Jaccard < {JACCARD_MIN:.2f}) → giữ lại, cần người xem:")
        for keep, i in held[:20]:
            print(f"  dòng {i} ~ dòng {keep} = {near_similarity(rows, i, keep):.2f}")
        if len(held) > 20:
            print(f"  ... và {len(held) - 20} dòng nữa")

    print("\nBảng dòng đã xoá (để truy vết): data/audit/dropped_duplicates.csv")
    if not args.apply:
        print("Chưa ghi gì — thêm --apply để sửa thật.")
        return 0
    print("Nếu vừa sửa kb.jsonl: chạy lại `scripts/rechunk_qa.py` rồi "
          "`app/services/ingest_kb.py` để ChromaDB khớp dữ liệu.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

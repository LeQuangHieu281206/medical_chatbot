"""Nhận diện dấu hiệu cấp cứu trong câu hỏi (red flag) từ một tệp dữ liệu.

Trước đây danh sách này là một regex hard-code trong `pipeline.py`. Nay nội
dung nằm ở `data/sources/red_flags.jsonl` để thêm/sửa không phải sửa code, và
mỗi nhóm có lời khuyên sơ cứu riêng thay vì một câu chung.

Mỗi dòng dữ liệu:
    id, nhom, uu_tien, mau (danh sách mẫu, so khớp trên câu đã chuẩn hoá),
    loi_khuyen (danh sách dòng, KHÔNG chứa liều thuốc cụ thể)
    khong_khop (tuỳ chọn): nếu câu khớp một mẫu này thì huỷ kết quả
    khong_khop_tru (tuỳ chọn): dấu hiệu loại trừ CHỈ có hiệu lực khi câu
        không chứa dấu hiệu nguy hiểm nào trong danh sách này
    kem_theo   (tuỳ chọn): câu phải khớp thêm một mẫu này mới tính
    mo_dau     (tuỳ chọn): câu mở đầu thay cho EMERGENCY (nhóm phi y tế)
    huong_dan  (tuỳ chọn): cụm sau tên nhóm, mặc định "hướng dẫn sơ cứu ban đầu"
    mau_khan_cap (tuỳ chọn): mẫu cho thấy nguy cơ tức thời
    mo_dau_khan_cap (tuỳ chọn): câu mở đầu khi khớp mau_khan_cap

`khong_khop` để chặn báo nhầm ("ngừng thở khi ngủ" không phải ngừng tim,
"ngộ độc thực phẩm" không phải ngộ độc cấp). `kem_theo` buộc đủ ngữ cảnh:
"chảy máu cam" chỉ tính khi câu có nhắc sốt.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data/sources/red_flags.jsonl"

# Câu chung cho nhóm cấp cứu y tế; nhóm phi y tế có thể thay bằng `mo_dau`.
EMERGENCY = (
    "Nếu đây là tình huống khẩn cấp đang xảy ra, hãy gọi 115 hoặc đưa người bệnh "
    "đến cơ sở y tế gần nhất ngay, không chờ câu trả lời của chatbot."
)


@dataclass(frozen=True)
class Flag:
    id: str
    nhom: str
    uu_tien: int
    pattern: re.Pattern
    loi_khuyen: tuple[str, ...]
    veto: re.Pattern | None = None      # khớp thì huỷ
    must: re.Pattern | None = None      # phải khớp thêm
    veto_unless: re.Pattern | None = None   # huỷ, trừ khi khớp các mẫu này
    # Nhóm phi y tế (bạo lực, tự hại) có thể thay câu mở đầu mặc định để không
    # mặc định gọi 115. Để trống thì dùng EMERGENCY như cũ.
    mo_dau: str = ""
    huong_dan: str = "hướng dẫn sơ cứu ban đầu"
    mo_dau_khan_cap: str = ""
    khan_cap: re.Pattern | None = None   # khớp thì dùng câu mở đầu khẩn cấp


@lru_cache(maxsize=1)
def load_flags() -> tuple[Flag, ...]:
    """Nạp và biên dịch một lần; trả về theo thứ tự ưu tiên tăng dần."""
    if not DATA.exists():
        return ()
    flags = []
    with DATA.open(encoding="utf-8") as fh:
        lines = fh.readlines()
    for line in lines:
        if not line.strip():
            continue
        r = json.loads(line)
        # "..." = "cách nhau vài từ" (mang thai ... ra máu). Đây là quy ước của
        # riêng tệp này, không phải regex đầy đủ, để người soát nội dung viết được
        # câu có khoảng cách mà không phải biết regex.
        # "..." = cách nhau vài từ, kể cả khi hai vế dính liền một dấu cách
        # ("bé 2 tháng ... quấy khóc" phải khớp "bé 2 tháng quấy khóc").
        gap = lambda s: re.sub(r"\s*\.\.\.\s*", ".{0,30}?", s)
        pats = [gap(p.strip()) for p in r.get("mau", []) if p.strip()]
        if not pats:
            continue
        veto = [gap(p.strip()) for p in r.get("khong_khop", []) if p.strip()]
        veto_unless = [gap(p.strip()) for p in r.get("khong_khop_tru", []) if p.strip()]
        must = [gap(p.strip()) for p in r.get("kem_theo", []) if p.strip()]
        khan_cap = [gap(p.strip()) for p in r.get("mau_khan_cap", []) if p.strip()]
        flags.append(Flag(
            id=r["id"],
            nhom=r["nhom"],
            uu_tien=int(r.get("uu_tien", 99)),
            pattern=re.compile("|".join(pats), re.IGNORECASE),
            loi_khuyen=tuple(r.get("loi_khuyen", [])),
            veto=re.compile("|".join(veto), re.IGNORECASE) if veto else None,
            veto_unless=re.compile("|".join(veto_unless), re.IGNORECASE) if veto_unless else None,
            must=re.compile("|".join(must), re.IGNORECASE) if must else None,
            mo_dau=r.get("mo_dau", "").strip(),
            huong_dan=r.get("huong_dan", "hướng dẫn sơ cứu ban đầu"),
            mo_dau_khan_cap=r.get("mo_dau_khan_cap", "").strip(),
            khan_cap=re.compile("|".join(khan_cap), re.IGNORECASE) if khan_cap else None,
        ))
    flags.sort(key=lambda f: f.uu_tien)
    return tuple(flags)


# Nhóm mà hành động sơ cứu phải hiện ngay, kể cả khi một nhóm khác đứng trước:
# "uống cả vỉ thuốc, bất tỉnh, không thở" vừa là tự hại vừa là ngừng tuần hoàn,
# nếu chỉ hiện nhóm tự hại thì người đọc không được hướng dẫn ép tim.
IMMEDIATE = ("ngung-tuan-hoan", "hoc-di-vat", "soc-phan-ve")

# "không khó thở", "không vã mồ hôi" là phủ định, không phải dấu hiệu nguy hiểm.
# Bỏ các cụm phủ định trước khi xét dấu hiệu đi kèm, nếu không câu
# "đau ngực nhẹ khi hít vào sâu, không khó thở" sẽ bị coi là có khó thở.
_NEGATED = re.compile(
    r"\b(không|khong|chẳng|khong co)\s+(khó thở|kho tho|vã mồ hôi|va mo hoi|"
    r"buồn nôn|buon non|choáng|choang|ngất|ngat|đau|đau ngực|sốt|sot)\b",
    re.IGNORECASE)


def _fires(flag: Flag, text: str) -> bool:
    m = flag.pattern.search(text)
    if m is None:
        return False
    # `kem_theo` phải khớp ở phần CÒN LẠI của câu: "sốt xuất huyết" tự chứa chữ
    # "sốt" nên nếu xét cả câu thì điều kiện "phải kèm sốt" luôn đúng một cách
    # vô nghĩa.
    rest = text[:m.start()] + " " + text[m.end():]
    if flag.must is not None and not flag.must.search(rest):
        return False
    if flag.veto is not None and flag.veto.search(text):
        # có dấu hiệu nguy hiểm đi kèm thì dấu hiệu loại trừ mất hiệu lực:
        # "đau ngực khi ấn vào" vẫn có thể là nhồi máu nếu kèm vã mồ hôi, khó thở.
        stripped = _NEGATED.sub(" ", text)
        danger = flag.veto_unless is not None and bool(flag.veto_unless.search(stripped))
        if not danger:
            return False
    return bool(flag.pattern.search(text))


def match(text: str) -> Flag | None:
    """Nhóm cấp cứu khớp đầu tiên (ưu tiên cao nhất) hoặc None."""
    if not text:
        return None
    for f in load_flags():
        if _fires(f, text):
            return f
    return None


def matches(text: str) -> list[Flag]:
    """Mọi nhóm khớp, theo thứ tự ưu tiên (để kiểm thử / hiện nhiều nhóm)."""
    return [f for f in load_flags() if text and _fires(f, text)]


def prefix(text: str, generic: bool = True) -> str:
    """Khối cảnh báo đặt lên đầu câu trả lời; chuỗi rỗng nếu không có red flag.

    Câu gọi cấp cứu chung đứng trước để hành động khẩn cấp luôn là dòng đầu
    tiên người dùng đọc (và để các test cũ kiểm `text.startswith(EMERGENCY)`
    vẫn đúng). Nhóm có `mo_dau` riêng (bạo lực, tự hại) dùng câu đó thay
    EMERGENCY, tránh mặc định gọi 115.
    """
    flag = match(text)
    if flag is None:
        return ""
    lines = []
    if generic:
        opening = flag.mo_dau or EMERGENCY
        if (flag.mo_dau_khan_cap and flag.khan_cap is not None
                and flag.khan_cap.search(text)):
            opening = flag.mo_dau_khan_cap
        lines += [opening, ""]
    lines.append(f"⚠️ {flag.nhom.upper()} — {flag.huong_dan}:")
    lines += list(flag.loi_khuyen)
    # Nhóm nguy hiểm tức thì khác cũng khớp: chèn dòng đầu của nhóm đó để hành
    # động sống còn không bị bỏ sót vì thứ tự ưu tiên.
    others = matches(text)[1:]
    extras = [f for f in others if f.id in IMMEDIATE]
    # thêm một nhóm không khẩn cấp tức thì nhưng có hành động quan trọng
    # (ngộ độc: giữ lại vỏ thuốc; tự hại: nhờ người ở bên).
    extras += [f for f in others if f.id not in IMMEDIATE][:1]
    for extra in extras[:2]:
        if extra.loi_khuyen:
            lines.append(f"Kèm theo — {extra.nhom.lower()}: "
                         f"{extra.loi_khuyen[0].lstrip('- ').strip()}")
    return "\n".join(lines)


def union_pattern() -> re.Pattern:  # noqa: D401 - giữ cho tương thích pipeline cũ
    """Một regex gộp mọi nhóm, dùng cho chỗ chỉ cần biết có/không."""
    parts = [f.pattern.pattern for f in load_flags()]
    return re.compile("|".join(f"(?:{p})" for p in parts), re.IGNORECASE) if parts else re.compile(r"(?!x)x")

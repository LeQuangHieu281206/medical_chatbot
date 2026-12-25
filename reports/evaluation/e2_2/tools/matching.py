"""Khớp tiêu chí chủ đề/disease cho công cụ ĐÁNH GIÁ (offline).

Chỉ dùng trong `reports/`, không import từ `app/`, không ảnh hưởng pipeline,
topic filter hay retrieval production.

Vì sao có module này: bản E2/E2.1 dùng `re.search(pattern, title)` nên khớp cả
chuỗi con. Ví dụ pattern `cảm|cúm|viêm hô hấp` khớp "em **cảm** thấy chán ghét
bản thân" → q43 có 415 link vàng (các câu khác chỉ vài link) và tạo dương tính
giả. Ở đây:

1. So khớp theo **cụm từ** (dãy token liên tiếp), không phải chuỗi con.
2. So khớp **không phân biệt dấu** để bắt biến thể "cam cum"/"cảm cúm".
3. Từ đa nghĩa ("cảm") chỉ khớp khi đi kèm ngữ cảnh bệnh ("cảm cúm", "cảm lạnh").
4. Có bảng biến thể (`VARIANTS`) cho cụm có từ đệm: "viêm hô hấp" ≈
   "viêm đường hô hấp".
5. Khớp `expected_topic` theo **token** (không phải `w in text`), nên "tim"
   không còn khớp "timi".

Không có ngưỡng xác suất, không dùng LLM: mọi quyết định đều tất định và kiểm
chứng được bằng test (`tests/unit/test_eval_matching.py`).
"""
from __future__ import annotations

import re
import unicodedata

WORD = re.compile(r"[0-9a-zA-ZÀ-ỹ]+", re.UNICODE)

# Từ đa nghĩa: KHÔNG được khớp một mình, chỉ khớp qua cụm ngữ cảnh bệnh.
AMBIGUOUS_BARE = {"cảm", "sốt", "máu", "tim", "thận", "gan", "da", "mắt"}

# Cụm ngữ cảnh cho từ đa nghĩa (đã chuẩn hoá không dấu khi so sánh).
CONTEXT_VARIANTS = {
    "cảm": ["cảm cúm", "cảm lạnh", "cảm sốt", "cảm mùa", "bị cảm", "mắc cảm cúm"],
    "sốt": ["sốt xuất huyết", "sốt rét", "sốt dengue", "sốt phát ban"],
}

# Biến thể có từ đệm của cùng một cụm bệnh.
VARIANTS = {
    "viêm hô hấp": ["viêm hô hấp", "viêm đường hô hấp", "nhiễm trùng hô hấp",
                    "nhiễm khuẩn hô hấp"],
    "viêm họng": ["viêm họng", "viêm họng hạt", "viêm amidan"],
    "viêm xoang": ["viêm xoang", "viêm mũi xoang", "viêm xoang mạn"],
    "viêm gan": ["viêm gan", "viêm gan b", "viêm gan c", "viêm gan virus"],
    "tiêu chảy": ["tiêu chảy", "ỉa chảy", "tiêu chảy cấp"],
    "loãng xương": ["loãng xương", "xẹp đốt sống", "gãy xương do loãng xương"],
    "thiếu máu": ["thiếu máu", "thiếu máu thiếu sắt", "huyết sắc tố thấp"],
    "huyết sắc tố": ["huyết sắc tố", "hemoglobin", "hb thấp"],
    "trào ngược": ["trào ngược", "trào ngược dạ dày", "trào ngược thực quản",
                   "trào ngược dạ dày thực quản"],
}

STOP = {
    "và", "của", "các", "khi", "do", "bị", "nên", "cơn", "bệnh", "trong", "một",
    "thì", "cho", "với", "từ", "là", "có", "không", "như", "hay", "hoặc", "vào",
    "ra", "đến", "cũng", "những", "được", "bằng", "ở", "tại", "cấp", "nghi",
}


def _fold(text: str) -> str:
    """Bỏ dấu tiếng Việt để so sánh biến thể có dấu/không dấu."""
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return text.replace("đ", "d").replace("Đ", "D").lower()


def tokens(text: str) -> list[str]:
    """Token đã chuẩn hoá không dấu, giữ thứ tự."""
    return [_fold(t) for t in WORD.findall(unicodedata.normalize("NFC", text or ""))]


def phrase_in(text: str, phrase: str) -> bool:
    """Cụm từ có xuất hiện như một dãy token liên tiếp trong text không."""
    hay, needle = tokens(text), tokens(phrase)
    if not needle:
        return False
    n = len(needle)
    return any(hay[i:i + n] == needle for i in range(len(hay) - n + 1))


# Bảng tra đã chuẩn hoá không dấu (khoá của các dict phía trên có dấu).
_AMBIG_FOLD = {_fold(k) for k in AMBIGUOUS_BARE}
_CTX_FOLD = {_fold(k): v for k, v in CONTEXT_VARIANTS.items()}
_VAR_FOLD = {_fold(k): v for k, v in VARIANTS.items()}


def _variants(alt: str) -> list[str]:
    key = _fold(alt) if len(tokens(alt)) == 1 else " ".join(tokens(alt))
    if key in _CTX_FOLD:
        return _CTX_FOLD[key]
    if key in _VAR_FOLD:
        return _VAR_FOLD[key]
    return [alt]


def matches_pattern(text: str, pattern: str) -> bool:
    """Khớp một pattern kiểu `a|b|c` theo cụm từ, có xử lý từ đa nghĩa."""
    if not pattern or not text:
        return False
    for alt in (a.strip() for a in pattern.split("|")):
        if not alt:
            continue
        key = " ".join(tokens(alt))
        if key in _AMBIG_FOLD:
            # Chỉ khớp qua cụm ngữ cảnh bệnh, không khớp từ trần.
            if any(phrase_in(text, v) for v in _CTX_FOLD.get(key, [])):
                return True
            continue
        if any(phrase_in(text, v) for v in _variants(alt)):
            return True
    return False


def content_tokens(topic: str) -> list[str]:
    """Từ khoá nội dung của một chủ đề (bỏ hư từ, từ ngắn)."""
    return [t for t in tokens(topic) if len(t) >= 3 and t not in STOP]


def matches_topic(text: str, topic: str, threshold: float = 0.8) -> bool:
    """Khớp `expected_topic` theo token (không phải khớp chuỗi con)."""
    need = content_tokens(topic)
    if not need:
        return False
    hay = set(tokens(text))
    hit = sum(1 for w in need if w in hay)
    return hit / len(need) >= threshold


def explain(text: str, pattern: str) -> dict:
    """Vì sao khớp/không khớp — dùng cho audit, không dùng để tính metric."""
    alts = [a.strip() for a in (pattern or "").split("|") if a.strip()]
    detail = []
    for alt in alts:
        key = " ".join(tokens(alt))
        if key in _AMBIG_FOLD:
            ok = any(phrase_in(text, v) for v in _CTX_FOLD.get(key, []))
            detail.append({"alt": alt, "kind": "ambiguous_bare", "matched": ok})
        else:
            vs = _variants(alt)
            detail.append({"alt": alt, "kind": "phrase",
                           "matched": any(phrase_in(text, v) for v in vs),
                           "variants": vs})
    return {"pattern": pattern, "matched": any(d["matched"] for d in detail), "detail": detail}

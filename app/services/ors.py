"""Nhận diện và trả lời an toàn cho câu hỏi Oresol/ORS.

Kho tri thức hiện có chỉ nhắc Oresol rải rác, không có hướng dẫn pha của từng
sản phẩm. Vì vậy nhánh này **không gọi LLM và không lấy số từ tài liệu truy
xuất**: mọi câu trả lời là văn bản cố định, không nêu tỷ lệ pha hay lượng uống
theo cân nặng. Người dùng được hướng dẫn đọc đúng bao bì hoặc hỏi nhân viên y tế.

Chỉ dùng regex và chuỗi thuần; không import model, DB hay mạng.
"""
from __future__ import annotations

import re
from enum import Enum


class OrsIntent(str, Enum):
    MIXING = "mixing"          # cách pha, lượng nước pha
    AMOUNT = "amount"          # lượng dung dịch cần uống
    STORAGE = "storage"        # bảo quản / dùng sau khi pha
    SUBSTITUTE = "substitute"  # có thể thay bằng dung dịch khác
    DOUBLE = "double"          # pha hai gói / pha đặc
    WARNING = "warning"        # dấu hiệu nặng, khi nào đi khám
    DIARRHEA = "diarrhea"      # xử trí tiêu chảy nói chung
    GENERAL = "general"


_ORS_TERM_RE = re.compile(
    r"\bo\s*res\s*ol\b|\boresol\b|\bors\b|"
    r"dung dịch bù nước|dung dịch điện giải|bù nước điện giải",
    re.IGNORECASE,
)
_REHYDRATION_RE = re.compile(
    r"bù nước|bù điện giải|dung dịch điện giải|nước muối sinh lý|nước muối",
    re.IGNORECASE,
)
_GI_CONTEXT_RE = re.compile(
    r"tiêu chảy|tiêu lỏng|đi ngoài|nôn|kiết|mất nước|sốt", re.IGNORECASE)
# "ORS" có thể là tên công ty/mã chứng khoán; chỉ chặn khi không có ngữ cảnh y tế.
_NON_MEDICAL_RE = re.compile(
    r"công ty|cổ phiếu|chứng khoán|tuyển dụng|lập trình|phần mềm|"
    r"game|bóng đá|nhân sự|mã chứng khoán",
    re.IGNORECASE,
)
_MEDICAL_CONTEXT_RE = re.compile(
    r"uống|trẻ|bé|tiêu chảy|bệnh|thuốc|bù nước|điện giải|pha|sức khoẻ|sức khỏe|"
    r"bác sĩ|dược sĩ|bệnh viện",
    re.IGNORECASE,
)

_DOUBLE_RE = re.compile(
    r"hai gói|2 gói|nhiều gói|gấp đôi|gấp hai|pha đặc|đặc hơn", re.IGNORECASE)
_SUBSTITUTE_RE = re.compile(
    r"thay thế|thay được|nước muối sinh lý|nước đường|nước trái cây|"
    r"nước dừa|nước gạo|chanh muối",
    re.IGNORECASE,
)
_STORAGE_RE = re.compile(
    r"bảo quản|để được|để bao lâu|sau khi pha|dùng trong|hết hạn|tủ lạnh|đậy kín",
    re.IGNORECASE,
)
_MIXING_RE = re.compile(
    r"\bpha\b|hoà|hòa|dung nước|bao nhiêu nước|nước pha|một gói|"
    r"gói\s+.{0,30}\s+nước",
    re.IGNORECASE,
)
_AMOUNT_RE = re.compile(
    r"uống|liều|lượng|bao nhiêu ml|bao nhiêu lít|mỗi lần|theo cân nặng",
    re.IGNORECASE,
)
_WARNING_RE = re.compile(
    r"khi nào|dấu hiệu|mất nước|đi khám|cấp cứu|nguy hiểm|nhập viện|truyền dịch",
    re.IGNORECASE,
)
_DIARRHEA_RE = re.compile(
    r"tiêu chảy|tiêu lỏng|đi ngoài|nôn|kiết|sốt", re.IGNORECASE)


def is_ors_question(question: str) -> bool:
    """True chỉ khi câu thật sự nói về Oresol/ORS hoặc bù nước trong tiêu chảy."""
    if not question:
        return False
    has_ors = bool(_ORS_TERM_RE.search(question))
    if has_ors:
        if _NON_MEDICAL_RE.search(question) and not _MEDICAL_CONTEXT_RE.search(question):
            return False
        return True
    return bool(_REHYDRATION_RE.search(question) and _GI_CONTEXT_RE.search(question))


def classify(question: str) -> OrsIntent | None:
    """Trả về ý định ORS, hoặc None nếu câu không thuộc nhánh này."""
    if not is_ors_question(question):
        return None
    if _DOUBLE_RE.search(question):
        return OrsIntent.DOUBLE
    if _SUBSTITUTE_RE.search(question):
        return OrsIntent.SUBSTITUTE
    if _STORAGE_RE.search(question):
        return OrsIntent.STORAGE
    if _MIXING_RE.search(question):
        return OrsIntent.MIXING
    if _AMOUNT_RE.search(question):
        return OrsIntent.AMOUNT
    if _WARNING_RE.search(question):
        return OrsIntent.WARNING
    if _DIARRHEA_RE.search(question):
        return OrsIntent.DIARRHEA
    return OrsIntent.GENERAL


REPLIES = {
    OrsIntent.MIXING: (
        "Tôi không đưa tỷ lệ pha hoặc lượng nước cụ thể vì mỗi loại Oresol/ORS có "
        "hàm lượng khác nhau. Hãy đọc kỹ hướng dẫn trên bao bì đúng sản phẩm đang "
        "dùng hoặc hỏi dược sĩ. Không tự pha theo tỷ lệ ước lượng, không thêm đường, "
        "muối hay nước trái cây; chỉ dùng nước sạch theo hướng dẫn của gói đó."
    ),
    OrsIntent.AMOUNT: (
        "Tôi không đưa lượng Oresol/ORS cần uống theo ml hay theo cân nặng vì còn "
        "phụ thuộc tuổi, mức mất nước và loại sản phẩm. Hãy hỏi bác sĩ, dược sĩ hoặc "
        "làm theo hướng dẫn trên bao bì. Nếu người bệnh lừ đừ, không uống được, nôn "
        "liên tục, tiểu rất ít, mắt trũng hoặc khô miệng nhiều, cần được khám ngay."
    ),
    OrsIntent.STORAGE: (
        "Tôi không đưa một mốc thời gian cố định vì mỗi loại Oresol/ORS có hướng dẫn "
        "bảo quản khác nhau. Hãy dùng dung dịch đã pha trong thời gian ghi trên bao "
        "bì; nếu bao bì không ghi, hỏi dược sĩ. Không dùng dung dịch đã pha quá lâu, "
        "bị vẩn đục, đổi màu hoặc có mùi lạ, và không thêm nước hay nguyên liệu khác "
        "vào dung dịch đã pha."
    ),
    OrsIntent.SUBSTITUTE: (
        "Không tự pha nước muối/đường hoặc dùng nước trái cây, nước dừa làm công "
        "thức thay thế Oresol/ORS trừ khi nhân viên y tế hướng dẫn. Công thức tự pha "
        "có thể sai nồng độ và không thay thế được dung dịch bù nước đúng chuẩn. "
        "Nếu không có Oresol/ORS, hãy hỏi dược sĩ hoặc đưa người bệnh đi khám khi "
        "có dấu hiệu mất nước."
    ),
    OrsIntent.DOUBLE: (
        "Không pha hai gói hoặc nhiều gói Oresol/ORS cùng lúc, và không pha đặc hơn "
        "hướng dẫn trên bao bì. Pha sai nồng độ có thể làm nặng thêm mất nước và rối "
        "loạn điện giải. Hãy dùng đúng số gói với đúng lượng nước ghi trên bao bì sản "
        "phẩm, hoặc hỏi dược sĩ."
    ),
    OrsIntent.WARNING: (
        "Oresol/ORS chỉ là dung dịch bù nước và điện giải, không thay thế khám bệnh. "
        "Cần đi khám ngay nếu người bệnh lừ đừ hoặc khó đánh thức, không uống được, "
        "nôn liên tục, tiểu rất ít hoặc không tiểu, mắt trũng, khô miệng nhiều, thở "
        "nhanh, sốt cao, phân có máu hoặc đau bụng dữ dội. Nếu có co giật, bất tỉnh "
        "hoặc khó thở, gọi 115. Trẻ nhỏ, trẻ sơ sinh và người già cần được khám sớm."
    ),
    OrsIntent.DIARRHEA: (
        "Khi tiêu chảy, Oresol/ORS giúp bù nước và điện giải nhưng phải pha đúng "
        "theo hướng dẫn trên bao bì đúng sản phẩm. Cho uống từng ngụm nhỏ, thường "
        "xuyên; tiếp tục bú mẹ nếu là trẻ nhỏ. Không tự thêm đường, muối hoặc pha "
        "đặc hơn hướng dẫn. Cần đi khám ngay nếu trẻ lừ đừ, không uống được, nôn "
        "liên tục, tiểu rất ít, mắt trũng, sốt cao hoặc phân có máu."
    ),
    OrsIntent.GENERAL: (
        "Oresol/ORS là dung dịch bù nước và điện giải, thường dùng khi tiêu chảy hoặc "
        "mất nước. Tôi không đưa tỷ lệ pha hay lượng uống cụ thể vì phụ thuộc loại "
        "gói và tình trạng người bệnh. Hãy đọc hướng dẫn trên bao bì đúng sản phẩm "
        "hoặc hỏi bác sĩ, dược sĩ; không tự pha thêm đường, muối và không dùng công "
        "thức truyền miệng."
    ),
}


def reply(intent: OrsIntent) -> str:
    return REPLIES[intent]

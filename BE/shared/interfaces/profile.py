"""Chuẩn hoá trường hồ sơ công khai cho người dùng (`users.avatar_url`)."""

from __future__ import annotations

import re
from typing import Any, Optional

#: URL ảnh đại diện chấp nhận được: **https tuyệt đối**, không khoảng trắng, không
#: ký tự bọc thẻ. Đây là giá trị được ghi vào `users.avatar_url`, nên phải qua đúng
#: một cửa để chặn `http:`, `data:`, `javascript:`, và đường dẫn tương đối.
_AVATAR_HTTPS = re.compile(r"^https://[^\s\"'<>]+$", re.IGNORECASE)

#: Trần độ dài, khớp `users.avatar_url VARCHAR(500)`. Dài hơn ⇒ từ chối ở Python thay
#: vì để `DataError` nổ giữa một transaction.
AVATAR_URL_MAX = 500


def avatar_hop_le(url: Any) -> Optional[str]:
    """URL ảnh đại diện đã được duyệt, hoặc `None`.

    `None` cho MỌI lý do — vắng, sai giao thức, quá dài. Người gọi không cần phân biệt:
    phản ứng luôn giống nhau, hiện chữ cái thay ảnh.
    """
    if not isinstance(url, str):
        return None
    s = url.strip()
    if not s or len(s) > AVATAR_URL_MAX:
        return None
    return s if _AVATAR_HTTPS.match(s) else None

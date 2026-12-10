"""Use case đăng nhập StudyMap — chỉ dùng tài khoản nội bộ (`local`).

Tất cả tài khoản trong bảng `users` (kể cả các tài khoản cũ từng liên kết
provider ngoài trước khi gỡ NKS) đều được xử lý thống nhất qua đường `local`.
Phát hành token vẫn là `domains.auth.tokens.make_token`; middleware không đổi.
"""

from __future__ import annotations

from typing import Any, Mapping, Optional

from shared.interfaces.auth import InternalIdentity

LOCAL = "local"
KNOWN_PROVIDERS = (LOCAL,)


class AuthError(Exception):
    """Gốc — mỗi lớp con ứng với một mã HTTP ở route."""


class InvalidCredentials(AuthError):
    """Sai thông tin đăng nhập."""


class InvalidProvider(AuthError):
    """Tên provider không được hỗ trợ."""


def _local_provider(deps: Optional[Mapping[str, Any]] = None):
    if deps and deps.get("local_provider") is not None:
        return deps["local_provider"]
    from app.clients.auth_local import LocalAuthProvider

    return LocalAuthProvider()


def xac_thuc(
    identifier: str,
    password: str,
    provider: str = LOCAL,
    *,
    deps: Optional[Mapping[str, Any]] = None,
) -> InternalIdentity:
    """Xác thực với provider `local`. Mọi provider khác bị từ chối với `InvalidProvider`."""
    ten = (provider or LOCAL).strip().lower() or LOCAL
    if ten not in KNOWN_PROVIDERS:
        raise InvalidProvider(ten)

    from app.clients.auth_local import InvalidCredentials as LocalInvalid

    try:
        return _local_provider(deps).authenticate({"identifier": identifier, "password": password})
    except LocalInvalid as exc:
        raise InvalidCredentials(str(exc)) from None


def giai_quyet_user(identity: InternalIdentity, *, deps: Optional[Mapping[str, Any]] = None) -> dict:
    """`InternalIdentity` → hàng `users` để phát token."""
    if identity.provider != LOCAL:
        raise InvalidProvider(identity.provider)

    users_store = (deps or {}).get("users_store")
    if users_store is None:
        from app.domains.auth import users_store  # type: ignore[no-redef]

    user = users_store.get_by_id(identity.provider_user_id)
    if user is None:
        # Hàng biến mất giữa lúc kiểm mật khẩu và lúc tra lại.
        raise InvalidCredentials("user không còn tồn tại")
    return user


def dang_nhap(
    identifier: str,
    password: str,
    provider: str = LOCAL,
    *,
    deps: Optional[Mapping[str, Any]] = None,
) -> dict:
    """Đăng nhập đầu-cuối → hàng `users`. Route lấy hàng này đi phát token."""
    identity = xac_thuc(identifier, password, provider, deps=deps)
    return giai_quyet_user(identity, deps=deps)

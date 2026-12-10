## NKS external login and NKS profile/password endpoints removed (2026-12-10)

NKS external login (`BE/app/clients/auth_nks/`), short-lived write grants (`BE/app/domains/auth/grants.py`), NKS profile/avatar proxy (`BE/app/application/profile.py`, `BE/app/domains/media/anh_dai_dien.py`), in-app NKS password change (`BE/app/application/mat_khau.py`), and the corresponding BE routes (`/auth/nks/grant`, `/me/nks/profile`, `/me/nks/avatar`, `/me/nks/password`) and FE controls (`NksVerifyDialog`, `ProfileEditForm`, `AvatarPicker`, `ChangePasswordDialog`, `grantNks`, login StudyMap/NKS radiogroup) have been removed.

**Database rows kept intentionally (no migration):**
- Table `identities` (`BE/app/db/models.py::Identity`) and column `users.avatar_url` remain untouched so no database migration is needed and no existing user records are lost.
- Existing accounts whose `identities` row still has `provider == "nks"` originally received a random 64-byte unusable `password_hash` when provisioned. They can no longer authenticate against NKS.

**How legacy NKS-only users regain access:**
- `/auth/me` and `/auth/refresh` do not query `identities` for `"nks"` and always return `"provider": "local"`.
- `BE/app/application/dat_lai_mat_khau.py` and `BE/scripts/tao_link_dat_lai_mat_khau.py` no longer block accounts with `identities.provider == "nks"`, so operators can issue a one-time `/reset-password` link after requester verification and the user can set a StudyMap password.
- Any `POST /auth/login` specifying `"provider": "nks"` or another unknown provider now returns `400 {"error": "invalid_provider"}`.

**Regression tests:**
- `BE/tests/test_auth_me_provider.py::test_auth_me_va_refresh_tra_local_cho_tai_khoan_co_identity_nks_cu`
- `BE/tests/test_dat_lai_mat_khau.py::test_legacy_nks_account_is_treated_as_local_and_can_reset_password`
- `BE/tests/test_auth_provider_routing.py::test_provider_ngoai_va_provider_la_bi_400_invalid_provider`
- `FE/src/pages/ProfilePage.auth.test.jsx` verifies legacy `provider: "nks"` objects show no NKS badges or edit actions.

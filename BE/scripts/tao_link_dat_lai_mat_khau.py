"""Make a one-time password-reset link for ONE local account (V9.5 Phase I).

    python -m scripts.tao_link_dat_lai_mat_khau --user-id <uuid> --base-url https://<app host>

Run only after verifying the requester (docs/release/v9.3/PRIVACY_REQUEST_PROCEDURE.md §2).
Send the printed link to the account's registered address and nowhere else. It works once and
expires after 30 minutes. The token is in the URL fragment (#...), so it is not sent to any
server in a request line or Referer. Prints nothing else: no email, no hash.
"""
from __future__ import annotations

import argparse
import sys


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--user-id", required=True)
    p.add_argument("--base-url", required=True, help="the app's public https origin")
    a = p.parse_args(argv)
    from urllib.parse import urlsplit
    u = urlsplit(a.base_url.rstrip("/"))
    # A bare origin only: userinfo ("https://app@evil.example"), path, query or fragment could
    # hand the bearer token to another site (Codex #259 P3).
    local = u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1")
    if (not (u.scheme == "https" or local) or not u.hostname or "@" in u.netloc
            or u.path or u.query or u.fragment):
        p.error("--base-url must be a bare https origin such as https://app.example "
                "(http://localhost only for a test)")
    base = f"{u.scheme}://{u.netloc}"
    from shared.env_loader import load_project_env
    load_project_env()
    # Only the app's own frontend may receive the token (Codex #259 round 4 P3): the origin must
    # be one the backend already trusts in CORS_ORIGINS. "*" or unset trusts no origin here.
    import os
    trusted = {o.strip().rstrip("/") for o in (os.getenv("CORS_ORIGINS") or "").split(",")} - {"", "*"}
    if not local and base not in trusted:
        p.error("--base-url is not one of the frontend origins in CORS_ORIGINS")
    from app.application import dat_lai_mat_khau as dl
    try:
        token = dl.tao_token(a.user_id)
    except dl.TaiKhoanNgoai:
        print("REFUSED: this is an NKS account; its password is reset by the NKS administrator.")
        return 1
    except dl.LinkKhongDung:
        print("REFUSED: no such user id.")
        return 1
    print(f"{base}/reset-password#{token}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

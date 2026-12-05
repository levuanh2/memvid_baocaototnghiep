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
    base = a.base_url.rstrip("/")
    if not (base.startswith("https://") or base.startswith("http://localhost")):
        p.error("--base-url must be https (or http://localhost for a test)")
    from shared.env_loader import load_project_env
    load_project_env()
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

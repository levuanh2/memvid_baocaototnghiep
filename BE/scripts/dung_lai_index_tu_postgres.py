"""Dựng lại index truy hồi từ PostgreSQL. CHẠY TAY, không có gì tự gọi file này.

    python -m scripts.dung_lai_index_tu_postgres --dry-run

`--dry-run` (mặc định) đọc chunk, ÁP ALLOWLIST, đếm, in danh tính embedding đang
cấu hình rồi DỪNG. Con số in ra là con số SẼ được embed, không phải con số đọc từ DB.
Không gọi embedding, không ghi file, không ghi DB — dùng để xem trước quy mô và giá
trước khi tiêu tiền gọi API.

M1: `--thuc-hien` và `--persist` tạm BLOCKED. Chưa có maintenance
controller được duyệt để khóa mọi reader/writer, giữ bản cũ, đối soát đầy đủ
DB/index và chứng minh an toàn trước khi mở ingress. Xem trước vẫn chỉ đọc.
"""

from __future__ import annotations

import argparse
import sys
import time


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dry-run", action="store_true", help="xem trước (mặc định)")
    p.add_argument("--thuc-hien", action="store_true",
                   help="BLOCKED: dựng thật chưa được phép")
    p.add_argument("--confirm-quiesced", action="store_true",
                   help="xác nhận đã dừng mọi reader/writer/worker và giữ ingress đóng "
                        "đến khi đối soát DB/index xong; không tự xác minh được")
    p.add_argument("--persist", action="store_true",
                   help="BLOCKED: chưa cho phép xuất bản index lên kho object")
    p.add_argument("--batch-size", type=int, default=64)
    p.add_argument("--keep-backup", type=int, default=3)
    args = p.parse_args()
    if args.thuc_hien or args.persist:
        print("BLOCKED: real rebuild requires reviewed maintenance/reconciliation controller.", file=sys.stderr)
        return 2

    from app.clients.llm_factory import embedding_identity, fpt_embedding_enabled
    from app.domains.vectorstore import rebuild as rb
    from app.domains.vectorstore import store as _store

    dt = embedding_identity()
    print(f"INDEX_DIR         : {_store.INDEX_DIR}")
    print(f"Danh tính embedding: {dt}")
    if dt.get("embedding_provider") == "fake":
        print("\nDỪNG: đang dùng FakeEmbeddings (SKIP_MODEL_LOAD=1 và chưa bật FPT "
              "embedding). Index dựng ra sẽ vô nghĩa.", file=sys.stderr)
        return 2
    if not fpt_embedding_enabled():
        print("Lưu ý: FPT embedding CHƯA bật — index sẽ mang danh tính model cục bộ.")

    t0 = time.perf_counter()
    ban_ghi = rb.doc_chunks_tu_db()
    print(f"Chunk đọc từ Postgres: {len(ban_ghi)} ({time.perf_counter() - t0:.1f}s)")
    if not ban_ghi:
        print("Không có chunk nào — không đụng vào index hiện có.")
        return 0

    theo_doc: dict[str, int] = {}
    for b in ban_ghi:
        theo_doc[b["document_id"]] = theo_doc.get(b["document_id"], 0) + 1
    print(f"Tài liệu: {len(theo_doc)}")

    # Xem trước PHẢI nói con số sẽ thực sự được embed, không phải con số đọc được.
    # Bản cũ in tổng số chunk trong DB, mà hàng rào allowlist nằm bên trong
    # `rebuild_index_tu_postgres` — nên xem trước báo 192 trong khi việc thật chỉ embed
    # 3. Sai theo hướng nguy hiểm nhất: người đọc tưởng sắp trả tiền cho 192 lượt gọi,
    # hoặc tệ hơn, tưởng 189 chunk cũ sắp vào index.
    from app.domains.vectorstore import allowlist as _al

    try:
        danh_sach = _al.tai()
    except _al.AllowlistError as exc:
        print(f"DỪNG: allowlist hỏng — {exc}", file=sys.stderr)
        return 2
    duoc_phep = _al.loc_ban_ghi(ban_ghi, danh_sach)
    doc_duoc_phep = sorted({b["document_id"] for b in duoc_phep})
    print(f"Qua allowlist : {len(doc_duoc_phep)} tài liệu / {len(duoc_phep)} chunk SẼ được embed")
    print(f"Bị chặn       : {len(theo_doc) - len(doc_duoc_phep)} tài liệu / "
          f"{len(ban_ghi) - len(duoc_phep)} chunk")
    for did in doc_duoc_phep:
        print(f"  + {did}  {sum(1 for b in duoc_phep if b['document_id'] == did)} chunk")

    print("\n(xem trước) Dựng thật đang BLOCKED; không thay đổi DB/index.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

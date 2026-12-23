"""Dựng lại index truy hồi TỪ PostgreSQL — vòng đời an toàn, KHÔNG tự chạy.

Vì sao module này tồn tại: `document_chunks.text` trong Postgres là bản duy nhất của
ngữ liệu còn sống qua một lần restart. `INDEX_DIR` trên Render free nằm trên đĩa phù
du — index biến mất mỗi lần instance khởi động lại. Nên "dựng lại index" không phải
một thao tác cứu hộ hiếm gặp, nó là điều kiện để truy hồi tồn tại ở đó.

Bốn giai đoạn TÁCH BẠCH, đúng như tên gọi, vì trộn chúng lại là cách làm hỏng dữ liệu:

  A. SINH      — đọc chunk, gọi embedding, dựng vector
  B. GHI TẠM   — ghi vào thư mục staging, KHÔNG chạm index đang phục vụ
  C. THẨM ĐỊNH — đọc lại staging, so số chiều, số vector, danh tính
  D. THĂNG CẤP — chỉ khi (C) sạch: chuyển staging thành active, giữ bản cũ làm backup

Không bao giờ: xoá index hiện tại trước khi dựng xong; ghi đè một phần; trộn hai không
gian vector; tự chạy chỉ vì FPT embedding đã được cấu hình.

M1: dựng thật và PostgreSQL writeback BLOCKED. CLI chỉ xem trước.
Fixture cô lập dùng ngữ liệu, embedding, danh tính, floor và callback được
tiêm; không cho phép đổi configured active index. Pending marker chỉ giữ
bằng chứng interruption của fixture, không phải maintenance lock hoặc bằng
chứng atomicity. Cần controller được review giữ ingress đóng, khóa tất cả
reader/writer, ràng buộc staging ↔ DB, giữ bản cũ, đối soát tất cả ID và
chứng minh recovery/reopen an toàn trước khi cho phép dựng thật.
"""

from __future__ import annotations

import json
import os
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple


class RebuildError(RuntimeError):
    """Dựng lại thất bại. Index đang phục vụ KHÔNG bị đụng tới."""


class RebuildValidationError(RebuildError):
    """Staging dựng xong nhưng không qua thẩm định — không thăng cấp."""


# ── A. Đọc ngữ liệu ────────────────────────────────────────────────────────
def doc_chunks_tu_db(
    *,
    liet_ke_tai_lieu: Optional[Callable[[], Dict[str, Dict[str, Any]]]] = None,
    liet_ke_chunk: Optional[Callable[..., List[Dict[str, Any]]]] = None,
    trang: int = 500,
) -> List[Dict[str, Any]]:
    """Trả về [{chunk_id, document_id, source_stem, text, ingest_origin}] theo thứ tự tất định.

    Thứ tự phải tất định vì id nghiệp vụ được gán theo thứ tự trong danh sách này từ một mốc cấp phát mới.
    Vị trí FAISS không phải là id nghiệp vụ.

    Hai callable được tiêm để test không cần Postgres — và cũng để module này không
    phụ thuộc cứng vào tầng repository.
    """
    if liet_ke_tai_lieu is None or liet_ke_chunk is None:
        from app.domains.documents import repository as _docs

        liet_ke_tai_lieu = liet_ke_tai_lieu or (lambda: _docs.all_rows(use_cache=False))
        liet_ke_chunk = liet_ke_chunk or _docs.list_chunks

    ra: List[Dict[str, Any]] = []
    rows = liet_ke_tai_lieu() or {}
    for did in sorted(rows):
        row = rows[did] or {}
        if str(row.get("status") or "").lower() == "deleted":
            continue
        stem = row.get("source_stem") or ""
        # Nguồn gốc đi CÙNG chunk xuống tận hàng rào allowlist. Để nó ở đây, cạnh
        # `source_stem`, chứ không tra lại DB ở tầng lọc: tra hai lần là hai lần có
        # thể lệch nhau, và lệch về phía nào cũng là một tài liệu vào nhầm index.
        nguon = row.get("ingest_origin")
        offset = 0
        while True:
            lo = liet_ke_chunk(did, limit=trang, offset=offset) or []
            for c in lo:
                text = (c.get("text") or "").strip()
                if not text:
                    # CHECK của Postgres đã cấm text rỗng; tới đây mà rỗng nghĩa là
                    # dữ liệu đã hỏng ở tầng dưới. Bỏ qua thì index thiếu chunk mà
                    # không ai biết.
                    raise RebuildError(
                        f"chunk {c.get('chunk_id')} của tài liệu {did} có text rỗng")
                ra.append({"chunk_id": str(c.get("chunk_id")), "document_id": str(did),
                           "source_stem": str(stem), "text": text,
                           "ingest_origin": nguon})
            if len(lo) < trang:
                break
            offset += trang
    return ra


# ── A. Sinh vector ─────────────────────────────────────────────────────────
def sinh_vector(
    texts: Sequence[str],
    *,
    embed: Optional[Callable[[List[str]], List[List[float]]]] = None,
    batch_size: int = 64,
    tien_do: Optional[Callable[[int, int], None]] = None,
) -> List[List[float]]:
    """Embed theo lô. Ném nếu số vector trả về không khớp số văn bản gửi đi.

    Kiểm số lượng ở TỪNG LÔ chứ không chỉ ở cuối: lô thứ ba trả thiếu một vector mà
    lô sau trả thừa một thì tổng vẫn khớp, còn ánh xạ chunk↔vector thì lệch hẳn.
    """
    if embed is None:
        from app.clients.llm_factory import get_embeddings

        embed = get_embeddings().embed_documents

    ra: List[List[float]] = []
    tong = len(texts)
    for i in range(0, tong, max(1, batch_size)):
        lo = list(texts[i:i + max(1, batch_size)])
        vecs = embed(lo)
        if not isinstance(vecs, list) or len(vecs) != len(lo):
            raise RebuildError(
                f"lô tại {i}: gửi {len(lo)} văn bản, nhận "
                f"{len(vecs) if isinstance(vecs, list) else type(vecs).__name__} vector")
        ra.extend(vecs)
        if tien_do:
            tien_do(min(i + len(lo), tong), tong)
    return ra


def da_chuan_hoa(vecs: Sequence[Sequence[float]], *, sai_so: float = 1e-3) -> bool:
    """Vector có phải đơn vị (|v| = 1) không.

    Quan trọng vì index dùng `IndexFlatL2`: với vector đơn vị thì
    `|a-b|² = 2 - 2·cos(a,b)`, nên xếp hạng theo L2 TRÙNG xếp hạng theo cosine —
    đúng thứ phần còn lại của hệ thống giả định. Vector chưa chuẩn hoá vẫn dựng
    được index, chỉ là thứ tự trả về mang nghĩa khác, và khác một cách im lặng.

    Đo thật 2026-09-04: `Vietnamese_Embedding` của FPT trả |v| = 1.0 chính xác,
    khớp với đường cục bộ (`normalize_embeddings=True` / mean-pool có chuẩn hoá).
    Ghi kết quả vào metadata để lần sau provider đổi hành vi thì nhìn ra được.
    """
    import math

    for v in vecs:
        if abs(math.sqrt(sum(float(x) * float(x) for x in v)) - 1.0) > sai_so:
            return False
    return True


def kiem_vector(vecs: Sequence[Sequence[float]]) -> int:
    """Trả số chiều. Ném nếu rỗng, lệch chiều, hoặc chiều bằng 0."""
    if not vecs:
        raise RebuildError("không có vector nào để dựng index")
    dims = {len(v) for v in vecs}
    if len(dims) != 1:
        raise RebuildError(f"vector lệch số chiều: {sorted(dims)[:5]}")
    dim = dims.pop()
    if dim <= 0:
        raise RebuildError("vector 0 chiều")
    return dim


# ── B. Ghi staging ─────────────────────────────────────────────────────────
# Bộ artifact CANONICAL. Đây là thứ `append_chunks_to_lc_index` (đường ingest thật
# của ứng dụng) vẫn sinh ra, và là thứ `FAISS.load_local` đọc được.
FILE_CANONICAL = ("index.faiss", "index.pkl", "index.json")


def _ghi_staging(thu_muc: Path, ban_ghi: List[Dict[str, Any]],
                 vecs: Sequence[Sequence[float]], dim: int,
                 danh_tinh: Dict[str, Any], *, emb_obj: Any = None,
                 first_id: int = 0) -> None:
    """Ghi index ở ĐÚNG định dạng mà ứng dụng đọc — LangChain FAISS.

    Bản đầu của hàm này ghi `faiss.IndexIDMap` trần: đúng cho đường legacy, nhưng
    ứng dụng chạy `USE_LC_VECTOR_STORE=1` nên `load_vectorstore()` gọi
    `FAISS.load_local`, cần thêm `index.pkl`. Thiếu file ấy thì `load_vectorstore()`
    trả None và truy hồi rơi xuống nhánh legacy — chạy được, nên trông như ổn.

    Nó KHÔNG ổn, vì hai lý do:

    1. `FAISS.load_local` ghi `IndexFlatL2`, và `idx.search` trả về VỊ TRÍ trong
       index, không phải `chunk_id`. Nhánh legacy lại dùng số trả về ấy làm
       `chunk_id` để tra `_by_id`. Hai định dạng dùng CHUNG một tên file
       `index.faiss` mà nghĩa của số bên trong thì khác nhau — không được suy id nghiệp vụ từ vị trí FAISS.
    2. Nguy hiểm hơn: lần ingest KẾ TIẾP gọi `append_chunks_to_lc_index`, hàm này
       gọi `load_vectorstore()`, nhận None (vì thiếu `index.pkl`), rồi dựng một
       vectorstore MỚI chỉ từ các chunk mới và `save_local` đè lên `index.faiss`.
       Toàn bộ vector vừa dựng lại biến mất, còn `index.json` vẫn liệt kê chúng.

    Nên rebuild sinh ĐÚNG định dạng canonical, không dựa vào nhánh dự phòng.
    `metadata` mang `chunk_id` = first_id + vị trí, khớp khoá `index.json` và khớp
    `document_chunks.embedding_id` sẽ ghi xuống Postgres.
    """
    from langchain_community.vectorstores import FAISS

    if thu_muc.exists():
        shutil.rmtree(thu_muc)
    thu_muc.mkdir(parents=True, exist_ok=True)

    if emb_obj is None:
        from app.clients.llm_factory import get_embeddings

        # Chỉ dùng để embed CÂU TRUY VẤN lúc đọc lại; `save_local` không ghi nó vào
        # pickle, nên đối tượng nào cũng được miễn khớp không gian vector khi truy vấn.
        emb_obj = get_embeddings()

    cap = [(b["text"], [float(x) for x in v]) for b, v in zip(ban_ghi, vecs)]
    metadatas = [{"chunk_id": first_id + i, "source_stem": b["source_stem"]}
                 for i, b in enumerate(ban_ghi)]
    vs = FAISS.from_embeddings(cap, emb_obj, metadatas=metadatas)
    vs.save_local(str(thu_muc))

    meta: Dict[str, Any] = {}
    for i, b in enumerate(ban_ghi):
        meta[str(first_id + i)] = {"source_stem": b["source_stem"], "text": b["text"],
                        "timestamp": datetime.now().isoformat()}
    meta["__meta__"] = {
        "version": "1.2",
        "created_at": datetime.now().isoformat(),
        "num_chunks": len(ban_ghi),
        "embedding_dim": dim,
        "vector_backend": "langchain_faiss",
        "rebuilt_from": "postgres.document_chunks",
        "vectors_normalized": da_chuan_hoa(vecs),
        **danh_tinh,
    }
    (thu_muc / "index.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


# ── C. Thẩm định ───────────────────────────────────────────────────────────
def tham_dinh_staging(thu_muc: Path, *, so_chunk: int, dim: int,
                      danh_tinh: Dict[str, Any]) -> None:
    """Đọc LẠI thứ vừa ghi. Tin vào biến trong bộ nhớ thì không phát hiện được một
    lần ghi hỏng nửa chừng."""
    import faiss

    thieu = [t for t in FILE_CANONICAL if not (thu_muc / t).exists()]
    if thieu:
        raise RebuildValidationError(f"staging thiếu file: {thieu} trong {thu_muc}")
    f = thu_muc / "index.faiss"
    m = thu_muc / "index.json"

    idx = faiss.read_index(str(f))
    if idx.d != dim:
        raise RebuildValidationError(f"staging có {idx.d} chiều, cần {dim}")
    if idx.ntotal != so_chunk:
        raise RebuildValidationError(
            f"staging có {idx.ntotal} vector, cần {so_chunk}")

    meta = json.loads(m.read_text(encoding="utf-8"))
    mm = meta.get("__meta__") or {}
    if int(mm.get("num_chunks") or -1) != so_chunk:
        raise RebuildValidationError(
            f"meta ghi num_chunks={mm.get('num_chunks')}, cần {so_chunk}")
    lech = [k for k, v in danh_tinh.items() if mm.get(k) != v]
    if lech:
        raise RebuildValidationError(f"meta lệch danh tính ở {lech}")


# ── D. Thăng cấp ───────────────────────────────────────────────────────────
def thang_cap(staging: Path, active: Path, *, keep: int = 3) -> Optional[Path]:
    """Đưa NỘI DUNG staging vào active. Trả về đường dẫn backup của bản cũ (None nếu chưa có).

    KHÔNG BAO GIỜ đổi tên hay xoá `active` — trên Docker, `/app/index` (hay bất kỳ
    thư mục nào bị bind-mount) là một MOUNT POINT, và Linux từ chối rename/unlink một
    mount point (`OSError errno 16, Device or resource busy`), kể cả khi nó rỗng. Bản
    cũ dùng `active.rename(backup)` rồi crash đúng chỗ này trên production
    (`/opt/memvid/data/index` bind-mount vào `/app/index`), và vì đó không phải lỗi
    được bọc, index cục bộ đứng lại nửa chừng — rỗng, không `index.json` — nên request
    kế tiếp chết với `FileNotFoundError`. `active` giờ được giữ NGUYÊN VẸN; chỉ nội
    dung bên trong nó đổi.

    `active` cũng thường khác filesystem với `staging`/backup (bind-mount host khác
    hẳn layer của container) — `shutil.move()` tự copy-rồi-xoá khi không rename được
    giữa hai thiết bị; `Path.rename`/`os.rename` thì ném `OSError` (`EXDEV`) thẳng.
    Nên MỌI lượt chuyển file ở đây dùng `shutil.move`, không dùng rename trực tiếp.

    Đổi lại mất tính nguyên-tử-một-lệnh của rename thư mục cũ (giờ là nhiều lượt
    chuyển file). Đây là cách DUY NHẤT chạy được trên một thư mục bị mount; bù bằng
    rollback tường minh ở CẢ HAI giai đoạn nếu hỏng giữa chừng — xem hai nhánh
    `except` bên dưới. Rollback của rollback (đưa file trong `backup` về lại `active`
    khi bước thăng cấp hỏng) CỐ GẮNG HẾT SỨC theo từng file: một file không đưa lại
    được chỉ bị LOG, không bao giờ thay thế exception GỐC đang được xử lý — người gọi
    luôn thấy đúng lỗi đã kích hoạt rollback, không phải lỗi phụ xảy ra trong lúc dọn.
    """
    from app.domains.vectorstore import store as _ro_store
    _ro_store.refuse_writes("thang_cap")
    active = Path(active)
    staging = Path(staging)
    if not staging.exists():
        raise RebuildError(f"không có staging để thăng cấp: {staging}")

    # Mount point phải LUÔN tồn tại — không tạo mới bằng cách đổi tên, chỉ mkdir nếu
    # thiếu (trường hợp chưa từng có index nào, không phải trường hợp bind-mount).
    active.mkdir(parents=True, exist_ok=True)

    backup: Optional[Path] = None
    old_entries = sorted(active.iterdir())
    if old_entries:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup = active.parent / f"{active.name}_backup_{ts}"
        backup.mkdir(parents=True, exist_ok=True)
        backed_up: List[Path] = []
        try:
            for p in old_entries:
                dich = backup / p.name
                shutil.move(str(p), str(dich))
                backed_up.append(dich)
        except Exception:
            # Giai đoạn sao lưu hỏng giữa chừng: active có thể đã bị rút ruột một
            # phần (vài file cũ đã sang backup, số còn lại vẫn ở active). Đưa lại
            # NHỮNG GÌ đã kịp chuyển — không mất file nào, rồi ném lại lỗi gốc.
            for p in backed_up:
                try:
                    shutil.move(str(p), str(active / p.name))
                except Exception as exc:
                    print(f"[thang_cap] rollback (giai đoạn sao lưu) không đưa lại "
                          f"được {p}: {type(exc).__name__}: {exc}", flush=True)
            raise

    moved: List[Path] = []
    try:
        for p in sorted(staging.iterdir()):
            dich = active / p.name
            shutil.move(str(p), str(dich))
            moved.append(dich)
    except Exception:
        # Trả lại nguyên trạng: gỡ những gì vừa chuyển sang active, đưa backup về lại.
        # Thà không có index mới còn hơn để active ở trạng thái trộn lẫn hoặc mất index cũ.
        for p in moved:
            try:
                if p.is_dir():
                    shutil.rmtree(p, ignore_errors=True)
                else:
                    p.unlink(missing_ok=True)
            except Exception:
                pass
        if backup is not None:
            # CỐ GẮNG HẾT SỨC, từng file riêng: một file không đưa lại được chỉ LOG,
            # không được ném — ném ở đây sẽ thay thế exception GỐC đang xử lý (biến
            # `except Exception:` ngoài cùng ném nhầm lỗi rollback thay vì lỗi thật
            # đã kích hoạt toàn bộ khối này).
            for p in sorted(backup.iterdir()):
                try:
                    shutil.move(str(p), str(active / p.name))
                except Exception as exc:
                    print(f"[thang_cap] rollback (giai đoạn thăng cấp) không đưa lại "
                          f"được {p}: {type(exc).__name__}: {exc}", flush=True)
        raise

    shutil.rmtree(staging, ignore_errors=True)

    if backup is not None and keep >= 0:
        try:
            from app.domains.vectorstore.store import cleanup_old_backups

            cleanup_old_backups(active, max_keep=keep)
        except Exception:
            pass
    return backup


# ── Ghi embedding_id ngược về Postgres ─────────────────────────────────────
def ghi_embedding_id(ban_ghi: List[Dict[str, Any]],
                     *, cap_nhat: Optional[Callable[[str, str], None]] = None,
                     first_id: int = 0) -> int:
    """Gán id nghiệp vụ (first_id + vị trí trong `ban_ghi`) vào `document_chunks.embedding_id`.

    Chỉ callback giả trong fixture cô lập; không ghi PostgreSQL thật.
    Mốc cấp phát phải đúng với staging. Không chứng minh atomicity DB/index.
    """
    if cap_nhat is None:
        raise RebuildError("real PostgreSQL writeback BLOCKED pending maintenance controller review")
    n = 0
    for i, b in enumerate(ban_ghi):
        if cap_nhat(b["chunk_id"], str(first_id + i)) is False:
            raise RebuildError("fixture writeback reported failure")
        n += 1
    return n


def _read_active_manifest(active: Path) -> Dict[str, Any]:
    """Only a missing/empty directory is a new index; reject incomplete artifacts."""
    if not active.exists():
        return {}
    if not active.is_dir():
        raise RebuildError("active index path is not a directory")
    if not any(active.iterdir()):
        return {}
    if any(not (active / f).is_file() or (active / f).is_symlink() for f in FILE_CANONICAL):
        raise RebuildError("incomplete existing index: canonical files/manifest required")

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise RebuildError("duplicate active manifest key")
            result[key] = value
        return result

    meta = json.loads((active / "index.json").read_text(encoding="utf-8"), object_pairs_hook=unique)
    if not isinstance(meta, dict) or not isinstance(meta.get("__meta__"), dict):
        raise RebuildError("active index metadata malformed")
    ids = [k for k in meta if k != "__meta__"]
    if (any(not k.isascii() or not k.isdigit() or str(int(k)) != k
            or int(k) > 2**63 - 1 or not isinstance(meta[k], dict) for k in ids)
            or meta["__meta__"].get("vector_backend") != "langchain_faiss"
            or type(meta["__meta__"].get("num_chunks")) is not int
            or meta["__meta__"]["num_chunks"] != len(ids)):
        raise RebuildError("active descriptor cannot bind canonical chunk IDs")
    return meta


def _verify_fixture_mapping(path: Path, meta: Dict[str, Any], emb_obj: Any) -> None:
    """Bind trusted disposable LC docstore to manifest before any fixture writeback."""
    from langchain_community.vectorstores import FAISS
    vs = FAISS.load_local(str(path), emb_obj, allow_dangerous_deserialization=True)
    keys = {k for k in meta if k != "__meta__"}
    if (vs.index.ntotal != len(keys)
            or set(vs.index_to_docstore_id) != set(range(len(keys)))):
        raise RebuildValidationError("fixture LC index/docstore cardinality mismatch")
    seen = set()
    for v in vs.index_to_docstore_id.values():
        doc = vs.docstore.search(v)
        cid = str(doc.metadata["chunk_id"])
        if cid in seen or cid not in keys or doc.page_content != meta[cid]["text"]:
            raise RebuildValidationError("fixture LC docstore identity mismatch")
        seen.add(cid)
    if seen != keys:
        raise RebuildValidationError("fixture LC docstore IDs incomplete")


# ── Điều phối ──────────────────────────────────────────────────────────────
def rebuild_index_tu_postgres(
    *,
    active_dir: Optional[Path] = None,
    batch_size: int = 64,
    embed: Optional[Callable[[List[str]], List[List[float]]]] = None,
    danh_tinh: Optional[Dict[str, Any]] = None,
    ban_ghi: Optional[List[Dict[str, Any]]] = None,
    cap_nhat_embedding_id: Optional[Callable[[str, str], None]] = None,
    ghi_db: bool = True,
    tien_do: Optional[Callable[[int, int], None]] = None,
    keep_backup: int = 3,
    allowlist: Optional[Dict[str, Dict[str, Any]]] = None,
    fixture_only: bool = False,
    fixture_floor: int = 0,
) -> Dict[str, Any]:
    """A → B → C → D for disposable injected fixtures only; live rebuild BLOCKED. Ném thì index đang phục vụ vẫn nguyên vẹn.

    KHÔNG tự chạy ở bất kỳ đâu. Caller phải giữ ingress đóng, mọi reader/writer
    ngừng hoạt động suốt thời gian cấp ID, thăng cấp và đối soát DB/index:
    khóa ingest thường không bao trùm công cụ bảo trì này. CLI yêu cầu xác nhận
    riêng; xác nhận không tự chứng minh được môi trường đã quiesced.

    Không có ngữ liệu thì KHÔNG đụng vào index hiện có —
    dựng lại thành index rỗng là cách xoá dữ liệu mà trông như thành công.

    MỌI chunk đi qua ALLOWLIST trước khi được embed — kể cả `ban_ghi` truyền sẵn.
    `doc_chunks_tu_db()` đọc TẤT CẢ tài liệu chưa xoá; nếu lọc chỉ nằm ở đó thì người
    gọi nào truyền `ban_ghi` của riêng mình sẽ lách được, và lách được nghĩa là hàng
    rào không tồn tại. Lọc ở ĐÂY vì đây là chỗ duy nhất mọi đường dựng lại đi qua.

    Fixture phải khai allowlist tường minh, không dùng cấu hình active thật
    hoặc sentinel bỏ qua kiểm tra.
    """
    from app.domains.vectorstore import store as _ro_store
    _ro_store.refuse_writes("rebuild_index_tu_postgres")
    from app.domains.vectorstore import allowlist as _al
    from app.domains.vectorstore import store as _store

    # No verified maintenance/reopen controller exists for a cross-store rebuild.
    # Keep all real paths blocked even with operator --confirm-quiesced.
    if (fixture_only is not True or active_dir is None or ban_ghi is None
            or embed is None or danh_tinh is None or allowlist is None
            or (ghi_db and cap_nhat_embedding_id is None)):
        raise RebuildError("real rebuild BLOCKED pending reviewed maintenance/reconciliation controller")
    active = Path(active_dir).resolve()
    configured = Path(_store.INDEX_DIR).resolve()
    if active == configured or active in configured.parents or configured in active.parents:
        raise RebuildError("fixture must be disjoint from configured active index")
    staging = active.parent / f"{active.name}_staging"
    marker = active.parent / f"{active.name}_fixture-reconcile-pending"
    for artifact in (staging, marker):
        resolved = artifact.resolve()
        if resolved == configured or configured in resolved.parents or resolved in configured.parents:
            raise RebuildError("fixture artifact overlaps configured active index")
    if marker.exists() or marker.is_symlink() or staging.exists() or staging.is_symlink():
        raise RebuildError("fixture reconciliation/staging pending; retain all evidence, do not retry")
    dt = dict(danh_tinh)
    tho = len(ban_ghi)
    ban_ghi = _al.loc_ban_ghi(ban_ghi, allowlist)
    if tho != len(ban_ghi):
        print(f"[allowlist] {tho} chunk đọc được, {len(ban_ghi)} chunk được phép index "
              f"({tho - len(ban_ghi)} bị chặn vì tài liệu chưa được allowlist)", flush=True)
    if not ban_ghi:
        return {"promoted": False, "chunks": 0, "dim": 0, "backup": None,
                "chunks_doc_duoc": tho,
                "ly_do": ("không có chunk nào ĐƯỢC PHÉP index — giữ nguyên index hiện có"
                          if tho else
                          "không có chunk nào trong Postgres — giữ nguyên index hiện có")}

    # Allocate once, before embedding or staging. Old PostgreSQL rows (including
    # deleted/out-of-allowlist rows) may retain IDs absent from a restored index.
    # Read the chosen active directory, not the process-global index override.
    # An unreadable active manifest or a configured DB error must fail closed.
    active_meta = _read_active_manifest(active)
    first_id = _store._next_chunk_id_from_floor(active_meta, len(ban_ghi), fixture_floor)
    from langchain_core.embeddings import Embeddings

    class FixtureEmbeddings(Embeddings):
        def embed_documents(self, texts):
            return embed(texts)

        def embed_query(self, text):
            return embed([text])[0]

    emb_obj = FixtureEmbeddings()
    if active_meta:
        _verify_fixture_mapping(active, active_meta, emb_obj)

    vecs = sinh_vector([b["text"] for b in ban_ghi], embed=embed,
                       batch_size=batch_size, tien_do=tien_do)
    dim = kiem_vector(vecs)

    _ghi_staging(staging, ban_ghi, vecs, dim, dt, first_id=first_id, emb_obj=emb_obj)
    try:
        tham_dinh_staging(staging, so_chunk=len(ban_ghi), dim=dim, danh_tinh=dt)
        staged_meta = _read_active_manifest(staging)
        _verify_fixture_mapping(staging, staged_meta, emb_obj)
        if any(staged_meta[str(first_id + i)]["text"] != b["text"] for i, b in enumerate(ban_ghi)):
            raise RebuildValidationError("fixture staged allocation mapping mismatch")
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise

    # This marker is ONLY a test-fixture interruption receipt, not a production
    # maintenance lock or reopen proof. Retain old active, staged files and
    # intended mapping on interruption. Never rerun an unresolved fixture.
    so_db = 0
    if ghi_db:
        with marker.open("x", encoding="utf-8") as f:
            json.dump({"fixture_only": True, "desired": [
                [b["chunk_id"], str(first_id + i)] for i, b in enumerate(ban_ghi)
            ]}, f)
            f.flush()
            os.fsync(f.fileno())
        so_db = ghi_embedding_id(ban_ghi, cap_nhat=cap_nhat_embedding_id, first_id=first_id)

    backup = thang_cap(staging, active, keep=keep_backup)
    if ghi_db:
        marker.unlink()

    return {"promoted": True, "chunks": len(ban_ghi), "dim": dim,
            # Số chunk ĐỌC ĐƯỢC luôn được báo cùng số chunk ĐÃ INDEX. Chỉ báo số sau
            # thì một allowlist đặt sai khiến 3/189 chunk vào index vẫn trông như
            # thành công — hai con số cạnh nhau thì chênh lệch tự lộ ra.
            "chunks_doc_duoc": tho,
            "backup": str(backup) if backup else None,
            "embedding_id_da_ghi": so_db, "danh_tinh": dt}

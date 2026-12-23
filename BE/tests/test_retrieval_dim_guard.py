"""Index FAISS lệch số chiều với model hiện tại phải KÊU, không được im rồi tụt về BM25.

Bối cảnh: `store._load_index()` đã kiểm dim ở đường GHI (lệch thì xoá index, build lại).
Đường ĐỌC thì không: `hybrid._load_faiss_index()` đọc file rồi `idx.search(qv, k)` thẳng.
Cửa sổ hở là đổi `EMBEDDING_MODEL_NAME` rồi truy vấn TRƯỚC khi ingest lại lần nào.

Đo thật trước khi sửa — search vector 1024 chiều vào index 384 chiều:

    AssertionError :          <- message RỖNG

Cả hai caller trong `hybrid.py` bắt rồi log `"legacy FAISS search failed: %s"`, nên dòng
log ra cụt ngủn và truy hồi âm thầm tụt về BM25-only. Đúng lớp "hỏng mà không kêu" đã làm
ba sự cố tuần này khó tìm.

`__meta__["embedding_dim"]` được GHI 6 lần trong `store.py` và ĐỌC 0 lần — metadata có
sẵn, chỉ là chưa ai dùng. Guard này dùng số chiều của chính vector truy vấn nên không phụ
thuộc metadata có đúng hay không.
"""

from __future__ import annotations

import json

import faiss
import numpy as np
import pytest

from app.domains.retrieval.hybrid import HybridRetriever


def _meta(tmp_path, n=3):
    meta = {str(i): {"text": f"chunk {i}", "video": "doc.mp4", "source_stem": "doc"}
            for i in range(n)}
    meta["__meta__"] = {"version": "1.1", "num_chunks": n}
    p = tmp_path / "index.json"
    p.write_text(json.dumps(meta), encoding="utf-8")
    return p


def _index(tmp_path, dim, n=3):
    base = faiss.IndexFlatL2(dim)
    idx = faiss.IndexIDMap(base)
    idx.add_with_ids(np.random.RandomState(0).rand(n, dim).astype("float32"),
                     np.arange(n, dtype="int64"))
    p = tmp_path / "index.faiss"
    faiss.write_index(idx, str(p))
    return p


@pytest.fixture()
def retriever(tmp_path):
    return HybridRetriever(index_path=_index(tmp_path, dim=384),
                           meta_path=_meta(tmp_path))


def test_lech_dim_thi_nem_kem_giai_thich(retriever):
    """Thông điệp phải đủ để hành động: hai con số và cách dựng lại."""
    with pytest.raises(ValueError) as e:
        retriever._load_faiss_index(expected_dim=1024)
    msg = str(e.value)
    assert "384" in msg and "1024" in msg, f"phải nêu CẢ HAI số chiều: {msg}"
    assert "rebuild_chunk_index" in msg or "ingest" in msg, f"phải nói cách sửa: {msg}"


def test_khop_dim_thi_tra_index_binh_thuong(retriever):
    idx = retriever._load_faiss_index(expected_dim=384)
    assert idx.d == 384


def test_khong_truyen_dim_thi_giu_nguyen_hanh_vi_cu(retriever):
    """Guard là tuỳ chọn — caller cũ không truyền gì thì không đổi gì."""
    assert retriever._load_faiss_index().d == 384


def test_van_dung_cache_khi_co_guard(retriever, monkeypatch):
    """Guard KHÔNG được phá cache: đọc đĩa một lần dù gọi nhiều lần.

    Nếu guard vô tình đặt trước nhánh cache thì mỗi query lại read_index từ đĩa —
    biến một bản vá đúng thành một hồi quy hiệu năng trên hot path.
    """
    import app.domains.retrieval.hybrid as hy

    dem = []
    that = faiss.read_index
    monkeypatch.setattr(hy.faiss, "read_index",
                        lambda p, *a, **k: (dem.append(p), that(p, *a, **k))[1])

    for _ in range(3):
        retriever._load_faiss_index(expected_dim=384)
    assert len(dem) == 1, f"đọc đĩa {len(dem)} lần, cache hỏng"


def test_faiss_that_su_nem_loi_rong_neu_khong_co_guard(tmp_path):
    """Khoá lại LÝ DO guard tồn tại. Bỏ guard đi là quay về đúng chỗ này."""
    idx = faiss.read_index(str(_index(tmp_path, dim=384)))
    with pytest.raises(AssertionError) as e:
        idx.search(np.random.rand(1, 1024).astype("float32"), 3)
    assert str(e.value).strip() == "", "faiss đổi hành vi — xem lại lời giải thích ở guard"


def test_legacy_positional_identity_closed_and_conversion_preserves_file(tmp_path, monkeypatch):
    from app.domains.vectorstore import store

    path = tmp_path / "index.faiss"
    idx = faiss.IndexFlatL2(2)
    idx.add(np.array([[1., 0.], [0., 1.]], dtype="float32"))
    faiss.write_index(idx, str(path))
    meta_path = tmp_path / "index.json"
    contiguous = {"0": {"text": "a"}, "1": {"text": "b"}}
    meta_path.write_text(json.dumps(contiguous))
    r = HybridRetriever(index_path=path, meta_path=meta_path)
    assert r._load_faiss_index(expected_dim=2).ntotal == 2

    monkeypatch.setattr(store, "INDEX_PATH", str(path))
    monkeypatch.setattr(store, "active_meta_path", lambda: str(meta_path))
    original = path.read_bytes()
    for meta in ({"31": {"text": "a"}, "32": {"text": "b"}},
                 {**contiguous, "__meta__": {"vector_backend": "langchain_faiss"}}):
        meta_path.write_text(json.dumps(meta))
        with pytest.raises(store.IndexIdentityMismatch):
            r._load_faiss_index(expected_dim=2)
        with pytest.raises(store.IndexIdentityMismatch):
            store._load_index(2)
        assert path.read_bytes() == original


@pytest.mark.parametrize("meta_bytes", [
    None,                           # absent
    b"{invalid json",
    b"\xff",                      # invalid UTF-8
    b"[]", b"null",
    b'{"0":{"text":"a"},"1":{"text":"b"},"__meta__":null}',
    b'{"0":{"text":"a"},"1":{"text":"b"},"__meta__":"malformed"}',
    b'{"0":{"text":"a"},"1":{"text":"b"},"__meta__":{"vector_backend":[]}}',
    b'{"0":{"text":"a"},"1":{"text":"b"},"__meta__":{"vector_backend":"unknown"}}',
    b'{"0":{"text":"a"},"1":{"text":"b"},"__meta__":{"num_chunks":1}}',
    b'{"0":{"text":"a"},"1":{"text":"b"},"__meta__":{"num_chunks":"2"}}',
    b'{"0":null,"1":{"text":"b"}}',
    b'{"0":{"text":"a"},"0":{"text":"other"},"1":{"text":"b"}}',
])
def test_invalid_positional_manifest_never_deletes_existing_index(tmp_path, monkeypatch, meta_bytes):
    from app.domains.vectorstore import store

    path = tmp_path / "index.faiss"
    idx = faiss.IndexFlatL2(2)
    idx.add(np.array([[1., 0.], [0., 1.]], dtype="float32"))
    faiss.write_index(idx, str(path))
    manifest = tmp_path / "index.json"
    if meta_bytes is not None:
        manifest.write_bytes(meta_bytes)
    monkeypatch.setattr(store, "INDEX_PATH", str(path))
    monkeypatch.setattr(store, "active_meta_path", lambda: str(manifest))
    original = path.read_bytes()
    original_manifest = manifest.read_bytes() if manifest.exists() else None
    for dim in (2, 3):
        # Even a dimension mismatch must not trigger replacement/deletion after
        # a failed positional identity check.
        with pytest.raises(store.IndexIdentityMismatch):
            store._load_index(dim)
        assert path.read_bytes() == original
        assert (manifest.read_bytes() if manifest.exists() else None) == original_manifest

    r = HybridRetriever(index_path=path, meta_path=manifest)
    with pytest.raises(store.IndexIdentityMismatch):
        r._load_faiss_index(expected_dim=2)
    assert path.read_bytes() == original


def test_unreadable_positional_manifest_refuses_even_empty_index(tmp_path, monkeypatch):
    from app.domains.vectorstore import store

    path = tmp_path / "index.faiss"
    faiss.write_index(faiss.IndexFlatL2(2), str(path))
    # Directory is an unreadable-as-file manifest on every OS, unlike chmod.
    manifest = tmp_path / "index.json"
    manifest.mkdir()
    monkeypatch.setattr(store, "INDEX_PATH", str(path))
    monkeypatch.setattr(store, "active_meta_path", lambda: str(manifest))
    original = path.read_bytes()
    with pytest.raises(store.IndexIdentityMismatch):
        store._load_index(3)
    assert path.read_bytes() == original

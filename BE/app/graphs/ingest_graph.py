from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any, Callable

from filelock import FileLock
from langgraph.graph import END, StateGraph

from app.graphs.logger import _Timer, log_node_event
from app.graphs.sqlite_checkpointer import sqlite_saver_from_path
from app.domains.vectorstore import dong_bo as _db_index
from app.domains.vectorstore.persistence import PublishFailed as _PublishFailed
from app.graphs.state import IngestState
from app.domains.usage import UsageReservationContext
from app.domains.usage.accounting import INGEST_QUOTA_ERROR, require_ingest_reservation
from shared.source_id import canonical_source_stem

# Ingest chạy trong daemon thread (`QUEUE_ENABLED=false`), nên hai lượt upload cùng lúc
# có thể cùng đọc index, cùng append, rồi cùng xuất bản — lượt sau đè lượt trước và một
# tài liệu mất vector mà không ai báo. Khoá này bao TRỌN "append -> ghi DB -> xuất bản"
# thành một đoạn không chia cắt được.
#
# Phạm vi của khoá NÀY là trong-tiến-trình, và đó là giới hạn thật của `threading.Lock`
# chứ không phải một lựa chọn. Nhiều TIẾN TRÌNH cùng ghi (worker RQ) được chặn bởi
# `dong_bo.khoa_ghi_index()` — khoá Redis, đặt lồng ngay bên trong khoá này ở
# `embed_index_node`. Hai khoá, hai phạm vi, cùng bảo vệ một đoạn.
_KHOA_INDEX = threading.Lock()


def build_ingest_graph(
    *,
    update_source_status: Callable[..., None],
    data_dir: Path,
    extract_text: Callable[[str], str],
    split_text: Callable[[str], list[str]],
    append_to_index: Callable[..., None],
    build_memory_tree_for_sources: Callable[[list[str]], None],
    jobs_update: Callable[..., None] | None = None,
) -> Any:
    """
    Build LangGraph ingest pipeline.
    - Giữ nguyên hành vi status lifecycle: processing → index_ready → ready/error
    - Ghi logs local vào logs.sqlite
    """

    def _set_job(job_id: str, **kw: Any) -> None:
        if jobs_update is None:
            return
        try:
            jobs_update(job_id, **kw)
        except Exception:
            pass

    def extract_text_node(state: dict) -> dict:
        t = _Timer()
        try:
            update_source_status(state["source_id"], "processing", progress=0.1)
            _set_job(state["job_id"], status="running", progress=10, current_node="ExtractText")
            use_lc = (os.getenv("USE_LC_INGEST", "1") or "").strip().lower() not in ("0", "false", "no", "off")
            if use_lc:
                from app.domains.ingest.document_loader import load_document
                raw_docs = load_document(state["file_path"])
                if not raw_docs:
                    raise ValueError("Cannot read file content")
                stem = Path(state["file_path"]).stem
                for doc in raw_docs:
                    doc.metadata.setdefault("source", stem)
                    doc.metadata["file_path"] = state["file_path"]
                text = "\n\n".join(d.page_content for d in raw_docs)
                if not (text or "").strip():
                    raise ValueError("Cannot read file content")
                log_node_event(state["job_id"], "ExtractText", "ok", t.ms(), {"chars": len(text), "lc_docs": len(raw_docs)})
                return {
                    **state,
                    "text": text,
                    "raw_docs": raw_docs,
                    "progress": 10,
                    "current_node": "ExtractText",
                    "error": None,
                }
            text = extract_text(state["file_path"])
            if not (text or "").strip():
                raise ValueError("Cannot read file content")
            log_node_event(state["job_id"], "ExtractText", "ok", t.ms(), {"chars": len(text)})
            return {**state, "text": text, "progress": 10, "current_node": "ExtractText", "error": None}
        except Exception as e:
            log_node_event(state["job_id"], "ExtractText", "error", t.ms(), {"error": str(e)})
            return {**state, "error": str(e), "current_node": "ExtractText"}

    def normalize_node(state: dict) -> dict:
        """Raw -> Markdown (giữ heading/bảng) + làm sạch + lưu .md artifact.
        Lỗi ở đây KHÔNG chặn pipeline: để trống markdown -> chunk fallback text cũ."""
        t = _Timer()
        try:
            _set_job(state["job_id"], progress=20, current_node="Normalize")
            from shared.config import get_settings
            s = get_settings()
            markdown = ""
            md_path = ""
            if s.use_markdown_ingest:
                try:
                    from app.domains.ingest.markdown_convert import convert_and_save
                    from app.domains.ingest.clean import clean_markdown
                    raw_md, md_path = convert_and_save(state["file_path"], md_dir=s.md_dir or None)
                    markdown = clean_markdown(raw_md, source=state.get("filename"))
                except Exception as exc:
                    log_node_event(state["job_id"], "Normalize", "warn", t.ms(), {"fallback": str(exc)})
                    markdown = ""
            log_node_event(state["job_id"], "Normalize", "ok", t.ms(), {"md_chars": len(markdown)})
            return {**state, "markdown": markdown, "md_path": md_path, "progress": 20, "current_node": "Normalize", "error": None}
        except Exception:
            return {**state, "markdown": "", "progress": 20, "current_node": "Normalize", "error": None}

    def chunk_node(state: dict) -> dict:
        t = _Timer()
        try:
            update_source_status(state["source_id"], "processing", progress=0.3)
            _set_job(state["job_id"], progress=30, current_node="Chunk")
            from shared.config import get_settings
            s = get_settings()
            use_lc = (os.getenv("USE_LC_INGEST", "1") or "").strip().lower() not in ("0", "false", "no", "off")
            markdown = state.get("markdown") or ""
            chunk_headings: list[str] = []
            doc_text = ""           # hệ toạ độ char cho late chunking (chỉ nhánh markdown)
            spans: list = []        # span (start,end) trong doc_text, aligned với chunks

            if markdown and s.chunk_strategy == "markdown_header":
                # Structured: cắt theo heading; Enriched: contextual + hypo-QA (gate trong enrich)
                from app.domains.ingest.chunking import chunk_markdown_spans
                from app.domains.ingest import enrich
                doc_text, pieces = chunk_markdown_spans(markdown)
                doc_context = doc_text[:2000]
                usage_context = UsageReservationContext.from_dict(state.get("usage_context"))
                require_ingest_reservation(usage_context)
                chunks = []
                for piece_index, p in enumerate(pieces):
                    txt = enrich.contextualize(
                        p["text"], doc_context,
                        usage_context=usage_context,
                        usage_attempt_id=f"upload:contextualize:{piece_index}",
                    )
                    if s.contextual_embeddings:
                        require_ingest_reservation(usage_context)
                    qa = enrich.hypothetical_qa(
                        p["text"],
                        usage_context=usage_context,
                        usage_attempt_id=f"upload:hypothetical-qa:{piece_index}",
                    )
                    if s.hypo_qa:
                        require_ingest_reservation(usage_context)
                    if qa:
                        txt = txt + "\n\n" + qa
                    if txt.strip():
                        chunks.append(txt)
                        chunk_headings.append(p.get("heading_path", ""))
                        spans.append((p.get("start", -1), p.get("end", -1)))
            elif use_lc and state.get("raw_docs"):
                from app.domains.ingest.document_loader import split_documents
                chunk_size = int(os.getenv("CHUNK_SIZE", "500"))
                chunk_overlap = int(os.getenv("CHUNK_OVERLAP", "50"))
                lc_chunks = split_documents(state["raw_docs"], chunk_size, chunk_overlap)
                chunks = [c.page_content.strip() for c in lc_chunks if (c.page_content or "").strip()]
            else:
                chunks = split_text(state["text"])

            if not chunks:
                raise ValueError("No chunks generated")

            # Doc-level metadata (rẻ, không cần LLM): source/category/date/language — áp cho mọi chunk.
            doc_meta: dict[str, Any] = {}
            if s.enrich_metadata:
                from app.domains.ingest import enrich as _enrich
                dm = _enrich.attach_metadata(
                    state.get("text") or chunks[0],
                    source=state.get("filename") or "",
                    file_path=state.get("file_path"),
                )
                dm.pop("heading_path", None)
                dm.pop("page", None)
                doc_meta = dm

            # LATE CHUNKING: embed token TOÀN VĂN (doc_text) rồi mean-pool theo span →
            # mỗi vector "thấm" ngữ cảnh toàn cục. Chỉ nhánh markdown (có doc_text+spans).
            # CI/lỗi/encoder không sẵn → bỏ qua (late_embeddings=None) → EmbedAndIndex tự encode.
            late_embeddings = None
            late_chunking_eligible = bool(chunks and spans and len(spans) == len(chunks))
            late_chunking_fallback_reason = None
            # `s.late_chunking` (LATE_CHUNKING env, shared/config.py) was never actually
            # read here -- only SKIP_MODEL_LOAD gated this block, so LATE_CHUNKING=0 in
            # production's .env was silently a no-op. Loads BAAI/bge-m3 (~2GB) into THIS
            # process on first eligible ingest; on a memory-constrained host that's a
            # real OOM risk (2026-09-23 incident), and the config knob that was supposed
            # to be the emergency kill-switch for exactly that never worked.
            if (chunks and spans and len(spans) == len(chunks)
                    and os.getenv("SKIP_MODEL_LOAD") != "1" and s.late_chunking):
                try:
                    from app.domains.ingest.late_chunk import get_late_chunk_encoder
                    enc = get_late_chunk_encoder()
                    enc.warmup()  # nạp model NGOÀI mọi timeout (bài học playbook)
                    safe_spans = [(max(s0, 0), max(e0, 0)) for (s0, e0) in spans]
                    arr = enc.embed_document(doc_text, safe_spans)
                    # piece không định vị được (start<0) → fallback embed standalone (tránh vector 0)
                    for i, (s0, e0) in enumerate(spans):
                        if s0 < 0 or e0 <= s0:
                            arr[i] = enc.embed_query(chunks[i])[0]
                    late_embeddings = [row.tolist() for row in arr]
                    log_node_event(state["job_id"], "Chunk", "late_chunk_ok", t.ms(), {"vecs": len(late_embeddings)})
                except Exception as le:
                    log_node_event(state["job_id"], "Chunk", "late_chunk_skip", t.ms(), {"reason": str(le)})
                    late_embeddings = None
                    late_chunking_fallback_reason = f"encoder_error:{type(le).__name__}"
            elif not late_chunking_eligible:
                late_chunking_fallback_reason = "not_structure_eligible"
            elif os.getenv("SKIP_MODEL_LOAD") == "1":
                late_chunking_fallback_reason = "model_load_disabled"
            elif not s.late_chunking:
                late_chunking_fallback_reason = "late_chunking_config_disabled"

            log_node_event(state["job_id"], "Chunk", "ok", t.ms(), {"chunks": len(chunks), "md": bool(markdown)})
            return {
                **state,
                "chunks": chunks,
                "chunk_headings": chunk_headings,
                "doc_meta": doc_meta,
                "late_embeddings": late_embeddings,
                "late_chunking_eligible": late_chunking_eligible,
                "late_chunking_applied": late_embeddings is not None,
                "late_chunking_fallback_reason": late_chunking_fallback_reason,
                "progress": 30,
                "current_node": "Chunk",
                "error": None,
            }
        except Exception as e:
            log_node_event(state["job_id"], "Chunk", "error", t.ms(), {"error": str(e)})
            return {**state, "error": str(e), "current_node": "Chunk"}

    def _persist_sections_and_chunks(state, chunks, headings, faiss_ids, t) -> bool:
        """Ghi sections + document_chunks vào Postgres (FR-03.4 → FR-03.9).

        FAISS vẫn là chỉ mục tìm kiếm; Postgres giữ dữ liệu nghiệp vụ và là nơi
        quiz/review truy ngược về nguồn. Lỗi ở đây KHÔNG chặn pipeline — index đã
        ghi xong, chat vẫn chạy; chỉ log lại để biết mà chữa.

        TRẢ VỀ ĐƯỢC/KHÔNG (2026-08-29). Fail-open vẫn giữ, nhưng trước đây hỏng ở
        đây là hoàn toàn im: FAISS có chunk nên chat chạy ngon, `document_chunks`
        rỗng nên quiz/study-map/review/gap-analysis mất nguồn, mà tài liệu vẫn đi
        tới `Finalize` và báo `ready`. Người dùng thấy "xử lý xong", tạo quiz mới
        gặp lỗi vô nghĩa. Kết quả giờ đi vào `capabilities.structured_query` để
        trạng thái nói đúng thứ nó làm được.
        """
        try:
            from app.clients.llm_factory import embedding_identity
            from app.domains.documents import repository as docs_repo
            from app.domains.documents.sections import build_sections

            sections, chunk_keys = build_sections(
                [(headings[i] if i < len(headings) else "") for i in range(len(chunks))]
            )
            key_to_id = docs_repo.replace_sections(state["source_id"], sections)

            # Danh tính hỏi ĐỐI TƯỢNG embedding đang dùng, không hỏi cấu hình.
            # `EMBEDDING_MODEL_NAME` là thứ người ta ĐẶT; `embedding_identity()` là thứ
            # `get_embeddings()` THẬT SỰ trả về. Hai cái lệch nhau là chuyện đã xảy ra:
            # 2026-09-04 production embed bằng FPT `Vietnamese_Embedding` trong khi cột
            # này ghi `sentence-transformers/all-MiniLM-L6-v2` — nhãn mặc định của một
            # biến chưa ai đặt. Không hard-code provider nào ở đây: hàm kia tự khai.
            danh_tinh = embedding_identity()
            ids = list(faiss_ids or [])
            rows = []
            for i, text in enumerate(chunks):
                key = chunk_keys[i] if i < len(chunk_keys) else None
                rows.append({
                    "chunk_index": i,
                    "text": text,
                    "heading": (headings[i] if i < len(headings) else "") or None,
                    "token_count": len(text.split()),
                    "section_id": key_to_id.get(key) if key else None,
                    "embedding_id": ids[i] if i < len(ids) else None,
                    "embedding_model": danh_tinh.get("embedding_model_name"),
                    # Số chiều đo từ vector THẬT nếu có sẵn. Không gọi thêm một lượt
                    # embedding chỉ để điền nhãn — với provider từ xa đó là tiền thật.
                    # Và số chiều KHÔNG BAO GIỜ đủ để nhận diện không gian vector:
                    # bge-m3 và Vietnamese_Embedding đều 1024 (xem check_index_identity).
                    "embedding_dim": (len(state["late_embeddings"][0])
                                      if state.get("late_embeddings") else None),
                    # Danh tính canonical, cùng ba khoá với `index.json`
                    # (`store.INDEX_IDENTITY_KEYS`) để chunk và index so được với nhau.
                    "metadata_json": {"embedding_identity": danh_tinh},
                })
            n = docs_repo.replace_chunks(state["source_id"], rows)
            docs_repo.set_counts(
                state["source_id"],
                char_count=sum(len(c) for c in chunks),
                chunk_count=n,
            )
            log_node_event(state["job_id"], "PersistDocument", "ok", t.ms(),
                           {"sections": len(sections), "chunks": n})
            return True
        except Exception as exc:
            log_node_event(state["job_id"], "PersistDocument", "error", t.ms(),
                           {"error": str(exc)})
            print(f"⚠️ [ingest] Không ghi được sections/chunks vào DB: {exc}")
            # chunk_count = 0 chứ không để None: None là "chưa đo", 0 là "đã đo, rỗng".
            try:
                docs_repo.set_counts(state["source_id"], chunk_count=0)
            except Exception:
                pass
            return False

    def embed_index_node(state: dict) -> dict:
        t = _Timer()
        try:
            update_source_status(state["source_id"], "processing", progress=0.5)
            _set_job(state["job_id"], progress=75, current_node="EmbedAndIndex")

            all_chunks = state["chunks"]
            doc_meta = state.get("doc_meta") or {}
            headings = state.get("chunk_headings") or []
            # Định danh canonical ghi thẳng vào metadata để retrieval khớp CHÍNH XÁC.
            src_stem = canonical_source_stem(state["filename"])
            all_metadata = []
            for i, _chunk in enumerate(all_chunks):
                md = {
                    "source_stem": src_stem,
                    "source_id": state.get("source_id"),
                    "chunk_index": i,
                }
                if doc_meta:
                    md.update(doc_meta)  # source/category/date/language (doc-level)
                if i < len(headings) and headings[i]:
                    md["heading_path"] = headings[i]
                all_metadata.append(md)

            # LATE CHUNKING: vector mean-pool theo span, 1 vector / 1 chunk (cùng thứ tự).
            late = state.get("late_embeddings")
            embeddings = None
            if late:
                try:
                    import numpy as _np
                    if len(late) == len(all_chunks):
                        embeddings = _np.asarray(late, dtype="float32")
                except Exception as ee:
                    log_node_event(state["job_id"], "EmbedAndIndex", "late_map_skip", t.ms(), {"reason": str(ee)})
                    embeddings = None

            # Remote embedding usage must be captured at the provider boundary.
            # Compute before taking the shared index lock so network latency never
            # blocks unrelated index writers. Local encoders remain unmetered.
            usage_context = UsageReservationContext.from_dict(state.get("usage_context"))
            require_ingest_reservation(usage_context)
            if embeddings is None and usage_context is not None:
                from app.clients.llm_factory import FptEmbeddings, get_embeddings
                embedding_client = get_embeddings()
                if isinstance(embedding_client, FptEmbeddings):
                    import numpy as _np
                    embeddings = _np.asarray(
                        embedding_client.embed_documents_metered(
                            all_chunks,
                            usage_context=usage_context,
                            attempt_prefix="upload:embedding",
                        ),
                        dtype="float32",
                    )

            # BỐN việc dưới đây là MỘT: kéo bản index mới nhất về, gán vị trí trong
            # FAISS, ghi vị trí ấy xuống Postgres, rồi đẩy chính index ấy lên kho bền.
            # Tách ra là mở cửa cho trạng thái mà chunk trỏ vào một vector không tồn
            # tại ở đâu cả.
            #
            # Hai khoá, hai phạm vi, cả hai đều cần:
            #   `_KHOA_INDEX`      threading.Lock — hai thread trong CÙNG tiến trình
            #   `khoa_ghi_index()` Redis          — hai TIẾN TRÌNH worker
            # Cái thứ hai là no-op khi không có REDIS_URL, tức `QUEUE_ENABLED=false`
            # giữ nguyên hành vi cũ từng chữ.
            #
            # `dong_bo(bat_buoc=True)` nằm TRONG khoá và phải chạy TRƯỚC append: đọc
            # bản cũ rồi append rồi publish là cách hai worker xoá vector của nhau.
            # Kéo bản mới nhất về ở đây, dưới khoá, thì lượt sau luôn append lên đúng
            # cái mà lượt trước vừa xuất bản.
            with _KHOA_INDEX, _db_index.khoa_ghi_index():
                _db_index.dong_bo_truoc_khi_ghi()

                if embeddings is not None:
                    faiss_ids = append_to_index(
                        chunks=all_chunks,
                        source_name=src_stem,
                        custom_metadata=all_metadata,
                        batch_size=32,
                        embeddings=embeddings,
                    )
                else:
                    # CI/không có late vector → tự encode trong append_to_index.
                    faiss_ids = append_to_index(
                        chunks=all_chunks,
                        source_name=src_stem,
                        custom_metadata=all_metadata,
                        batch_size=32,
                    )

                co_chunk_db = _persist_sections_and_chunks(
                    state, all_chunks, headings, faiss_ids, t)

                # Xuất bản NGAY, trong cùng khoá. `cong_bo_sau_ingest` ném khi
                # persistence đang bật mà đẩy hỏng — cố ý khác `publish_sau_rebuild`
                # (xem docstring ở đó). Chưa bật thì no-op, nên máy dev và CI không
                # đổi hành vi.
                from app.domains.vectorstore import persistence as _ps

                ket_qua_cong_bo = _ps.cong_bo_sau_ingest()
            if ket_qua_cong_bo.get("published"):
                log_node_event(state["job_id"], "EmbedAndIndex", "published", t.ms(),
                               {"version": ket_qua_cong_bo.get("version"),
                                "files": ket_qua_cong_bo.get("files")})

            source_stem = src_stem
            update_source_status(
                state["source_id"],
                status="index_ready",
                progress=0.7,
                substatus="faiss_ready",
                # `structured_query` = có dòng trong Postgres `document_chunks` không.
                # Quiz / study map / review / gap analysis đọc từ ĐÓ, không đọc FAISS.
                capabilities={"chunk_query": True, "memory_query": False,
                              "structured_query": co_chunk_db},
            )

            log_node_event(state["job_id"], "EmbedAndIndex", "ok", t.ms(), {"chunks": len(all_chunks)})
            # Mang cờ qua state: `update_status` THAY capabilities chứ không gộp, nên
            # nhánh BuildMemoryTree ghi sau sẽ xoá mất `structured_query` nếu không
            # truyền tiếp. (Gộp ở tầng repository thì không caller nào tắt được một
            # capability nữa — chọn truyền tiếp cho rõ ràng.)
            return {**state, "source_stem": source_stem, "structured_query": co_chunk_db,
                    "progress": 75, "current_node": "EmbedAndIndex", "error": None}
        except _PublishFailed as e:
            # Index trong bộ nhớ ĐÃ đổi và chunk ĐÃ có `embedding_id`. Không xoá gì
            # để "rollback": kiến trúc hiện tại không có giao dịch chung giữa FAISS
            # và Postgres, và xoá chunk là làm mất dữ liệu thật để che một lỗi mạng.
            # Thay vào đó nói thẳng ra, và KHÔNG cho tài liệu đi tiếp tới `ready`
            # (tức `completed`) — một tài liệu "xong" mà bản bền thiếu vector của nó
            # sẽ hỏng lặng lẽ ở lần khởi động sau.
            loi = (f"index đã cập nhật trong tiến trình nhưng CHƯA xuất bản được lên "
                   f"kho bền: {e}")
            log_node_event(state["job_id"], "EmbedAndIndex", "publish_failed", t.ms(),
                           {"error": str(e)})
            return {**state, "error": loi, "current_node": "EmbedAndIndex"}
        except (_db_index.KhongLayDuocKhoa, _db_index.KhongDongBoDuoc) as e:
            # Chưa đụng vào index: cả hai ngoại lệ này đều ném TRƯỚC `append_to_index`.
            # Tài liệu thành `failed` với lời nhắn thử lại được — đúng ngữ nghĩa, vì
            # nguyên nhân là một tiến trình khác đang ghi hoặc kho tạm thời không hỏi
            # được, không phải dữ liệu hỏng.
            loi = f"Chưa ghi được vào chỉ mục lúc này, hãy thử lại: {e}"
            log_node_event(state["job_id"], "EmbedAndIndex", "index_busy", t.ms(),
                           {"error": str(e)})
            return {**state, "error": loi, "current_node": "EmbedAndIndex"}
        except Exception as e:
            log_node_event(state["job_id"], "EmbedAndIndex", "error", t.ms(), {"error": str(e)})
            return {**state, "error": str(e), "current_node": "EmbedAndIndex"}

    def memory_tree_node(state: dict) -> dict:
        t = _Timer()
        try:
            _set_job(state["job_id"], progress=90, current_node="BuildMemoryTree")
            update_source_status(
                state["source_id"],
                status="index_ready",
                progress=0.8,
                substatus="building_memory_tree",
            )

            lock_path = str(data_dir / "memory_tree.lock")
            with FileLock(lock_path):
                if state.get("usage_context"):
                    build_memory_tree_for_sources(
                        [state["source_stem"]],
                        usage_context=state.get("usage_context"),
                    )
                else:
                    build_memory_tree_for_sources([state["source_stem"]])

            update_source_status(
                state["source_id"],
                status="ready",
                progress=1.0,
                substatus="memory_tree_ready",
                capabilities={"chunk_query": True, "memory_query": True,
                              "structured_query": bool(state.get("structured_query", True))},
            )

            log_node_event(state["job_id"], "BuildMemoryTree", "ok", t.ms())
            return {**state, "progress": 90, "current_node": "BuildMemoryTree", "error": None}
        except Exception as e:
            log_node_event(state["job_id"], "BuildMemoryTree", "error", t.ms(), {"error": str(e)})
            # Không revert status về processing; giữ index_ready và gắn lỗi
            try:
                update_source_status(
                    state["source_id"],
                    status="index_ready",
                    progress=0.8,
                    substatus="memory_tree_failed",
                    capabilities={"chunk_query": True, "memory_query": False,
                                  "structured_query": bool(state.get("structured_query", True))},
                    error=str(e),
                )
            except Exception:
                pass
            return {**state, "error": str(e), "current_node": "BuildMemoryTree"}

    def finalize_node(state: dict) -> dict:
        _set_job(state["job_id"], status="done", progress=100, current_node="Finalize")
        log_node_event(state["job_id"], "Finalize", "ok", 0.0)
        return {**state, "progress": 100, "current_node": "Finalize"}

    def error_handler_node(state: dict) -> dict:
        raw = state.get("error")
        err = (str(raw).strip() if raw is not None else "") or "unknown error"
        _set_job(state["job_id"], status="error", progress=0, current_node="ErrorHandler", error_text=err)
        log_node_event(state["job_id"], "ErrorHandler", "error", 0.0, {"error": err})
        # BuildMemoryTree already recorded the quota error and retained chunk_query.
        if state.get("current_node") == "BuildMemoryTree" and err == INGEST_QUOTA_ERROR:
            return {**state, "current_node": "ErrorHandler"}
        try:
            update_source_status(state["source_id"], status="error", progress=0.0, error=err)
        except Exception:
            pass
        return {**state, "current_node": "ErrorHandler"}

    # LangGraph không cho router trả về '' — key phải có trong mapping conditional_edges.
    def _route_err_or_continue(s: dict) -> str:
        return "ErrorHandler" if s.get("error") else "Continue"

    g = StateGraph(IngestState)
    g.add_node("ExtractText", extract_text_node)
    g.add_node("Normalize", normalize_node)
    g.add_node("Chunk", chunk_node)
    g.add_node("EmbedAndIndex", embed_index_node)
    g.add_node("BuildMemoryTree", memory_tree_node)
    g.add_node("Finalize", finalize_node)
    g.add_node("ErrorHandler", error_handler_node)

    g.set_entry_point("ExtractText")
    for node_name, next_name in (
        ("ExtractText", "Normalize"),
        ("Normalize", "Chunk"),
        ("Chunk", "EmbedAndIndex"),
        ("EmbedAndIndex", "BuildMemoryTree"),
        ("BuildMemoryTree", "Finalize"),
    ):
        g.add_conditional_edges(
            node_name,
            _route_err_or_continue,
            {"ErrorHandler": "ErrorHandler", "Continue": next_name},
        )
    g.add_edge("Finalize", END)
    g.add_edge("ErrorHandler", END)

    checkpointer = sqlite_saver_from_path(data_dir / "checkpoints.sqlite")
    return g.compile(checkpointer=checkpointer)


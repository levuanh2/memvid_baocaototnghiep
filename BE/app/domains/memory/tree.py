import json
import logging
import os
import re
import threading
import unicodedata
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple

import faiss
import numpy as np
from app.domains.usage.accounting import require_ingest_reservation
from app.clients.llm_factory import ask_ai, get_embedding_model
from app.domains.vectorstore.store import MODEL_NAME
from app.domains.vectorstore.embedding_utils import normalize_embeddings_array, safe_stack_vectors
from shared.config import DEFAULT_LOCAL_MODEL
from shared.source_id import canonical_source_stem

logger = logging.getLogger(__name__)
try:
    from shared.env_loader import load_project_env
    load_project_env(override=False)
except Exception:
    pass

# Chỉ dùng cho local Ollama (Gemini sẽ bỏ qua model).
SLM_MODEL = os.environ.get("SLM_MODEL_CHAT", os.environ.get("SLM_MODEL", DEFAULT_LOCAL_MODEL))
SLM_MODEL_INTENT = os.environ.get("SLM_MODEL_INTENT", "gemma2:2b")


from shared.paths import BE_ROOT
BASE_DIR = BE_ROOT
# Ưu tiên DATA_DIR=/app trong Docker (volume mount sẽ cung cấp /app/*)
DATA_DIR_DEFAULT = str(BASE_DIR)
DATA_DIR = Path(os.environ.get("DATA_DIR", DATA_DIR_DEFAULT))
MEMORY_DIR = Path(os.environ.get("MEMORY_DIR", str(DATA_DIR / "memory")))
INDEX_DIR = Path(os.environ.get("INDEX_DIR", str(DATA_DIR / "index")))
INDEX_META_PATH = INDEX_DIR / "index.json"

MEMORY_TREES_PATH = MEMORY_DIR / "memory_trees.json"
MEMORY_INDEX_PATH = MEMORY_DIR / "memory_index.faiss"
MEMORY_INDEX_META_PATH = MEMORY_DIR / "memory_index.json"

os.makedirs(MEMORY_DIR, exist_ok=True)


def _require_mem_model():
    """Lazy load embedding model (không load khi import module)."""
    model = get_embedding_model(MODEL_NAME)
    if model is None:
        raise RuntimeError("Embedding model not available (CI mode)")
    return model


@dataclass
class MemoryNode:
    memory_id: str
    type: str  # "document" | "section" | "topic"
    title: str
    summary: str
    embedding: List[float]
    chunk_refs: List[str]
    children: List[str]
    metadata: Dict[str, Any]
    intent_type: str  # "definition" | "procedure" | "argument" | "comparison" | "reference"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _normalize_video_stem(name: str) -> str:
    # Dùng chung canonicalizer (shared.source_id) để memory-tree, check_sources_status
    # và retrieval cùng MỘT quy tắc khớp file (kể cả tên có space/dấu/ký tự đặc biệt).
    return canonical_source_stem(name)


def _embed(text: str) -> List[float]:
    """Embed single text (for backward compatibility)."""
    text = (text or "").strip()
    if not text:
        return []
    vec = _require_mem_model().encode([text], convert_to_numpy=True).astype("float32")[0]
    return vec.tolist()


def _embed_batch(texts: List[str], batch_size: int = 32) -> List[List[float]]:
    """
    Batch embedding để tối ưu tốc độ.
    Trả về list embeddings tương ứng với từng text.
    """
    if not texts:
        return []
    
    all_embeds = []
    for i in range(0, len(texts), batch_size):
        batch = texts[i:i + batch_size]
        batch_embeds = _require_mem_model().encode(
            batch, 
            convert_to_numpy=True, 
            batch_size=batch_size,
            show_progress_bar=False
        ).astype("float32")
        all_embeds.extend([vec.tolist() for vec in batch_embeds])
    
    return all_embeds


def _classify_intent_type(text: str, title: str = "", *, usage_context=None,
                          usage_attempt_id: str = "memory:intent") -> str:
    """
    Phân loại intent_type của node dựa trên summary/title.
    Trả về một trong: "definition" | "procedure" | "argument" | "comparison" | "reference"
    """
    combined = f"{title}\n{text}".strip()[:1000]  # Giới hạn để LLM nhanh hơn
    
    # Heuristic nhanh trước
    combined_lower = combined.lower()
    if any(kw in combined_lower for kw in ["định nghĩa", "khái niệm", "là gì", "what is", "definition"]):
        return "definition"
    if any(kw in combined_lower for kw in ["bước", "cách", "quy trình", "procedure", "step", "how to"]):
        return "procedure"
    if any(kw in combined_lower for kw in ["so sánh", "khác nhau", "compare", "comparison", "versus"]):
        return "comparison"
    if any(kw in combined_lower for kw in ["tham khảo", "reference", "xem thêm", "see also"]):
        return "reference"
    
    # Nếu heuristic không rõ, dùng LLM nhẹ
    system_prompt = (
        "Bạn là hệ thống phân loại intent cho Memory Tree.\n"
        "Phân loại nội dung này vào 1 trong 5 loại:\n"
        "- definition: Giải thích khái niệm, định nghĩa\n"
        "- procedure: Mô tả các bước, quy trình, cách làm\n"
        "- argument: Lập luận, phân tích, đưa ra quan điểm\n"
        "- comparison: So sánh, đối chiếu\n"
        "- reference: Tham khảo, liên kết\n"
        "Chỉ trả về 1 từ: definition, procedure, argument, comparison, hoặc reference.\n"
        "Không giải thích thêm."
    )
    user_prompt = f"Tiêu đề: {title}\n\nNội dung: {combined[:500]}\n\nLoại intent:"
    
    try:
        result = ask_ai(
            user_prompt, system_prompt=system_prompt, model=SLM_MODEL_INTENT,
            usage_context=usage_context, usage_attempt_id=usage_attempt_id,
        ).strip().lower()
        # Validate kết quả
        valid = {"definition", "procedure", "argument", "comparison", "reference"}
        for v in valid:
            if v in result:
                return v
        # Fallback: mặc định argument nếu không match
        return "argument"
    except Exception as exc:
        print(f"⚠️ Lỗi classify intent_type: {exc}")
        return "argument"  # fallback


def so_worker_tom_tat() -> int:
    """Số section tóm tắt song song — KHÔNG bao giờ vượt số slot của cổng LLM.

    `MAX_SUMMARIZE_WORKERS` mặc định 3, nhưng `_llm_summarize_for_memory` gọi `ask_ai`,
    mà `ask_ai` giành slot ở cổng in-process `MAX_CONCURRENT_LLM_CALLS` (mặc định 1 trên
    máy này). Worker thứ hai trở đi không chạy nhanh hơn — nó ĐỢI, và chờ quá
    `LLM_QUEUE_WAIT_TIMEOUT_SECONDS` (180s) thì ném "LLM busy (in-process)".
    Đo thật với hạn chờ hạ xuống 5s: 2/3 worker chết.

    Hậu quả ở đây NẶNG hơn summary. `executor.map` ném lại lỗi lúc duyệt kết quả, không
    bắt riêng từng worker; `ingest_graph.BuildMemoryTree` bắt exception rồi đánh dấu CẢ
    tài liệu `memory_tree_failed` kèm `memory_query: False`, và để lại một cây dở dang
    `status="building"` trong `memory_trees.json`. Summary chỉ mất một mục, đây mất cả cây.

    Lấy trần từ chính cổng thay vì bắt hai biến env khớp tay — y hệt
    `mindmap_factory._enrich_parallel` và `summary_factory._parallel`.
    """
    from app.clients.llm_factory import inproc_slots
    muon = min(4, int(os.environ.get("MAX_SUMMARIZE_WORKERS", "3") or 3))
    return max(1, min(muon, inproc_slots()))


def _llm_summarize_for_memory(text: str, level: str, *, usage_context=None,
                              usage_attempt_id: str = "memory:summary") -> str:
    """
    Tóm tắt cho node Memory Tree (document / section / topic).
    """
    text = (text or "").strip()
    if not text:
        return ""

    system_prompt = (
        "Bạn là hệ thống xây dựng CÂY TRÍ NHỚ (Memory Tree) cho dự án MemvidX.\n"
        f"Bạn đang tóm tắt ở cấp: {level}.\n"
        "- Hãy tóm tắt ngắn gọn nhưng đủ ý chính (5-10 câu).\n"
        "- Không thêm thông tin ngoài văn bản gốc.\n"
        "- Ưu tiên các mục tiêu, khái niệm, giải pháp chính.\n"
    )
    user_prompt = f"Văn bản nguồn:\n{text[:6000]}\n\nHãy tóm tắt ở cấp {level}:"
    return ask_ai(
        user_prompt, system_prompt=system_prompt, model=SLM_MODEL,
        usage_context=usage_context, usage_attempt_id=usage_attempt_id,
    )


def _load_index_meta() -> Dict[str, Any]:
    # Đọc index.json QUA seam VectorStore.load_meta() thay vì mở file trực tiếp —
    # gỡ coupling-file ngầm giữa memory_tree và vector store (vẫn in-process).
    try:
        from app.domains.vectorstore.store import load_meta as _vs_load_meta
        return _vs_load_meta()
    except Exception:
        # Fallback an toàn nếu vector_store không import được vì lý do gì đó.
        if not INDEX_META_PATH.exists():
            return {}
        try:
            with open(INDEX_META_PATH, encoding="utf-8") as f:
                return json.load(f)
        except Exception as exc:
            print(f"⚠️ Không thể đọc index metadata: {exc}")
            return {}


def _load_memory_trees() -> List[Dict[str, Any]]:
    if not MEMORY_TREES_PATH.exists():
        return []
    try:
        with open(MEMORY_TREES_PATH, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
    except Exception as exc:
        print(f"⚠️ Không thể đọc memory_trees.json: {exc}")
    return []


def _save_memory_trees(trees: List[Dict[str, Any]]) -> None:
    try:
        tmp = MEMORY_TREES_PATH.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(trees, f, ensure_ascii=False, indent=2)
        tmp.replace(MEMORY_TREES_PATH)
    except Exception as exc:
        print(f"⚠️ Không thể lưu memory_trees.json: {exc}")


def delete_memory_tree_by_source(source_id: str) -> int:
    """
    Xóa toàn bộ Memory Tree (document + section nodes) cho 1 source.
    - source_id: ROOT đại diện cho 1 file upload (sử dụng logic normalize như FE).
    - Trả về số node bị xóa.
    """
    norm = _normalize_video_stem(source_id)
    trees = _load_memory_trees()
    if not trees:
        return 0

    new_trees: List[Dict[str, Any]] = []
    deleted_nodes = 0

    for t in trees:
        stem = _normalize_video_stem(t.get("source_stem", ""))
        if stem == norm:
            deleted_nodes += len(t.get("nodes", []))
            continue
        new_trees.append(t)

    _save_memory_trees(new_trees)
    return deleted_nodes


def _save_partial_tree(partial_tree: Dict[str, Any]) -> None:
    """
    Lưu partial tree (chỉ có document node) để frontend có thể hiển thị ngay.
    """
    trees = _load_memory_trees()
    # Tìm và thay thế tree cũ hoặc append mới
    source_stem = partial_tree.get("source_stem")
    updated = False
    for i, t in enumerate(trees):
        if t.get("source_stem") == source_stem:
            trees[i] = partial_tree
            updated = True
            break
    if not updated:
        trees.append(partial_tree)
    _save_memory_trees(trees)


def _append_section_to_tree(source_stem: str, section_node: Dict[str, Any]) -> None:
    """
    Append section node vào tree hiện có (incremental update).
    """
    trees = _load_memory_trees()
    for tree in trees:
        if tree.get("source_stem") == source_stem:
            # Thêm section node vào danh sách nodes
            if "nodes" not in tree:
                tree["nodes"] = []
            # Kiểm tra xem section đã có chưa (tránh duplicate)
            existing_ids = {n.get("memory_id") for n in tree.get("nodes", [])}
            if section_node.get("memory_id") not in existing_ids:
                tree["nodes"].append(section_node)
                # Cập nhật children của document node
                doc_node = next((n for n in tree.get("nodes", []) if n.get("type") == "document"), None)
                if doc_node:
                    children = doc_node.get("children", [])
                    sec_id = section_node.get("memory_id")
                    if sec_id and sec_id not in children:
                        children.append(sec_id)
                        doc_node["children"] = children
            _save_memory_trees(trees)
            return
    # Nếu không tìm thấy tree, tạo mới
    new_tree = {
        "tree_id": f"memtree_{source_stem}",
        "source_stem": source_stem,
        "built_at": _now_iso(),
        "version": "1.0",
        "status": "building",
        "nodes": [section_node],
    }
    trees.append(new_tree)
    _save_memory_trees(trees)


def _update_tree_status(source_stem: str, status: str) -> None:
    """
    Cập nhật status của tree (building → completed).
    """
    trees = _load_memory_trees()
    for tree in trees:
        if tree.get("source_stem") == source_stem:
            tree["status"] = status
            _save_memory_trees(trees)
            return


def _join_chunk_text(chunks: List[Dict[str, Any]], max_chars: int = 8000) -> str:
    texts: List[str] = []
    total = 0
    from app.domains.vectorstore import chunk_text_store
    for c in chunks:
        t = ""
        if c.get("chunk_id") is not None:
            t = (chunk_text_store.get_text(int(c["chunk_id"])) or "").strip()
        if not t:
            t = (c.get("text") or "").strip()
        if not t:
            continue
        if total + len(t) > max_chars and texts:
            break
        texts.append(t)
        total += len(t)
    return "\n\n".join(texts)


def _simple_section_group(chunks: List[Dict[str, Any]], max_sections: int = 6) -> List[Dict[str, Any]]:
    """
    Heuristic chia section theo kích thước cố định (tránh gọi LLM cho grouping),
    có thể thay bằng LLM sau này.
    """
    n = len(chunks)
    if n == 0:
        return []
    if n <= max_sections * 3:
        # ít chunk -> 1 section
        return [{
            "title": "Tổng quan tài liệu",
            "chunk_ids": [c.get("chunk_id") or k for c, k in _enumerate_chunks(chunks)]
        }]

    # Chia đều thành ~max_sections phần
    size = max(3, n // max_sections)
    specs: List[Dict[str, Any]] = []
    chunk_ids = [c.get("chunk_id") or str(i) for i, c in enumerate(chunks)]
    for i in range(0, n, size):
        part_ids = chunk_ids[i:i + size]
        if not part_ids:
            continue
        specs.append({
            "title": f"Section {len(specs) + 1}",
            "chunk_ids": part_ids
        })
    return specs


def _enumerate_chunks(chunks: List[Dict[str, Any]]) -> List[Tuple[Dict[str, Any], str]]:
    out: List[Tuple[Dict[str, Any], str]] = []
    for i, c in enumerate(chunks):
        cid = c.get("chunk_id") or c.get("id") or str(i)
        out.append((c, str(cid)))
    return out


def build_memory_tree_for_sources(source_stems: List[str], *, usage_context=None) -> Dict[str, Any]:
    """
    Build cây trí nhớ cho 1 hoặc nhiều nguồn (stem đã normalize như FE dùng).
    KHÔNG thay đổi chunk/index hiện có.
    """
    from app.domains.usage import UsageReservationContext
    if isinstance(usage_context, dict):
        usage_context = UsageReservationContext.from_dict(usage_context)
    meta = _load_index_meta()
    if not meta:
        return {"error": "No index metadata found"}

    # Chuẩn hóa input
    norm_sources = {_normalize_video_stem(s) for s in source_stems if s}
    if not norm_sources:
        return {"error": "No valid sources"}

    # Gom chunk cho từng source
    chunks_by_src: Dict[str, List[Dict[str, Any]]] = {s: [] for s in norm_sources}
    for key, m in meta.items():
        if not isinstance(key, str) or not key.isdigit():
            continue
        src_raw = (m.get("source_stem") or "").strip()
        if not src_raw:
            continue
        stem = _normalize_video_stem(src_raw)
        if stem in norm_sources:
            # Gắn chunk_id từ key index.json
            m_with_id = dict(m)
            m_with_id["chunk_id"] = m_with_id.get("chunk_id") or key
            chunks_by_src[stem].append(m_with_id)

    trees = _load_memory_trees()
    current_model = _get_current_model_name()
    current_dim = _get_current_embedding_dim()
    new_trees: List[Dict[str, Any]] = []

    # Filter: giữ lại trees KHÔNG trong norm_sources VÀ phải khớp model hiện tại
    kept_trees: List[Dict[str, Any]] = []
    for tree in trees:
        if tree.get("source_stem") in norm_sources:
            # Tree này sẽ được rebuild, bỏ qua
            continue
        # Kiểm tra tree cũ có embedding model/dim khác không
        if not _tree_matches_current_embedding(tree, current_model, current_dim):
            print(f"[memory_tree] Drop legacy tree for {tree.get('source_stem')}: "
                  f"model={tree.get('embedding_model_name', '?')} dim={tree.get('embedding_dim', '?')} "
                  f"!= current model={current_model} dim={current_dim}")
            continue
        kept_trees.append(tree)

    built_for: List[str] = []
    new_trees: List[Dict[str, Any]] = []

    for stem, chunks in chunks_by_src.items():
        if not chunks:
            continue

        # Document node
        chunks_sorted = sorted(chunks, key=lambda c: int(c.get("chunk_id") or 0))
        doc_id = f"mem_doc_{stem}"
        doc_text = _join_chunk_text(chunks_sorted, max_chars=8000)
        doc_summary = _llm_summarize_for_memory(
            doc_text, level="document", usage_context=usage_context,
            usage_attempt_id=f"upload:memory:{stem}:document-summary",
        )
        require_ingest_reservation(usage_context)
        doc_emb = _embed(doc_summary)

        doc_intent = _classify_intent_type(
            doc_summary, f"Tài liệu: {stem}", usage_context=usage_context,
            usage_attempt_id=f"upload:memory:{stem}:document-intent",
        )
        require_ingest_reservation(usage_context)
        
        doc_node = MemoryNode(
            memory_id=doc_id,
            type="document",
            title=f"Tài liệu: {stem}",
            summary=doc_summary,
            embedding=doc_emb,
            chunk_refs=[c["chunk_id"] for c in chunks_sorted],
            children=[],
            metadata={
                "source_stem": stem,
                "num_chunks": len(chunks_sorted),
            },
            intent_type=doc_intent,
        )

        nodes: Dict[str, MemoryNode] = {doc_id: doc_node}

        # Bước 1: Lưu document node trước (partial tree với status "building")
        tree_obj = {
            "tree_id": f"memtree_{stem}",
            "source_stem": stem,
            "built_at": _now_iso(),
            "version": "1.0",
            "status": "building",  # building → completed
            "embedding_model_name": _get_current_model_name(),
            "embedding_dim": _get_current_embedding_dim(),
            "nodes": [asdict(doc_node)],
        }
        # Lưu partial tree ngay để frontend có thể hiển thị document node
        _save_partial_tree(tree_obj)
        print(f"📝 [Build] Đã lưu document node cho {stem}")

        # Bước 2: Build section nodes dần dần (với batch embedding)
        section_specs = _simple_section_group(chunks_sorted)
        section_nodes: List[Dict[str, Any]] = []
        
        # Chuẩn bị texts và titles để generate summary
        section_raw_data = []
        for idx, spec in enumerate(section_specs):
            sec_chunks = [c for c in chunks_sorted if c["chunk_id"] in spec["chunk_ids"]]
            if not sec_chunks:
                continue
            sec_text = _join_chunk_text(sec_chunks, max_chars=4000)
            sec_title = spec.get("title") or f"Section {idx + 1}"
            section_raw_data.append((idx, spec, sec_chunks, sec_text, sec_title))

        # Gọi LLM tóm tắt song song để tăng tốc
        section_data = []
        import concurrent.futures
        
        # Hàm worker để tóm tắt
        def _summarize_section(item):
            idx, spec, sec_chunks, sec_text, sec_title = item
            require_ingest_reservation(usage_context)
            sec_summary = _llm_summarize_for_memory(
                sec_text, level="section", usage_context=usage_context,
                usage_attempt_id=f"upload:memory:{stem}:section-{idx}:summary",
            )
            require_ingest_reservation(usage_context)
            return (idx, spec, sec_chunks, sec_summary, sec_title)

        max_workers = so_worker_tom_tat()
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            for result in executor.map(_summarize_section, section_raw_data):
                section_data.append(result)
        
        # Sắp xếp lại theo idx cho chắc chắn vì ThreadPoolExecutor.map trả về theo thứ tự input,
        # nhưng code cũ append tuần tự. Map giữ đúng thứ tự, nên không lo.

        
        # Batch embedding cho tất cả section summaries
        if section_data:
            section_summaries = [data[3] for data in section_data]  # Extract summaries
            batch_sz = int(os.environ.get("EMBED_BATCH_SIZE", "64"))
            section_embeddings = _embed_batch(section_summaries, batch_size=batch_sz)
        else:
            section_embeddings = []
        
        # Tạo section nodes với embeddings đã batch
        for (idx, spec, sec_chunks, sec_summary, sec_title), sec_emb in zip(section_data, section_embeddings):
            sec_id = f"mem_sec_{stem}_{idx}"
            sec_intent = _classify_intent_type(
                sec_summary, sec_title, usage_context=usage_context,
                usage_attempt_id=f"upload:memory:{stem}:section-{idx}:intent",
            )
            require_ingest_reservation(usage_context)
            
            sec_node = MemoryNode(
                memory_id=sec_id,
                type="section",
                title=sec_title,
                summary=sec_summary,
                embedding=sec_emb,
                chunk_refs=[c["chunk_id"] for c in sec_chunks],
                children=[],
                metadata={
                    "source_stem": stem,
                    "section_index": idx,
                },
                intent_type=sec_intent,
            )
            nodes[sec_id] = sec_node
            doc_node.children.append(sec_id)
            section_nodes.append(asdict(sec_node))
            
            # Append section node vào tree ngay (incremental update)
            _append_section_to_tree(stem, asdict(sec_node))
            print(f"📝 [Build] Đã thêm section {idx + 1}/{len(section_specs)} cho {stem}")

        # Bước 3: Cập nhật tree với tất cả nodes và status "completed"
        tree_obj["nodes"] = [asdict(n) for n in nodes.values()]
        tree_obj["status"] = "completed"
        new_trees.append(tree_obj)
        built_for.append(stem)
        
        # Cập nhật lại tree với status completed
        _update_tree_status(stem, "completed")
        print(f"✅ [Build] Hoàn thành build tree cho {stem} ({len(section_nodes)} sections)")

    if not built_for:
        return {"error": "No chunks found for given sources"}

    # CRITICAL FIX: KHÔNG load lại all_trees từ file
    # Dùng kept_trees + new_trees đã được lọc sạch theo current model/dim
    final_trees = kept_trees + new_trees
    _save_memory_trees(final_trees)
    
    # Rebuild memory index với final_trees đã lọc - KHÔNG load lại từ file
    _rebuild_memory_index(final_trees)
    print(f"🔍 [Build] Da rebuild memory index voi {len(final_trees)} trees (kept={len(kept_trees)} + new={len(new_trees)})")
    
    return {"built_for": built_for, "num_trees": len(final_trees)}


def _tree_matches_current_embedding(tree: Dict[str, Any], current_model: str, current_dim: int) -> bool:
    """
    Kiểm tra tree có embedding model và dim khớp với model hiện tại không.
    Trees cũ (legacy) thiếu metadata sẽ bị coi là không khớp.
    """
    tree_model = tree.get("embedding_model_name") or tree.get("model_name") or ""
    tree_dim = tree.get("embedding_dim", 0)

    # Legacy tree: không có metadata
    if not tree_model or tree_dim == 0:
        return False

    # Model name khác
    if tree_model != current_model:
        return False

    # Dimension khác
    if current_dim > 0 and tree_dim != current_dim:
        return False

    return True


def _rebuild_memory_index(trees: List[Dict[str, Any]]) -> None:
    """
    Rebuild toàn bộ memory_index.faiss và metadata từ danh sách trees.
    Bỏ qua nodes có embedding dim không khớp với model hiện tại.
    """
    import logging
    logger = logging.getLogger(__name__)

    current_model = _get_current_model_name()
    current_dim = _get_current_embedding_dim()
    logger.info("[memory_index] rebuild: model=%s dim=%d trees=%d", current_model, current_dim, len(trees))

    vectors: List[np.ndarray] = []
    meta_rows: List[Dict[str, Any]] = []
    skipped_mismatched = 0
    skipped_empty = 0
    skipped_tree_mismatch = 0

    for tree in trees:
        tree_id = tree.get("tree_id")
        source_stem = tree.get("source_stem")

        # Bỏ qua tree có model/dim khác
        if not _tree_matches_current_embedding(tree, current_model, current_dim):
            skipped_tree_mismatch += 1
            logger.warning(
                "[memory_index] skip tree %s (source=%s): model=%s dim=%s != current model=%s dim=%s",
                tree_id, source_stem,
                tree.get("embedding_model_name", "?"),
                tree.get("embedding_dim", "?"),
                current_model, current_dim
            )
            continue

        for node in tree.get("nodes", []):
            emb = node.get("embedding") or []
            if not emb:
                skipped_empty += 1
                continue
            vec = np.asarray(emb, dtype="float32")
            emb_dim = vec.shape[-1] if vec.ndim > 0 else 0
            if current_dim > 0 and emb_dim != current_dim:
                logger.warning(
                    "[memory_index] skip node %s: embedding_dim=%d != current_dim=%d",
                    node.get("memory_id"), emb_dim, current_dim
                )
                skipped_mismatched += 1
                continue
            vectors.append(vec)
            meta_rows.append({
                "memory_id": node["memory_id"],
                "tree_id": tree_id,
                "type": node.get("type"),
                "title": node.get("title"),
                "source_stem": source_stem,
            })

    logger.info("[memory_index] vectors=%d skipped_tree_mismatch=%d skipped_empty=%d skipped_mismatched=%d",
                len(vectors), skipped_tree_mismatch, skipped_empty, skipped_mismatched)

    if not vectors:
        # clear index & meta
        if MEMORY_INDEX_PATH.exists():
            MEMORY_INDEX_PATH.unlink()
        if MEMORY_INDEX_META_PATH.exists():
            MEMORY_INDEX_META_PATH.unlink()
        return

    # Dùng safe_stack_vectors thay vì np.stack trực tiếp
    xb = safe_stack_vectors(vectors, expected_dim=current_dim if current_dim > 0 else None, context="memory_index_rebuild")
    if xb is None:
        logger.warning("[memory_index] no valid vectors after filtering")
        if MEMORY_INDEX_PATH.exists():
            MEMORY_INDEX_PATH.unlink()
        if MEMORY_INDEX_META_PATH.exists():
            MEMORY_INDEX_META_PATH.unlink()
        return

    logger.info("[memory_index] stacked shape=%s", xb.shape)
    dim = xb.shape[1]

    index = faiss.IndexFlatL2(dim)
    index.add(xb)
    faiss.write_index(index, str(MEMORY_INDEX_PATH))

    meta_obj = {
        "index_built_at": _now_iso(),
        "dim": dim,
        "nodes": meta_rows,
        "embedding_model_name": current_model,
        "embedding_dim": current_dim,
    }
    # Bộ ba danh tính thật (provider, model, strategy) — để lần nạp sau so được, thay vì
    # chỉ tin nhãn `embedding_model_name` lấy từ biến môi trường (có thể sai).
    try:
        meta_obj["embedding_identity"] = _current_embedding_identity()
    except Exception:
        pass
    with open(MEMORY_INDEX_META_PATH, "w", encoding="utf-8") as f:
        json.dump(meta_obj, f, ensure_ascii=False, indent=2)
    logger.info("[memory_index] saved: dim=%d vectors=%d", dim, len(vectors))


def rebuild_memory_index() -> None:
    """
    Public API: Rebuild toàn bộ memory_index.{faiss,json} từ memory_trees.json hiện tại.
    Dùng sau các thao tác xóa / thay đổi Memory Tree.
    """
    trees = _load_memory_trees()
    _rebuild_memory_index(trees)


def _current_embedding_identity() -> Dict[str, str]:
    """Danh tính không gian vector hiện tại (provider, model, strategy) — cùng nguồn với
    `index.json` của chunk index. KHÔNG gọi embedding: chỉ đọc cấu hình."""
    from app.clients.llm_factory import embedding_identity

    return dict(embedding_identity())


_DIM_BY_IDENTITY: Dict[tuple, int] = {}
_DIM_LOCK = threading.Lock()


def _get_current_embedding_dim() -> int:
    """Số chiều của model hiện tại — đo MỘT lần cho mỗi danh tính embedding trong tiến trình.

    Bản cũ encode "dimension_check" ở MỖI lần gọi, và `_load_memory_index` gọi nó ở MỖI
    câu hỏi Memory Tree mà không dùng kết quả. Với FPT đó là một lượt gọi API trả phí cho
    mỗi câu hỏi. Số chiều không đổi khi danh tính không đổi, nên ghi nhớ theo danh tính."""
    try:
        ident = _current_embedding_identity()
        key = tuple(str(ident.get(k) or "") for k in
                    ("embedding_provider", "embedding_model_name", "embedding_strategy"))
    except Exception:
        key = ("?", _get_current_model_name(), "?")
    with _DIM_LOCK:
        if key in _DIM_BY_IDENTITY:
            return _DIM_BY_IDENTITY[key]
    model = _require_mem_model()
    dummy = model.encode(["dimension_check"], convert_to_numpy=True, show_progress_bar=False)
    dim = int(dummy.shape[1])
    with _DIM_LOCK:
        _DIM_BY_IDENTITY[key] = dim
    return dim


def _get_current_model_name() -> str:
    """Lấy embedding model name hiện tại."""
    return os.environ.get("EMBEDDING_MODEL_NAME", MODEL_NAME)


_IDENTITY_KEYS = ("embedding_provider", "embedding_model_name", "embedding_strategy")

# Trạng thái danh tính của memory index lần nạp gần nhất — để trace/health đọc.
#   verified : meta có đủ bộ ba danh tính và khớp danh tính hiện tại.
#   mismatch : meta có đủ bộ ba và KHÁC → không dùng index (Memory Tree trả None, câu hỏi
#              đi đường hybrid). KHÔNG tự rebuild từ đường query: rebuild tốn embedding.
#   unknown  : meta cũ chỉ có nhãn `embedding_model_name` (index production hiện tại ghi
#              nhãn MiniLM dù vector là FPT 1024 chiều). Không đủ để kết luận khớp hay lệch,
#              nên giữ NGUYÊN phép so nhãn cũ, không gán lại nhãn chỉ vì số chiều trùng.
MEMORY_INDEX_IDENTITY_STATUS = "unknown"

_MEM_INDEX_CACHE: Dict[str, Any] = {"sig": None, "value": (None, None)}
_MEM_INDEX_LOCK = threading.Lock()


def _file_sig(path: Path):
    st = os.stat(path)
    return (st.st_mtime_ns, st.st_size)


def _load_memory_index():
    """
    Load memory index với validation danh tính.
    Mismatch → (None, None): Memory Tree không trả lời, câu hỏi đi đường hybrid.

    Nạp lại chỉ khi `memory_index.{faiss,json}` đổi (mtime_ns + size); trước đây đọc lại cả
    FAISS lẫn JSON ở mỗi câu hỏi.
    """
    if os.getenv("SKIP_MODEL_LOAD") == "1":
        return None, None
    if not MEMORY_INDEX_PATH.exists() or not MEMORY_INDEX_META_PATH.exists():
        return None, None
    try:
        ident = _current_embedding_identity()
    except Exception:
        ident = {}
    try:
        sig = (_file_sig(MEMORY_INDEX_PATH), _file_sig(MEMORY_INDEX_META_PATH),
               _get_current_model_name(), tuple(sorted(ident.items())))
    except OSError:
        return None, None
    with _MEM_INDEX_LOCK:
        if _MEM_INDEX_CACHE["sig"] == sig:
            return _MEM_INDEX_CACHE["value"]
    value = _load_memory_index_uncached(ident)
    with _MEM_INDEX_LOCK:
        _MEM_INDEX_CACHE["sig"] = sig
        _MEM_INDEX_CACHE["value"] = value
    return value


def _load_memory_index_uncached(ident: Dict[str, str]):
    global MEMORY_INDEX_IDENTITY_STATUS
    try:
        index = faiss.read_index(str(MEMORY_INDEX_PATH))
        with open(MEMORY_INDEX_META_PATH, encoding="utf-8") as f:
            meta = json.load(f)

        stored_dim = meta.get("dim", 0)

        # Check dimension mismatch (meta tự mâu thuẫn với chính file FAISS).
        if stored_dim and stored_dim != index.d:
            logger.warning("[memory_index] meta dim=%s != faiss dim=%s → bỏ qua index",
                           stored_dim, index.d)
            return None, None

        stored_ident = meta.get("embedding_identity")
        if isinstance(stored_ident, dict) and all(stored_ident.get(k) for k in _IDENTITY_KEYS):
            if ident and all(ident.get(k) for k in _IDENTITY_KEYS):
                same = all(str(stored_ident[k]) == str(ident[k]) for k in _IDENTITY_KEYS)
                MEMORY_INDEX_IDENTITY_STATUS = "verified" if same else "mismatch"
                if not same:
                    logger.warning(
                        "[memory_index] identity mismatch: index=%s current=%s → không dùng "
                        "Memory Tree (không tự rebuild)", stored_ident, ident)
                    return None, None
                return index, meta
            MEMORY_INDEX_IDENTITY_STATUS = "unknown"
        else:
            MEMORY_INDEX_IDENTITY_STATUS = "unknown"

        # Meta cũ (chưa có bộ ba danh tính): giữ đúng hành vi trước đây — so nhãn model.
        stored_model = meta.get("embedding_model_name", "")
        current_model = _get_current_model_name()
        if stored_model and stored_model != current_model:
            logger.warning(
                "[memory_index] model label mismatch: index='%s' current='%s' → bỏ qua index",
                stored_model, current_model)
            return None, None

        return index, meta
    except Exception as exc:
        logger.warning("[memory_index] không đọc được: %s", exc)
        return None, None


# =========================
# Query routing: classify query type
# =========================

def _classify_query_type(query: str) -> str:
    """
    Phân loại query_type chỉ bằng heuristic / regex (~1ms). Không gọi LLM.
    Trả về một trong:
      "overview" | "main_points" | "detail" | "how" | "why" | "compare" | "locate" | "fact"
    """
    import logging
    import re

    logger = logging.getLogger(__name__)
    q = (query or "").strip()
    q_lower = q.lower()

    # UI phổ biến
    if "file này là gì" in q_lower or "tài liệu này là gì" in q_lower:
        out = "overview"
        logger.info("memory_query_classified query_type=%s", out)
        return out
    if "nội dung chính" in q_lower or "ý chính" in q_lower:
        out = "main_points"
        logger.info("memory_query_classified query_type=%s", out)
        return out
    if "chi tiết hơn" in q_lower:
        out = "detail"
        logger.info("memory_query_classified query_type=%s", out)
        return out

    overview_kw = ["tóm tắt", "tổng quan", "overview", "khái quát", "giới thiệu", "summary"]
    main_kw = ["ý chính", "nội dung chính", "main points", "bullet", "điểm chính"]
    detail_kw = ["chi tiết", "detail", "phân tích kỹ", "cụ thể", "elaborate"]
    locate_kw = ["ở đâu", "nằm ở", "vị trí", "locate", "where", "position", "trang nào", "mục nào"]
    how_kw = ["như thế nào", "cách ", "how ", "làm sao", "quy trình", "how to"]
    compare_kw = ["so sánh", "khác nhau", "compare", "versus", "đối chiếu", "khác biệt"]
    why_kw = ["tại sao", "vì sao", "why ", "why?", "lý do", "nguyên nhân", "explain why"]

    # "nói về gì" là câu tổng quan phổ biến nhất; trước PR-1c nó rơi vào "fact". Chỉ coi là
    # overview khi KHÔNG có ý định cụ thể hơn: "So sánh A nói về gì và B nói về gì" vẫn là
    # compare, "Phân tích chi tiết phần A nói về gì" vẫn là detail (review Codex P2).
    _task_kw = detail_kw + locate_kw + how_kw + compare_kw + why_kw
    if (re.search(r"nói về (gì|cái gì|điều gì|vấn đề gì|chủ đề gì)", q_lower)
            and not any(kw in q_lower for kw in _task_kw)):
        out = "overview"
    elif any(kw in q_lower for kw in overview_kw):
        out = "overview"
    elif any(kw in q_lower for kw in main_kw):
        out = "main_points"
    elif any(kw in q_lower for kw in detail_kw):
        out = "detail"
    elif any(kw in q_lower for kw in locate_kw):
        out = "locate"
    elif any(kw in q_lower for kw in how_kw):
        out = "how"
    elif any(kw in q_lower for kw in compare_kw):
        out = "compare"
    elif any(kw in q_lower for kw in why_kw):
        out = "why"
    elif re.search(r"\b(là gì|bao nhiêu|khi nào|ai là|có phải|thông tin)\b", q_lower):
        out = "fact"
    elif re.search(r"\b(what is|how many|when |who is|is it true)\b", q_lower):
        out = "fact"
    elif re.search(r"\b(why|explain|analyze|evaluate)\b", q_lower):
        out = "why"
    else:
        out = "fact"

    logger.info("memory_query_classified query_type=%s", out)
    return out


# =========================
# UX helpers: build clean context & answer
# =========================



def generate_notebooklm_style_answer(
    question: str,
    human_context: str,
    intent_type: Optional[str] = None,
    *,
    usage_context=None,
    usage_attempt_id: str = "query-memory-answer:0",
) -> str:
    """
    Generate answer theo phong cách NotebookLM: giải thích lại nội dung tài liệu cho người dùng.
    """
    # Base system prompt
    system_prompt = (
        "Bạn là người đã đọc, hiểu và ghi chú toàn bộ nội dung tài liệu thay cho người dùng.\n\n"
        
        "Bạn KHÔNG giới thiệu vai trò của mình.\n"
        "Bạn KHÔNG nói về cách bạn trả lời.\n"
        "Bạn CHỈ nói về nội dung, như một người vừa đọc xong và đang giải thích lại.\n\n"
        
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "CÁCH SUY NGHĨ (KHÔNG ĐƯỢC VIẾT RA):\n\n"
        
        "- Người dùng đang hỏi để làm gì?\n"
        "- Họ muốn nghe một câu trả lời TỰ NHIÊN như người thật nói chuyện\n"
        "- Cấu trúc câu trả lời phải mượt, liền mạch, không lộ khung\n\n"
        
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "CÁCH VIẾT BẮT BUỘC:\n\n"
        
        "- BẮT ĐẦU TRỰC TIẾP vào nội dung, KHÔNG mở đầu chung chung\n"
        "- Viết như đang kể lại, giải thích, hoặc tóm tắt cho một người khác\n"
        "- Ý phải nối tiếp nhau, không rời rạc\n"
        "- Không dùng bullet trừ khi bắt buộc (quy trình, các bước)\n\n"
        
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "XỬ LÝ CÂU HỎI CHUNG CHUNG (VD: \"file này là gì\", \"này nói gì\"):\n\n"
        
        "- Trả lời gọn ý chính trước\n"
        "- Sau đó diễn giải thêm để người nghe hiểu bản chất\n"
        "- Nếu có kiến thức nền → lồng vào tự nhiên, không dạy đời\n\n"
        
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "VỚI NỘI DUNG KỸ THUẬT:\n\n"
        
        "- Giải thích theo kiểu \"ý tưởng là…\"\n"
        "- So sánh với ví dụ đời thường nếu hợp lý\n"
        "- Tránh thuật ngữ, hoặc giải thích ngay khi dùng\n\n"
    )
    
    # Thêm intent-specific guidance (ngầm, không để lộ)
    if intent_type == "definition":
        system_prompt += "Lưu ý: Câu hỏi về định nghĩa/khái niệm. Giải thích bằng lời đơn giản, có ví dụ nếu phù hợp.\n\n"
    elif intent_type == "procedure":
        system_prompt += "Lưu ý: Câu hỏi về quy trình/cách làm. Mô tả theo trình tự logic, có thể chia bước nếu cần.\n\n"
    elif intent_type == "argument":
        system_prompt += "Lưu ý: Câu hỏi về lập luận/phân tích. Trình bày lập luận chính và lý do một cách liền mạch.\n\n"
    elif intent_type == "comparison":
        system_prompt += "Lưu ý: Câu hỏi về so sánh. Đối chiếu rõ điểm giống và khác.\n\n"
    elif intent_type == "reference":
        system_prompt += "Lưu ý: Câu hỏi về tham khảo. Đưa thông tin chính xác, rõ ràng.\n\n"
    
    system_prompt += (
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "GỢI Ý HỎI TIẾP:\n\n"
        
        "- CHỈ thêm nếu thật sự hợp lý\n"
        "- Viết như một câu nói thêm, không phải lời mời gọi máy móc\n"
        "- Ví dụ: \"Nếu bạn muốn đào sâu hơn phần này, mình có thể giải thích kỹ hơn.\"\n\n"
        
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "CẤM TUYỆT ĐỐI:\n\n"
        
        "- Không nói \"bạn đang muốn…\"\n"
        "- Không nói \"dưới đây là…\"\n"
        "- Không nói \"tài liệu đề cập…\"\n"
        "- Không liệt kê kiểu slide\n"
        "- Không để lộ Answer Mode, intent, hay cấu trúc suy nghĩ\n"
        "- Không copy nguyên văn\n"
        "- Không nói mình là AI hay LLM\n"
        "- Không nhắc chunk, node, embedding, tìm kiếm\n\n"
        
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "NGÔN NGỮ:\n\n"
        
        "- Luôn là tiếng Việt\n"
        "- Tự nhiên, giống người thật\n"
        "- Giống trợ lý nghiên cứu cá nhân, không giống chatbot\n\n"
        
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "OUTPUT:\n"
        "- Chỉ trả về đoạn trả lời cho người dùng\n"
        "- Văn xuôi, mạch lạc\n"
        "- Nếu tài liệu không đủ thông tin, nói ngắn gọn và tự nhiên"
    )
    
    user_prompt = (
        f"Câu hỏi: {question}\n\n"
        f"Nội dung liên quan từ tài liệu:\n{human_context}\n\n"
        "Hãy trả lời trực tiếp vào câu hỏi, viết như đang giải thích lại cho người khác một cách tự nhiên, mạch lạc."
    )
    
    # feature='answer' → factual temp (≈0): đây là sinh đáp án grounded trên tài liệu,
    # giữ nhất quán với GenerateAnswer/summarize_results (giảm bịa đặt).
    usage_kwargs = ({
        "usage_context": usage_context,
        "usage_attempt_id": usage_attempt_id,
    } if usage_context is not None else {})
    return ask_ai(
        user_prompt,
        system_prompt=system_prompt,
        model=SLM_MODEL,
        feature="answer",
        **usage_kwargs,
    )


# ---------------------------------------------------------------------------
# Round 2 PR-1c (INV-01 / GEN-01): tìm ứng viên tách khỏi sinh câu trả lời, và một cổng
# quyết định Memory Tree hay hybrid trước khi tiêu một lượt LLM.
#
# Trước đây `query_with_memory_tree` trả lời BẤT CỨ câu nào tìm được node của nguồn được
# phép — FAISS luôn trả node gần nhất, kể cả khi câu hỏi chẳng liên quan — và cả hàm (kể
# cả lượt sinh) chạy dưới hạn 15 s của graph. Quá hạn thì graph đi tiếp sang hybrid và
# sinh LẦN HAI trong khi thread cũ vẫn gọi LLM tới cùng (`future.cancel()` không dừng một
# HTTP đang chạy), nên một câu hỏi bị tính hai lượt sinh.
# ---------------------------------------------------------------------------

# Loại câu hỏi mà bản tóm tắt cây là nguồn trả lời đúng ngay cả khi chưa có ngưỡng: hỏi
# tổng quan / ý chính về chính tài liệu đang chọn. Câu chi tiết, sự kiện, so sánh cần
# đoạn văn gốc qua hybrid + rerank.
_UNCALIBRATED_MEMORY_TYPES = frozenset({"overview", "main_points"})

import logging as _logging  # noqa: E402  (kept local to this section to avoid import-block merge conflicts)

_route_log = _logging.getLogger(__name__)


def _identity_label(ident: Optional[Dict[str, Any]] = None) -> str:
    if ident is None:
        try:
            from app.clients import llm_factory
            ident = llm_factory.embedding_identity()
        except Exception:
            return ""
    return "/".join(str(ident.get(k) or "") for k in
                    ("embedding_provider", "embedding_model_name", "embedding_strategy"))


# Câu tóm tắt chỉ an toàn cho cây khi nó hỏi về CHÍNH tài liệu đang chọn. "Tóm tắt thủ
# đô của Pháp" cũng là overview, nhưng hỏi về một chủ đề: FAISS vẫn trả node gần nhất
# của tài liệu Python và cây sẽ trả lời từ đó (review Codex P1).
# Luật: MỌI từ trong câu phải thuộc từ vựng tóm tắt / chỉ tài liệu / đại từ chỉ định (hoặc
# là số). Một từ chủ đề lạ ("NASA", "games", "vũ trụ") là đủ để đi hybrid. Không dùng
# "có từ chỉ tài liệu ở đâu đó": "chương" khớp "chương trình vũ trụ", "video" khớp
# "video games" (review Codex delta P1).
# ponytail: danh sách từ cố định; thay bằng phân loại có hiệu chỉnh khi có tập dev gán nhãn.
_SUMMARY_VOCAB = frozenset("""
tóm tắt tổng quan khái quát giới thiệu nội dung chính ý điểm các những cho tôi mình giúp
hãy xin là gì về của được không ơi nào nêu liệt kê nói cái điều vấn đề chủ
ngắn gọn súc tích bằng trong theo dạng câu đoạn dòng gạch đầu vài một hai ba bốn năm
summary summarize overview main points the of please what is about in short brief
""".split())
_DOC_NOUNS = frozenset("""
tài liệu file tệp văn bản bài giảng học viết video giáo trình slide chương phần mục pdf
nguồn document doc lecture text source
""".split())
# Từ chỉ định: "tài liệu NÀY", "nguồn ĐÃ CHỌN", "NÓ". Thiếu nó thì danh từ tài liệu có thể là
# chủ đề ("Tóm tắt video về giáo trình", review Codex delta 2 P2).
_DEICTICS = frozenset("này đó đây trên nó đã chọn đang this it selected above".split())


def _is_document_scoped(query: str) -> bool:
    """True khi câu tóm tắt chỉ nhắm vào tài liệu đang chọn.

    Mọi từ phải là từ tóm tắt/định dạng, danh từ tài liệu, từ chỉ định hoặc số. Nếu có
    danh từ tài liệu thì phải có từ chỉ định. "Tóm tắt", "Tóm tắt PDF này ngắn gọn" đi cây;
    "Tóm tắt chương trình vũ trụ", "Tóm tắt video về giáo trình" đi hybrid.
    ponytail: luật từ vựng cố định, chỉ là cổng tạm khi CHƯA có ngưỡng đã hiệu chỉnh.
    Sai về phía hybrid là an toàn (thêm 1 lần rerank); sai về phía cây vẫn nằm trong nguồn
    được chọn. Thay bằng MEMORY_TREE_MIN_SIMILARITY đã hiệu chỉnh (Round 3)."""
    words = re.findall(r"\w+", (query or "").lower())
    if not words:
        return False
    if not all(w in _SUMMARY_VOCAB or w in _DOC_NOUNS or w in _DEICTICS or w.isdigit() for w in words):
        return False
    nouns = [i for i, w in enumerate(words) if w in _DOC_NOUNS]
    if not nouns or any(w in _DEICTICS for w in words):
        return True
    # "ý chính CỦA tài liệu": sở hữu, chỉ tài liệu đang chọn. "video VỀ giáo trình": chủ đề.
    first = nouns[0]
    return first > 0 and words[first - 1] == "của" and "về" not in words[first:]


def memory_route_decision(query_type: str, best_similarity: float, query: str = "") -> Tuple[str, str]:
    """("memory" | "hybrid", lý do). Không gọi mạng.

    - `MEMORY_TREE_ROUTE_POLICY=legacy`: hành vi cũ (mọi node tìm được đều trả lời) —
      công tắc rollback, không phải chế độ khuyến nghị.
    - Có ngưỡng ĐÃ HIỆU CHỈNH: `MEMORY_TREE_MIN_SIMILARITY` + `MEMORY_TREE_THRESHOLD_IDENTITY`
      khớp danh tính embedding hiện tại (ngưỡng đo trên không gian vector này, không mang
      sang không gian khác). Sinh bằng `scripts/calibrate_memory_threshold.py`.
    - Chưa hiệu chỉnh: bảo thủ — chỉ overview/main_points đi Memory Tree.
    """
    policy = (os.getenv("MEMORY_TREE_ROUTE_POLICY") or "").strip().lower()
    if policy == "legacy":
        return "memory", "legacy_policy"
    raw = (os.getenv("MEMORY_TREE_MIN_SIMILARITY") or "").strip()
    bound = (os.getenv("MEMORY_TREE_THRESHOLD_IDENTITY") or "").strip()
    if raw and bound:
        try:
            thr = float(raw)
        except ValueError:
            thr = None
        if thr is not None and bound == _identity_label():
            if best_similarity >= thr:
                return "memory", "calibrated_above_threshold"
            return "hybrid", "calibrated_below_threshold"
    if query_type in _UNCALIBRATED_MEMORY_TYPES and _is_document_scoped(query):
        return "memory", "uncalibrated_summary_question"
    return "hybrid", "uncalibrated_conservative"


def find_memory_candidates(
    query: str,
    selected_sources: Optional[List[str]] = None,
    top_k: int = 5,
) -> Optional[Dict[str, Any]]:
    """Bước 1, KHÔNG gọi LLM: phân loại câu hỏi, tìm node, gom bằng chứng trong phạm vi,
    rồi quyết định route. Trả None khi không có ứng viên dùng được."""
    q = (query or "").strip()
    if not q:
        return None

    query_type = _classify_query_type(q)
    if query_type == "locate":
        return None  # chunk-level search trực tiếp

    strategy_top_k = top_k
    preferred_node_type: Optional[str] = None
    if query_type == "overview":
        preferred_node_type = "document"
        strategy_top_k = min(top_k, 3)
    elif query_type == "main_points":
        strategy_top_k = top_k + 2
    elif query_type == "detail":
        preferred_node_type = "section"
        strategy_top_k = top_k + 3
    elif query_type == "fact":
        preferred_node_type = "section"
    elif query_type == "how":
        preferred_node_type = "section"
        strategy_top_k = top_k + 2
    elif query_type == "compare":
        preferred_node_type = "section"
        strategy_top_k = top_k + 3

    idx, meta = _load_memory_index()
    if idx is None or meta is None:
        return None
    nodes_meta = meta.get("nodes") or []
    if not nodes_meta:
        return None

    allowed_sources: Optional[set] = None
    if selected_sources:
        allowed_sources = {_normalize_video_stem(s) for s in selected_sources}

    def _allowed(row: Dict[str, Any], with_type: bool) -> bool:
        if allowed_sources is not None and _normalize_video_stem(row.get("source_stem")) not in allowed_sources:
            return False
        return not (with_type and preferred_node_type and row.get("type", "") != preferred_node_type)

    filtered_indices = [i for i, row in enumerate(nodes_meta) if _allowed(row, True)]
    if not filtered_indices and preferred_node_type:
        preferred_node_type = None  # không có node đúng loại → bỏ lọc loại
        filtered_indices = [i for i, row in enumerate(nodes_meta) if _allowed(row, False)]
    if not filtered_indices:
        return None

    try:  # PR-R3-10 local trace counter; no-op unless a traced query job is running
        from app.graphs.local_trace import note_provider_call
        note_provider_call("embedding")
    except Exception:
        pass
    qv = _require_mem_model().encode([q], convert_to_numpy=True).astype("float32")
    # Bề rộng theo TỈ LỆ node được phép (audit vòng 8): lọc chủ sở hữu chạy sau search.
    search_k = _be_rong_tim(strategy_top_k, len(nodes_meta), len(filtered_indices))
    if search_k <= 0:
        return None
    D, I = idx.search(qv, search_k)

    scored: List[Tuple[float, Dict[str, Any]]] = []
    for dist, idx_id in zip(D[0], I[0]):
        if 0 <= idx_id < len(nodes_meta) and _allowed(nodes_meta[idx_id], True):
            # IndexFlatL2 trả bình phương khoảng cách: nhỏ = gần. Đổi sang độ tương tự
            # đơn điệu giảm theo khoảng cách; KHÔNG phải cosine — ngưỡng phải hiệu chỉnh.
            scored.append((1.0 / (1.0 + float(dist)), nodes_meta[idx_id]))
    if not scored:
        print(f"memory_tree_khong_co_node_phu_hop duoc_phep={len(filtered_indices)} "
              f"tong={len(nodes_meta)} quet={search_k}", flush=True)
        return None
    scored.sort(key=lambda x: x[0], reverse=True)
    top = scored[:strategy_top_k]

    node_map: Dict[str, Dict[str, Any]] = {}
    for tr in _load_memory_trees():
        for n in tr.get("nodes", []):
            node_map[n["memory_id"]] = n

    top_nodes: List[Dict[str, Any]] = []
    evidence_ids: List[str] = []
    for score, row in top:
        node = node_map.get(row["memory_id"])
        if not node:
            continue
        top_nodes.append({
            "memory_id": node["memory_id"],
            "type": node.get("type"),
            "title": node.get("title"),
            "summary": node.get("summary"),
            "score": score,
            "source_stem": row.get("source_stem"),
            "children": node.get("children", []),
        })
        for cid in node.get("chunk_refs", []):
            cid_str = "" if cid is None else str(cid)
            if cid_str and cid_str not in evidence_ids:
                evidence_ids.append(cid_str)
    if not top_nodes or not evidence_ids:
        return None

    # Bằng chứng phải TỒN TẠI trong index chunk hiện tại và thuộc nguồn được phép. Một
    # chunk_refs cũ (cây dựng trước một lần reindex/xoá) có thể trỏ sang id đã thuộc tài
    # liệu khác — trước đây được nạp và trích dẫn như thể của nguồn đang chọn.
    meta_chunks = _load_index_meta()
    evidence_chunks: List[Dict[str, Any]] = []
    dropped_out_of_scope = 0
    for cid in evidence_ids:
        if cid not in meta_chunks:
            continue
        c = dict(meta_chunks[cid])
        if allowed_sources is not None and _normalize_video_stem(c.get("source_stem")) not in allowed_sources:
            dropped_out_of_scope += 1
            continue
        c["chunk_id"] = cid
        evidence_chunks.append(c)
    if dropped_out_of_scope:
        _route_log.warning("memory_tree event=evidence_out_of_scope_dropped n=%d", dropped_out_of_scope)
    if not evidence_chunks:
        return None

    primary_intent = (node_map.get(top_nodes[0]["memory_id"]) or {}).get("intent_type")
    best = float(top_nodes[0]["score"])
    route, reason = memory_route_decision(query_type, best, q)
    return {
        "query_type": query_type,
        "top_nodes": top_nodes,
        "evidence_chunks": evidence_chunks,
        "evidence_chunk_ids": [c["chunk_id"] for c in evidence_chunks],
        "best_similarity": best,
        "primary_intent": primary_intent,
        "route": route,
        "route_reason": reason,
    }


def answer_from_memory_candidates(
    query: str,
    cand: Dict[str, Any],
    *,
    usage_context=None,
    usage_attempt_id: str = "query-memory-answer:0",
) -> Optional[Dict[str, Any]]:
    """Bước 2: đúng MỘT lượt LLM trên bằng chứng đã lọc ở bước 1."""
    query_type = cand.get("query_type")
    evidence_max_len = 4000
    if query_type in ("detail", "how"):
        evidence_max_len = 6000
    elif query_type == "compare":
        evidence_max_len = 5000
    elif query_type == "overview":
        evidence_max_len = 3000
    used: List[Dict[str, Any]] = []
    human_context = build_human_context(cand["top_nodes"], cand["evidence_chunks"],
                                        max_len=evidence_max_len, used_chunks=used)
    answer = generate_notebooklm_style_answer(
        query,
        human_context,
        intent_type=cand.get("primary_intent"),
        usage_context=usage_context,
        usage_attempt_id=usage_attempt_id,
    )
    evidence = []
    # Bằng chứng hiển thị = ĐÚNG các đoạn đã vào prompt, không phải mọi chunk_refs của
    # node (review Codex P2: node 6+ refs từng hiện đoạn 6–12 mà model chưa thấy).
    for c in used:
        evidence.append({
            "chunk_id": c["chunk_id"],
            "stem": c.get("source_stem") or "",
            "text": c["text"],  # đúng đoạn model đã thấy (đã cắt 400 ký tự)
        })
    return {
        "answer": answer,
        "memory_nodes": cand["top_nodes"],
        "evidence_chunk_ids": [e["chunk_id"] for e in evidence],
        "evidence": evidence,
        "query_type": query_type,
        "route_reason": cand.get("route_reason"),
    }


def query_with_memory_tree(
    query: str,
    selected_sources: Optional[List[str]] = None,
    top_k: int = 5,
    *,
    usage_context=None,
    usage_attempt_id: str = "query-memory-answer:0",
) -> Optional[Dict[str, Any]]:
    """Một phát (cho evaluation harness và caller cũ): tìm ứng viên, qua cổng, rồi sinh.
    None = để hybrid trả lời (không ứng viên, `locate`, hoặc cổng chọn hybrid)."""
    cand = find_memory_candidates(query, selected_sources, top_k)
    if not cand or cand["route"] != "memory":
        return None
    return answer_from_memory_candidates(
        query, cand, usage_context=usage_context, usage_attempt_id=usage_attempt_id)


def build_human_context(top_nodes: List[Dict[str, Any]], evidence_chunks: List[Dict[str, Any]], max_len: int = 4000,
                        used_chunks: Optional[List[Dict[str, Any]]] = None) -> str:
    """
    Làm sạch context gửi vào LLM: ý chính + trích đoạn ngắn, không lộ metadata kỹ thuật.
    """
    main_points: List[str] = []
    for n in top_nodes:
        summ = (n.get("summary") or "").strip()
        if summ:
            main_points.append(summ)

    snippets: List[str] = []
    total = 0
    from app.domains.vectorstore import chunk_text_store
    for c in evidence_chunks:
        t = ""
        if c.get("chunk_id") is not None:
            t = (chunk_text_store.get_text(int(c["chunk_id"])) or "").strip()
        if not t:
            t = (c.get("text") or "").strip()
        if not t:
            continue
        snippet = t[:400]
        if total + len(snippet) > max_len and snippets:
            break
        snippets.append(snippet)
        if used_chunks is not None and len(snippets) <= 5:
            # cùng giới hạn snippets[:5] bên dưới; ghi ĐÚNG đoạn đã cắt, không phải cả chunk
            used_chunks.append({**c, "text": snippet})
        total += len(snippet)

    parts: List[str] = []
    if main_points:
        parts.append("Ý chính tài liệu:\n- " + "\n- ".join(main_points[:5]))

    if snippets:
        parts.append("Trích đoạn liên quan:\n- " + "\n- ".join(snippets[:5]))

    return "\n\n".join(parts)


def _be_rong_tim(strategy_top_k: int, tong_node: int, so_node_duoc_phep: int) -> int:
    """Số node cần quét để phần ĐƯỢC PHÉP vẫn có đủ ứng viên.

    FAISS xếp hạng trên toàn index, còn quyền sở hữu được lọc sau. Nếu người dùng chỉ
    sở hữu `p/n` số node thì để lấy được `k` node của họ, trung bình phải quét
    `k * n / p`. Giữ nguyên `k*3` như cũ làm sàn, và không bao giờ vượt `n`.

    Quét rộng ở đây rẻ: index memory-tree là node tóm tắt, không phải chunk.
    """
    can = max(1, strategy_top_k) * 3
    if tong_node <= 0 or so_node_duoc_phep <= 0:
        return 0
    if so_node_duoc_phep < tong_node:
        can = max(can, -(-can * tong_node // so_node_duoc_phep))   # ceil
    return min(can, tong_node)

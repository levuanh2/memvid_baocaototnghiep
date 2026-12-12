# 12 — Hợp đồng module

- **SHA:** `dd3427e120c80552851236fbe23e99a039761371` · **Ngày:** 2026-12-11 · **Tác giả:** Claude
- Đây là **đặc tả**, chưa phải mã. Round 2 cài đặt ([17](17-ROUND2-IMPLEMENTATION-SPEC.md)).
- Vấn đề cần giải:
  - `Retriever` Protocol hẹp hơn thực tế (INV-06, RET-03);
  - ba list song song lệch nhau (POST-01);
  - scope rỗng nghĩa là toàn corpus (RET-02);
  - điểm số không ghi ngữ nghĩa (RET-05, POST-07).

## 1. Hiện trạng hợp đồng

```python
# BE/shared/interfaces/retriever.py:16-33 (rút gọn)
@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: int; text: str; video_stem: str
    bm25_score: Optional[float] = None; vector_score: Optional[float] = None

class Retriever(Protocol):
    def retrieve(self, query, *, selected_sources=None, top_k=6) -> List[RetrievedChunk]: ...
```

Graph thực sự gọi thêm `category=`, `language=` (`query_graph.py:333-339`), và ensemble gọi `retrieve_bm25_only`, `retrieve_faiss_only` (`ensemble_retriever.py:29-31`). Comment ở `query_graph.py:91-93` thừa nhận đây là nợ.

## 2. Kiểu dữ liệu đề xuất

Python `dataclass(frozen=True)`. Không thêm pydantic vào đường nóng.

```python
@dataclass(frozen=True)
class AuthorizedScope:
    user_id: str | None          # None chỉ khi auth tắt (dev)
    source_stems: tuple[str, ...] # KHÔNG BAO GIỜ rỗng khi auth bật; dùng NO_OWNED sentinel
    public: bool = False          # chỉ True khi cờ auth tắt — tường minh, không suy từ rỗng
    cache_scope: str = "public"
    # Bất biến: tạo DUY NHẤT ở route (main.py) sau _resolve_owned_query_sources.

@dataclass(frozen=True)
class QueryRequest:
    job_id: str
    original_question: str
    standalone_question: str      # = original khi không có hội thoại
    history: tuple[dict, ...]     # đã lọc phạm vi + mốc reset
    scope: AuthorizedScope
    filters: dict                 # category/language
    budget: "Budget"
    use_memory_tree_hint: bool | None   # giữ tương thích cờ request cũ

@dataclass(frozen=True)
class QueryPlan:
    pipeline_id: str              # "legacy" | "fast_factual" | ...
    pipeline_version: str
    params: dict                  # top_k, candidate_k, rerank_top_n...
    reason: str                   # route_reason, ghi vào trace
    features: dict                # đầu ra QueryAnalyzer

@dataclass(frozen=True)
class RetrievalRequest:
    query: str
    scope: AuthorizedScope        # bắt buộc — retriever từ chối nếu thiếu
    top_k: int
    filters: dict
    channel: str = "hybrid"       # "bm25" | "dense" | "hybrid" | "memory_tree"

@dataclass(frozen=True)
class EvidenceItem:
    chunk_id: str                 # định danh bền (xem 03: hiện là vị trí FAISS)
    source_stem: str
    document_id: str | None
    text: str
    locator: dict | None          # trang/slide/heading khi có (IDX-01)
    scores: dict                  # {"bm25":..,"dense":..,"rrf":..,"rerank":..}
    score_semantics: dict         # {"rerank": "fpt_relevance_0_1"} — tránh POST-07
    origin: str                   # "bm25" | "dense" | "memory_tree_node" | ...

@dataclass(frozen=True)
class EvidenceSet:
    items: tuple[EvidenceItem, ...]   # thứ tự = thứ hạng; mọi phép lọc giữ nguyên item
    status: dict                      # {"rerank":"applied|fallback|skipped", "nli":..., "crag":...}
    index_version: str

@dataclass(frozen=True)
class ContextBundle:
    text: str
    used: tuple[str, ...]             # chunk_id đã đưa vào prompt, đúng thứ tự
    dropped: tuple[str, ...]          # do budget
    token_estimate: int

@dataclass(frozen=True)
class GenerationResult:
    answer: str
    cited_ids: tuple[str, ...]        # trích được từ answer (rỗng nếu prompt chưa yêu cầu)
    model: str; provider: str
    usage: dict
    is_fallback_message: bool         # thay cho gen_fallback

@dataclass(frozen=True)
class VerificationResult:
    evidence_status: str              # "supported" | "partial" | "none" | "unverified"
    citation_out_of_context: tuple[str, ...]
    abstain: bool
    checks: dict                      # tên check → applied/fallback/skipped
```

## 3. Hợp đồng operator

| Operator | Chữ ký | Bất biến |
|---|---|---|
| `Retriever` | `retrieve(RetrievalRequest) -> EvidenceSet` | Mọi item có `source_stem ∈ scope.source_stems`; scope rỗng mà không `public` thì `PermissionError`; không đọc state ngoài request |
| `Reranker` | `rerank(query, EvidenceSet, top_n) -> EvidenceSet` | Chỉ sắp xếp/cắt; **không bao giờ thêm item**; giữ nguyên `EvidenceItem` (sửa POST-01 theo cấu trúc) |
| `EvidenceFilter` (NLI, CRAG grade) | `(query, EvidenceSet) -> EvidenceSet` | Chỉ loại item; ghi lý do vào `status` |
| `ContextBuilder` | `(EvidenceSet, budget) -> ContextBundle` | `used ⊆ ids(EvidenceSet)`; không `break` khi một item quá dài mà bỏ qua item đó (POST-03) |
| `Generator` | `(QueryRequest, ContextBundle) -> GenerationResult` | Không được truy cập retriever |
| `Verifier` | `(GenerationResult, ContextBundle) -> VerificationResult` | Xác định khi không có model; lỗi thì `unverified`, **không** thì `supported` (POST-05) |
| `MemoryTreeRetriever` (adapter) | `retrieve(RetrievalRequest) -> EvidenceSet` | Tách *chọn node* khỏi *sinh câu trả lời* (INV-04). Node tóm tắt thành item `origin="memory_tree_node"` + các `chunk_refs` |

## 4. Legacy adapter (Round 2)

| Adapter | Bọc | Ghi chú |
|---|---|---|
| `HybridRetrieverAdapter` | `HybridRetriever` + `hybrid_retrieve_with_ensemble` | Nhận `RetrievalRequest`, chuyển `scope.source_stems` sang `selected_sources`; dựng `EvidenceItem` từ `RetrievedChunk` |
| `LegacyRerankerAdapter` | `rerank.rerank_texts` | Nhận text, trả `(index, score)`; adapter ánh xạ về item, nên không thể lệch stem |
| `LegacyMemoryTreeAdapter` | `query_with_memory_tree` | Round 2: bọc nguyên (vẫn trả answer) để giữ parity; Round 3 mới tách |
| `LegacyGeneratorAdapter` | `answer_with_document_context(_stream)` / `summarize_results` | Giữ prompt và `PROMPT_VERSION` |

`state` LangGraph vẫn là `dict` để không đổi checkpoint cũ (pending HITL). Kiểu mới đi vào state dưới **khoá mới** (`evidence_set`, `query_plan`), được serialize thành dict. Các khoá cũ (`retrieved_chunks`, `retrieved_stems`…) được **dẫn xuất** từ `evidence_set` cho tới khi không còn ai đọc.

## 5. Acceptance cho hợp đồng
- `isinstance(adapter, Retriever)` đúng với Protocol mới. Mypy/pyright chạy trên `shared/interfaces` không lỗi.
- Contract test cho mọi implementation:
  - item ngoài scope thì fail;
  - scope rỗng không `public` thì fail;
  - reranker không thêm item;
  - `retrieved_stems[i]` khớp `retrieved_chunk_ids[i]` sau rerank.
- Parity test: đường legacy cũ và adapter cho cùng `final_evidence_ids` + cùng payload trên bộ fixture.

## §R. Điều chỉnh sau review chéo (thay thế các phần mâu thuẫn ở trên)

Nguồn: [review/claude-adjudication.md](review/claude-adjudication.md).

- **Scope công khai.** Bỏ ngữ nghĩa "`public=True` với `source_stems` rỗng = toàn corpus". Thay bằng cờ tường minh `all_sources: bool`. Chỉ factory `authorized_scope_from_request` ở route được dựng scope. Auth bật thì `all_sources=True` bị từ chối. Bất biến "mọi item có `source_stem ∈ scope.source_stems`" áp khi `all_sources=False`.

- **ID.** `EvidenceItem.chunk_id` đổi thành `legacy_embedding_id`: vị trí FAISS, không bền qua rebuild. ID bền (`document_chunks.id`) chờ migration. Thêm trường tuỳ chọn `parent_id` cho small-to-big ([35], [36]).

- **Memory Tree ở Round 2–3.** Dùng interface tạm `LegacyMemoryAnswer`: trả câu trả lời kèm `evidence_chunk_ids`, **không** giả là `Retriever`. Retriever bằng chứng của Memory Tree là việc Round 4.

- **Tách vai trò.** `EvidenceFilter` chỉ bỏ item. Grader và rewrite của CRAG là *planner*: có thể kích hoạt một lượt truy hồi mới, nên không thuộc `EvidenceFilter`.

- **State.** Mọi khoá mới (`evidence_set`, sau này `query_plan`) phải khai báo trong `QueryState` (`app/graphs/state.py`) ở dạng JSON-safe; LangGraph bỏ khoá không khai báo. Ở Round 2–3 nguồn sự thật là **khoá cũ**, `evidence_set` là phép chiếu xác định. Phần §4 nói khoá cũ "được suy ra từ evidence_set" là trạng thái đích của Round 4, không phải Round 2.

- **Kiểm hợp đồng.** `isinstance` với Protocol runtime-checkable chỉ kiểm tên thành viên. Phải chạy mypy trên adapter và call site, cộng test hành vi (scope, định danh item).

- **QueryRequest.** Thêm `context_mode` và `history_scoped: bool`, để lịch sử không lọc theo nguồn không lọt vào pipeline (SEC-06).

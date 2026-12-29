# Kiến trúc StudyMap Adaptive Modular RAG

**AS-IS:** mã trên `integ/modular-rag@9918580a12f42c095ad89358e33b65ac34862681`. **Prototype riêng:** [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313) @ `399124e4d720b545cffae11b6f7161bde1ae5382`. **TO-BE:** hợp đồng và ranh giới đề xuất; sơ đồ mục tiêu không phải bằng chứng đã bật hoặc đã chạy production.

Đây là **Advanced Hybrid RAG, partially modular** đang chuyển dần sang **SM-MRAG**. Giữ Flask/Gunicorn, LangGraph, storage và API hiện tại. Hiện không có đồ thị quan hệ truy hồi hay vòng lặp tác tử đáp ứng định nghĩa GraphRAG/Agentic RAG/Self-RAG.

## 1. AS-IS: hệ thống và triển khai

```mermaid
flowchart LR
    UI["Browser: Reader / Library / Workspace"] --> FE["Render Static: studymap.space"]
    UI --> API["api.studymap.space -> EC2 Docker Compose"]
    FE -. "FE build pins API origin" .-> API
    API --> BE["Flask / Gunicorn: routes, jobs and LangGraph"]
    BE --> DB["PostgreSQL: owned application records"]
    BE --> VOL["Durable volumes: input docs, FAISS, Memory Tree, SQLite"]
    BE -. "configured adapter only" .-> RED["Redis cache and single-flight"]
    BE --> AI["Configured embedding / reranking / generation adapters"]
    MAIN["Protected main push"] --> CI["Shared required exact-SHA CI"]
    INTEG["integ/modular-rag push"] --> CI
    CI -. "only verified main push" .-> REL["Existing deployment gate"]
    REL --> API
    REL -. "same SHA, after verified backend" .-> FE
```

Mũi tên chấm từ integration đến CI biểu thị dùng chung kiểm tra, **không** nối vào trigger triển khai production. Nguồn topology: `render.yaml`, `docker-compose.prod.yml`, `.github/workflows/{ci,deploy}.yml` và [runbook EC2](../../../AWS_DEPLOYMENT.md). Kiểm tra cờ và log trong [ma trận runtime Round 1](../08-PRODUCTION-RUNTIME-MATRIX.md) chỉ có giá trị lịch sử ở snapshot audit. Production hiện tại cần xác minh riêng, không suy ra từ config repo hoặc từ PR. Không kiểm tra/đổi môi trường live trong lượt soạn spec.

### Indexing hiện tại

```mermaid
flowchart LR
    U["Owned upload / import"] --> X["ExtractText"]
    X --> N["Normalize"]
    N --> C["Chunk"]
    C --> E["EmbedAndIndex"]
    E --> F["FAISS vectors + index metadata"]
    E --> T["BuildMemoryTree: document / section summaries"]
    T --> Z["Finalize ingest job"]
    X -. "failed or cancelled" .-> ERR["ErrorHandler / terminal failure"]
    E -. "failed or cancelled" .-> ERR
    T -. "failed or cancelled" .-> ERR
```

Giữ parser, chunking và thứ tự node trong `BE/app/graphs/ingest_graph.py`. Không suy ra rằng mọi cấu hình đều thực thi tree hoặc có heading/page metadata. Không lấy row FAISS làm danh tính bền vững. IDX-06 đã rút; **không rebuild, relabel hoặc chữa production index** chỉ vì thay router. Xem [audit indexing](../03-INDEXING-AUDIT.md) và [index integrity](../round2/INDEX-INTEGRITY.md).

### Query, evidence và publication hiện tại

```mermaid
flowchart TD
    Q["HTTP query -> route ownership and quota -> job"] --> S["Server-built AuthorizedScope"]
    S --> W["Optional conversation rewrite within scope"]
    W --> C["LangGraph CheckSources + cache lookup"]
    C -->|cache candidate| P["Existing finalize / job delivery"]
    C -->|miss| M["Optional Memory Tree"]
    M -->|usable scoped candidate| G0["Legacy memory answer path"]
    M -->|miss or no candidate| H["Scoped BM25 + FAISS -> fusion"]
    H --> R["Optional rerank / context checks"]
    R --> CT["ContextBuilder"]
    CT --> GEN["GenerateAnswer -> Evaluate / FeedbackLoop"]
    G0 --> HG["Optional ReviewGate / resume checkpoint"]
    GEN --> HG
    HG --> P
    C -. "invalid scope" .-> E["Safe error / no answer"]
    H -. "invalid evidence scope" .-> E
    P --> OUT["Legacy envelopes: HTTP / SSE / polling / conversation"]
    R -. "flagged parity only" .-> ES["EvidenceSet shadow consumers"]
```

Đây là sơ đồ **đơn giản hóa** các đường query job, không phải cam kết mọi nhánh streaming/cache/single-flight/HITL đã đi qua một publication gate. Graph có nhánh theo cờ, đường memory trực tiếp và legacy transforms vẫn cấp dữ liệu; `EvidenceSet`/parity của #310 là đối chiếu, không phải chứng nhận semantic. #319 đưa hai regression vào integration: scope hậu truy hồi trước generator và cache epoch fence. Với đường Memory Tree hai pha, ứng viên không hợp lệ bị loại và chỉ nhánh hybrid độc lập đã kiểm scope có thể chạy; nhánh hybrid có evidence ngoài scope trả 403. Đây là ranh giới riêng, **không** đóng việc chuẩn hóa publication end-to-end của #311.

[#318](https://github.com/levuanh2/memvid_baocaototnghiep/pull/318) đã vào nhánh [#311](https://github.com/levuanh2/memvid_baocaototnghiep/pull/311), nhưng #311 chưa merge vào baseline này. Kiểm `INVALID_SCOPE → HTTP 403` xuyên endpoint và adapter, không đổi thành thiếu evidence. Nguồn: `BE/app/main.py`, `BE/app/graphs/query_graph.py`, `BE/shared/interfaces/rag.py`, [evidence parity](../round3/EVIDENCE-PIPELINE.md), [#319 closure](../round3/XFAIL-CLOSURE.md).

## 2. TO-BE: adaptive routing và pipeline composition

```mermaid
flowchart TD
    I["Trusted request -> server authorizes and reserves quota"] --> S["Immutable AuthorizedScope + query budget"]
    S --> Q["Vietnamese Query Understanding + optional scoped rewrite"]
    Q --> RT["Deterministic Adaptive Router"]
    RT --> DL["Typed RoutingDecision"]
    DL --> SH["Shadow: record would-route; execute A once"]
    DL --> RG["Pipeline Registry in offline fixture or approved future execution"]
    subgraph plans["Plans using the same scope and evidence contract"]
        A["A: Legacy adapter"]
        B["B: Scoped BM25 + dense FAISS + fusion"]
        D["D: Scoped section/document hierarchy + linked passages"]
    end
    SH --> A
    RG --> A
    RG --> B
    RG --> D
    D -. "only a scoped hierarchy miss and budget remains" .-> B
    B --> RR["Reranker -> EvidenceSet, never expands it"]
    D --> RR
    RR --> EQ["Evidence quality: scope, provenance, freshness, sufficiency"]
    EQ -->|authorized and sufficient| CB["ContextBuilder -> Grounded Generation"]
    EQ -->|authorized assessment completed: insufficient| G["G: Terminal abstention; no generation"]
    CB --> V["Independent checks -> Publication policy"]
    A --> V
    G --> V
```

Trong #313, registry, classifier, fake budgets, verifier và legacy-only shadow là **offline đã thử fixture**, chưa nối vào serving; A dùng fixture callback. Trong thiết kế chuyển đổi, không chạy cả `SH` và `RG` cho một request. B/D không được tự chạy trong shadow để lấy counterfactual. G không nằm trong registry: chỉ là kết quả kết thúc khi đánh giá evidence được phép đã hoàn tất và kết luận thiếu bằng chứng. INVALID_SCOPE/403, lỗi truy hồi, timeout hay hủy giữ trạng thái riêng. So sánh C và multi-hop E chỉ là cải tiến có điều kiện của Round 5. Không có learned/LLM router lúc này.

| Ranh giới | Đầu vào → đầu ra; quyền hạn |
| --- | --- |
| Authorization và store | Route kiểm auth/ownership, chuẩn hóa explicit selection, cấp `AuthorizedScope`; `all_sources` bảo vệ chỉ gồm nguồn đã xác minh. Không dùng tham số client, rewrite, cache payload hoặc deserialization để cấp mới scope. |
| Query understanding, rewrite, routing | Intent, complexity (có lý do), số lượng cấu trúc, follow-up và ambiguities. Rewrite giữ phạm vi/ngữ cảnh được phép. `RoutingDecision` mục tiêu: pipeline ID và version, router version, intent, complexity, reason code, yêu cầu evidence, deadline được cấp, fallback policy. Không tự cấp quota, budget, quyền truy hồi hoặc bypass verification/HITL. |
| Retriever, fusion, reranker | Retriever chỉ tạo evidence từ tập đã cho phép trước top-K. Fusion khử trùng lặp theo identity, giữ provenance. Rerank chỉ sắp lại, chấm điểm hoặc lọc; không sửa identity/text hay bổ sung item. D chỉ dùng node đã có liên kết evidence hợp lệ; không suy ra scope từ nhãn summary. |
| Evidence, context, generation | `EvidenceSet` giữ scope, identity, stages, index version và các trường cần cho kiểm chứng. Context builder chuẩn hóa/truncate có giới hạn; emitter nội bộ phải giữ ánh xạ nguồn thực sự đã vào context. Generation trả draft và claim/citation mapping, không trực tiếp publish. Không duy trì hai nguồn sự thật; legacy projection chỉ là cầu parity trước khi chuyển từng consumer. |
| Verification, HITL và publishing | Phân biệt auth, provenance/freshness, sufficiency, citation mapping và claim support/contradiction. Dùng kiểm tra xác định trước; semantic verifier bổ sung chỉ khi có ngân sách và thực nghiệm. Guard tại các ranh giới trước gọi model, preview, trả payload, persist và cache; giám sát bất biến bằng tests. |
| Orchestration và quan sát | Một budget/deadline chung qua mọi module, propagation cancellation; hạn chế số retrieval/provider calls, token, retries; timeout đồng bộ không được mô tả như preemption. Trace allowlist reason, thời gian, counts, version, would/actual route, fallback reason; không log raw source/query/answer, prompt hay secrets. |
| Evaluation | Offline/CI độc lập: fixtures -> declared development scope; 15 multi-doc chưa có scope bị quarantine. Không lấy gold relevance/evidence làm đầu vào; không đưa candidate test đã commit, raw traces hoặc credentials vào serving/tuning; candidate test không phải blinded. Test mù mới cần custody riêng. Chi tiết [scope correction](https://github.com/levuanh2/memvid_baocaototnghiep/blob/8331959b4370ed3a8a8a4868594e6a5a35ccb975/docs/research/modular-rag/round4/DEVELOPMENT-SCOPE-CORRECTION.md). |

### Index lifecycle mục tiêu và stable evidence

```mermaid
flowchart LR
    RAW["Authorized ingest + document revision"] --> CK["Normalized chunks with supported source locations"]
    CK --> ID["Document ID + stable chunk/evidence identity"]
    ID --> VEC["Pinned embedding and index revision"]
    ID --> TREE["Hierarchical nodes with linked evidence IDs"]
    VEC --> MAN["Matching index manifest and metadata"]
    TREE --> MAN
    MAN --> CHECK["Validate identity, corpus, model and index compatibility"]
    CHECK -->|ready and explicitly authorized| ACT["Activate matching index and fence caches"]
    CHECK -->|reject| OLD["Keep last verified index"]
```

Danh tính mới dùng document/chunk IDs có nguồn và revision; row FAISS chỉ là locator index-versioned. Trang/heading/offset là metadata tùy nguồn; thiếu thì không tạo giả. Một summary node là bản tóm tắt, không mặc nhiên là trích đoạn gốc. Không thực hiện migration/rebuild hoặc thay production metadata trong spec hay prototype; chỉ xét thay đổi index bằng gate tương ứng và manifest/rollback.

## 3. TO-BE: cache, evidence flow, verification và HITL

```mermaid
flowchart TD
    KEY["Verified scope + index version + cache epoch + pipeline/prompt version"] --> L["Look up eligible cache / single-flight"]
    L -->|candidate| RETRY["Confirm scope, freshness and publishable result"]
    L -->|miss or disabled| CUR["Run authorized query job"]
    RETRY -->|current| READY["Common policy may return verified result"]
    RETRY -->|stale or unsupported| CUR
    CUR --> RES["Final publishable and cache-eligible result"]
    RES --> F["Fence writes against live epoch / index"]
    F -->|still current| WRITE["Store in authorized namespace"]
    F -->|mismatch / unavailable| DISCARD["Skip write"]
    DEL["Delete / ingest / index activation"] --> ADV["Advance epoch; reject stale candidates"]
    ADV --> F
    ADV --> RETRY
```

Dùng L1/L2/retrieval caches theo cấu hình, single-flight chỉ chia sẻ trong phạm vi và vòng đời hợp lệ; pending/rejected HITL không được phục vụ như đáp án hay ghi cache. Khi epoch/index không xác nhận được, bỏ cache; không tháo authorization. #319 là test cho fence và stale-store, không khẳng định Redis linearizability hoặc đồng bộ tức thời khi lỗi mạng: [cache consistency](../round3/CACHE-CONSISTENCY.md), [limitations](../round3/XFAIL-CLOSURE.md). Redis, HITL và các cờ research không đổi.

```mermaid
flowchart TD
    E["Scoped EvidenceSet -> pre-generation scope and provenance checks"] --> EA{"Eligible evidence?"}
    EA -->|invalid scope| F403["INVALID_SCOPE: HTTP 403 or same typed terminal error"]
    EA -->|insufficient within scope| AB["Safe abstention; no unsupported citation"]
    EA -->|valid enough| G["Bounded generation -> draft"]
    G --> V["Validate current scope, version, citations and claim policy"]
    V -->|stale, unverified or invalid| STOP["Policy-specific safe outcome; no unreleased content"]
    V -->|review required| H["Authorized preview -> ReviewGate checkpoint"]
    H --> HR["Reauthorize resume; revalidate approved or edited draft"]
    H -->|rejected / cancelled| DONE["Terminal result; no answer cache"]
    HR --> PUB["Common final publication contract"]
    V -->|already approved by policy| PUB
    PUB --> HTTP["HTTP, SSE / polling"]
    PUB --> DB["Conversation persistence if allowed"]
    PUB --> CACHE["Cache / single-flight only if eligible"]
```

**Không đồng nhất lỗi:** authorization failure giữ trạng thái 403, không sinh/stream/persist/cache nội dung ngoài scope. Retrieval rỗng trong scope có thể thành abstention; stale/unverified mang trạng thái riêng, không gắn nhãn verified hay citation không xác minh. Timeout/cancel/provider fault giữ terminal result rõ ràng, không thử lại ngoài budget; fallback chỉ khi hợp đồng cho phép, scope không đổi. Nếu đã mở SSE, event terminal giữ error code/status thay cho tuyên bố rằng HTTP header đã đổi. Với HITL, giữ contract `ReviewGate` và thread/job ID, test checkpoint copy trước migration; quyền approve không thay thế kiểm tra citation hoặc scope.

## 4. TO-BE deployment: không có topology production mới

```mermaid
flowchart LR
    I["Integration exact SHA: CI + independent reviews"] --> RC["Release candidate with pinned manifest"]
    RC --> G["Release gates: backup, migration, rollback and owner approval"]
    G --> M["Protected main and exact-SHA push CI"]
    M --> BE["EC2 backend and health build SHA"]
    BE --> FE["Render frontend at matching SHA"]
    FE --> SM["Authorized smoke, observe, then separately reviewed feature flags"]
    SM -->|gate fails| RB["Hold release / reviewed rollback to known compatible version"]
```

Không đổi Cloudflare, Render, EC2, Supabase, quota hoặc flags trong prototype. Restore/cutover chỉ trên môi trường và dữ liệu được phép, không dùng backup hết hạn/manifest lệch SHA. Giữ API shape additive trước, không đổi thứ tự deploy. Xem [RELEASE-GATES](RELEASE-GATES.md), [Roadmap](ROADMAP.md), [Security invariants](../14-SECURITY-INVARIANTS.md), [module contracts](../12-MODULE-CONTRACTS.md), [rollout order](../../../release/v9.6/DEPLOY_ORDERING.md) và [backup gate](../../../release/v9.5/DEPLOY_BACKUP_GATE.md).

## Serving design review boundary

The [Adaptive Serving Contract](ADAPTIVE-SERVING-CONTRACT.md) distinguishes the current legacy carrier and optional Supervisor from proposed adaptive routing. It is authoritative for migration order, cache eligibility, closed transitions, API budget/envelope and HITL checkpoint compatibility; it does not activate any runtime path.

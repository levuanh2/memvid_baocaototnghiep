# StudyMap · R7-02 PRE-FLIGHT

**BENCHMARK NOT RUN · R7-02 BLOCKED · Production NO-GO.** Đây là hồ sơ mở gate, không phải phê duyệt chạy. Không mở hàng held-out/packet nhãn thật, đổi dataset/index/cache, tải/chạy model, gọi API trả phí hay tác động production.

## Snapshot GitHub · 2026-12-14 ICT

| Bằng chứng | SHA và trạng thái kiểm tra |
| --- | --- |
| [Integration](https://github.com/levuanh2/memvid_baocaototnghiep/commit/900b4a998ccdad4a7a496cd9d4ef29e70496162e) / [#322](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322/files) | `900b4a998ccdad4a7a496cd9d4ef29e70496162e`. #322 đã merge; delta so với baseline chỉ 3 tài liệu closeout. Đây là SHA nền để đặt tài liệu, **không** phải SHA benchmark đã khóa. |
| [Round 3 engineering CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49133309018) | `9918580a12f42c095ad89358e33b65ac34862681`: 14/14 jobs success trên chính SHA đó. Không phải benchmark. |
| [#320](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320) | `2b968e6c15c11d67b69ab4ac00f652eca2a645aa`, mở, không draft, chưa merge. [Master SPEC](https://github.com/levuanh2/memvid_baocaototnghiep/blob/2b968e6c15c11d67b69ab4ac00f652eca2a645aa/docs/research/modular-rag/master/MASTER-SPEC.md) · [TASK-QUEUE](https://github.com/levuanh2/memvid_baocaototnghiep/blob/2b968e6c15c11d67b69ab4ac00f652eca2a645aa/docs/research/modular-rag/master/TASK-QUEUE.md) · [RESEARCH-PROTOCOL](https://github.com/levuanh2/memvid_baocaototnghiep/blob/2b968e6c15c11d67b69ab4ac00f652eca2a645aa/docs/research/modular-rag/master/RESEARCH-PROTOCOL.md) · [CI tài liệu](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49150034994). Review advisory chỉ áp dụng cho tài liệu ở exact head. |
| [#321](https://github.com/levuanh2/memvid_baocaototnghiep/pull/321) | `95c1e99cd448fc9f588f38333d34d3e522a9c76a`, mở Draft, chưa merge. [Ledger nghiên cứu độc lập](https://github.com/levuanh2/memvid_baocaototnghiep/blob/95c1e99cd448fc9f588f38333d34d3e522a9c76a/docs/research/modular-rag/master/reviews/personal-dot/RESEARCH-VALIDATION.md) phân biệt nguồn/scope độc lập, nhãn, fixture và parity. |
| [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313) | `cb41e9e860a160ca58b21e9fae9c7846d1fce922`, mở Draft, chưa merge. [B6](https://github.com/levuanh2/memvid_baocaototnghiep/blob/cb41e9e860a160ca58b21e9fae9c7846d1fce922/docs/research/modular-rag/round4/BENCHMARK-PLAN.md) là plan/fixture; `PREPARED_NOT_RUN` không phải trạng thái thực thi hay bằng chứng chất lượng. |
| [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325) | `0ff1289c3e5d9d8e4933188cfea83a3b3562a98c`, mở Draft, chưa merge; chỉ thiết kế SEC-04/contract checks, không phải quyền bật public. |
| [#327](https://github.com/levuanh2/memvid_baocaototnghiep/pull/327) | `3be459b7431a025e98b1a09312798dc4f026d5a0`, mở Draft, chưa merge. [Review độc lập](https://github.com/levuanh2/memvid_baocaototnghiep/pull/327#pullrequestreview-6325692778) và [CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49225477995) xác nhận delta exporter (synthetic) trên đúng head: thiếu/sai version ở một retrieval row loại cả run khỏi export. E6 vẫn PENDING: cần review toàn chuỗi manifest → scorer → artifacts → promotion/SUCCESS → export và tích hợp vào exact run SHA. |
| [R7-01](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#issuecomment-7688085736) / [#315](https://github.com/levuanh2/memvid_baocaototnghiep/pull/315) | R7-01/source-first tooling là luồng riêng; 156 mục ưu tiên (78 dev, 78 candidate) chưa có chứng từ chấm tay/freeze được chấp nhận. #315 đã merge tại `0c5d6f6243a647a340beaaa2b158330f7dcba55c`; qrels/evidence không cấp quyền scope. |

Đã kiểm PR mở, lịch sử PR vào integration và tên nhánh/PR liên quan: không thấy gói pre-flight riêng trùng. Hồ sơ này bổ sung bảng chủ gate + tiêu chí nghiệm thu + mẫu khóa; không thay B6, ledger hoặc tooling R7-01.

## Checklist mở gate

**PASS** = có bằng chứng cho đúng phạm vi ghi ở hàng. **PENDING** = chưa đủ chứng cứ, không được chạy. **FAIL** = tuyên bố/điều kiện hiện tại không hợp lệ; không được bỏ qua. Chỉ xét mở gate khi các hàng bắt buộc cho track đã PASS và được review trên cùng bộ lock.

| Gate | Trạng thái | Người xác nhận và bằng chứng đủ |
| --- | --- | --- |
| E0. Baseline và thiết kế | PASS, tài liệu | Exact CI Round 3, SPEC/B6/ledger đã đối chiếu; không kế thừa thành runtime PASS. |
| E1. SHA, harness và QA | PENDING | **Claude kỹ thuật + Personal Dot**: exact clean code SHA/tree, dependency lock/runtime digest, config/harness/adapter SHA; CI và review độc lập đúng ref; evidence isolated graph/worker, auth/safety/HITL/quota không suy yếu, exact-runtime paired observations trên ca không held-out. Test teardown [#326](https://github.com/levuanh2/memvid_baocaototnghiep/pull/326) riêng, không coi Draft là integrated. |
| E2. Corpus, split, scope và freeze | PENDING | **Rater A/B, người giữ dữ liệu, Dot Business**: xác nhận hai rater; khóa first-pass chỉ có câu hỏi, scope, nguồn trước AI/peer reveal; log thời điểm, phiên bản, missingness và agreement theo coarse/fine/mode; adjudication riêng. Biên bản freeze + hash corpus/dataset/split và tập ordered IDs, scope sidecar độc lập được duyệt trước evidence, lý do loại trừ và audit không trùng tài liệu/split. Scope nhiều tài liệu chưa giải quyết: không chạy mục đó; khóa trước việc loại, không thay mẫu theo kết quả. |
| E3. Qrels, rubric, index | PENDING | **Custodian + Claude + Personal Dot**: chỉ chứng từ tổng hợp/hash của qrels đã adjudicate, rubric/version và answerability; mapping ID tài liệu/chunk/span ổn định qrels→index, không dùng rank FAISS làm ID. Snapshot index hash và build metadata (corpus, embedding, chunking, BM25/FAISS/hierarchy), nguồn tách biệt, kiểm tra tương thích/coverage; qrels chỉ cho scorer, không vào router/retriever. Answer graders độc lập với annotation corpus, khóa rubric và che arm. |
| E4. Model, loader và host không phí | PENDING | **Claude + Dot Business**: inventory local cho embedding/reranker/generator và verifier/judge nếu dùng; repo/source đáng tin, immutable revisions, tokenizer/config/file digests và checksum verification metadata; safetensors ưu tiên, không remote code/mirror không duyệt. Nếu buộc dùng .bin, áp đúng gate [#307](https://github.com/levuanh2/memvid_baocaototnghiep/pull/307) trong env eval cô lập (torch ≥2.10.0 theo policy, opt-in eval-only, kiểm provenance/checksum và loader); không hạ chuẩn hoặc đổi repo pin. Nộp host/runtime/topology, CPU/GPU/RAM/VRAM, OS/drivers, concurrency và xác nhận egress chặn mặc định, không production stores, tổng ngân sách **0 đồng**. |
| E5. Prompt/router/verification, seed, timeout và cache | PENDING | **Claude + Dot Business + Personal Dot**: config/lock có byte hash cho prompt, decoder, router/arm, authorization + mandatory preflight, optional verification, fallback/admission/publication; seed, thứ tự/block, repetitions, per-stage/query/worker timeout và caps (retrieval, token, retry/call, cả fallback), cancellation/stop rule. Pin cold và warm riêng, namespaces/epochs theo arm, warmup cố định, không dùng chung dữ liệu cache giữa các arm; không coi thiếu host/cap là mặc định ngầm. |
| E6. Metric/schema và publish (COR-03) | PENDING | **Dot Business research + Claude + Personal Dot**: review #327 đúng head và chứng minh fix hoặc cơ chế tương đương có trên exact run SHA. Pin `unique-credit-original-ranks-v2`, K/IDs/ties/empty-gold/denominator; fixture phân biệt với `occurrence-credit-v1` (chỉ replay). Manifest, scorer thực thi và cả hai aggregate phải đồng version; negative fixture chặn missing/unknown/mismatch trước promotion/SUCCESS; không sửa byte artifact lịch sử. |
| E7. Lock và lưu kết quả | PENDING | **Dot Business + Personal Dot**: protocol/plan digests ghi ngoài plan trước unseal, xác nhận đúng SHA và khóa liên arm; ký/ghi thời điểm, storage chỉ nhóm nghiên cứu (không repo public), retention/ACL và quy tắc public summary. Worker phải fail closed với lỗi integrity; không có khóa/evidence thì NOT_RUN. |
| E8. Blind confirmatory bằng Corpus v2 đã commit | FAIL | Corpus v2 từng công khai trong lịch sử; arm masking không làm split thành mù. **Nếu muốn confirmatory**, gate riêng **PENDING**: **custodian độc lập + Personal Dot** cần nguồn/câu hỏi mới, quyền truy cập hạn chế, exposure/access log, split digest, protocol và toàn bộ inputs/loại trừ khóa trước unseal có timestamp. Không phải điều kiện để gọi một candidate run đã được duyệt là *qualified evaluation*. |

## Phép so sánh đã đối chiếu với SPEC

- **RQ3 Fixed B ↔ Fixed D**: đối chứng retrieval-only theo cặp trên stratum tổng quan có scope độc lập đăng ký trước. Cùng ordered IDs, scope, index snapshot, qrels/mapping, K/evidence cap, timeout và metric; chỉ thay Hybrid B bằng hierarchy D. Không gọi generator. Hierarchy miss ở D giữ trong mẫu số; timeout/cancel/403/lỗi riêng, không biến thành miss. Không D→B trong phép chính; nếu có fallback, tách bảng/arm phụ, ghi cả route định chạy, route thực tế và lý do.
- **Adaptive ↔ Adaptive+Verification**: so **chính sách verification**, không quy tác động riêng cho verifier. Giữ auth, mandatory safety/preflight, provenance/publication safety, HITL và quota dùng chung. Muốn verifier-only, phải khóa protocol mới và chứng minh theo từng cặp trên exact target runtime: route thực tế, admission/thứ tự stage/stop, context/evidence theo thứ tự, fallback, generator revision/config và attempts tương đương. Fixture parity hoặc config giống nhau không đủ. Giữ toàn bộ cặp đủ điều kiện gồm abstain/skip/fail; B/D là phân tích phụ đăng ký trước, A là đối chứng âm (legacy đúng một lần, không thêm verifier), G chỉ là thiếu evidence sau đánh giá hợp lệ. Legacy A và Fixed B whole-system là baselines riêng; Adaptive so Fixed B không đại diện mọi static route.
- **Bốn lớp bằng chứng**: fixture kiểm cơ chế; dev proxy chỉ là agreement (80/135 so với 69/135 trên cùng subset, 95/150 là fallback diagnostic khác); candidate v2 chỉ đánh giá có điều kiện sau freeze, nêu khả năng tiếp xúc và không tune; xác nhận mù dùng mẫu mới và custody riêng. Review này không tạo nhãn/kết quả. Đăng ký outcome/missingness, effect và ngưỡng trước run; giữ cặp và cụm tài liệu (connected components khi đa nguồn), báo số cụm và CI 95% theo protocol (paired bootstrap ≥10.000, seed khóa). Cụm ít: diễn giải có điều kiện trong corpus; tách retrieval, correctness/support/citation, coverage/abstention, TTFC, p50/p95, failures và calls/tokens.

## Ba blocker ưu tiên

1. **Nhãn/scope chưa đủ để freeze (E2–E3).** Dot Business chốt B và người adjudicate; hai người chấm khóa first-pass source-first; custodian giao attestations/hash đã duyệt, không giao packet vào PR.
2. **Chưa có bộ run local an toàn, khớp harness (E1/E4/E5).** Claude kỹ thuật giao exact SHA + inventory checksum/loader + index/host + budgets/cache/timeout + parity/isolated-fixture receipts; Dot Business xác nhận đủ điều kiện 0 đồng và Personal Dot review.
3. **COR-03 và integrity khi publish (E6–E7).** Dot Business research/Claude khóa metric và nối #327 vào đúng run SHA hoặc đưa bằng chứng tương đương. Personal Dot đối chiếu manifest→scorer→aggregates, review promotion rule và plan lock. Không dùng CI tài liệu hoặc các pass fixture làm chứng cứ thực chạy.

## Bổ sung pre-flight · 2026-12-14 ICT

Đã refetch: integration vẫn `900b4a998ccdad4a7a496cd9d4ef29e70496162e`, #320/#321/#313/#326/#327 không đổi so với snapshot trên; [CI của bản đầu #328](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49222819594) thành công ở phạm vi tài liệu, không phải QA runtime. Các kiểm tra dưới đây tách **đã biết danh tính đề xuất** khỏi **đã có artifact hợp lệ trên máy chạy**.

| Kiểm tra bổ sung | Trạng thái và điều kiện |
| --- | --- |
| Pin đề xuất cho embedding/reranker | **PASS (metadata lịch sử, không phải readiness).** [Baseline-attempt](https://github.com/levuanh2/memvid_baocaototnghiep/blob/900b4a998ccdad4a7a496cd9d4ef29e70496162e/docs/research/modular-rag/round3/bench/baseline-attempt.json) ghi `BAAI/bge-m3@5617a9f61b028005a4858fdac845db406aefb181` và `BAAI/bge-reranker-v2-m3@953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`. Lần đó tải 0 bytes, chưa verify snapshot. **PENDING E4:** Claude cung cấp revision/manifest của snapshot local đã kiểm checksum/loader, embedding identity trùng index và generator pin bất biến (tag một mình không đủ). |
| Corpus/dataset | **PASS (metadata lịch sử).** [Corpus v2 status](https://github.com/levuanh2/memvid_baocaototnghiep/blob/900b4a998ccdad4a7a496cd9d4ef29e70496162e/docs/research/modular-rag/round3/DATASET-V2-STATUS.md) ghi corpus hash `7f286693bfe4c59390b7d4e4f76f8831cd8f691a2f406a549a2f417bc5a38942` và candidate package hash `ac08a207e73274330e624529f828d1b8c49dba1292105a48b7562378473ebe77`. **PENDING E2/E3:** custodian giao frozen dataset/split/scope/qrels và index manifest đã duyệt cho run; candidate package hash không thay thế chúng. Không mở rows để kiểm. |
| Cloud hiện tại làm target chạy benchmark | **FAIL (env quan sát, không phải mọi cloud).** Probe metadata local: Linux x86_64, Python 3.12.16, 9 CPU logic khả dụng theo affinity, ~9,7 GiB RAM tổng (~9,1 GiB available lúc kiểm), ~59,7 GiB disk trống; không thấy device NVIDIA hoặc binary Ollama, không thấy metadata torch/safetensors/FAISS trong interpreter hiện tại. Không import model/runtime, không probe network/local daemon, không đọc cache. **PENDING E4:** Claude chốt host/env cô lập khác hoặc environment đã cấp phép với RAM/disk dựa trên snapshots và workload, khóa Python/dependencies, pin local generator và chứng minh offline. Không suy ra RAM/disk đã đủ từ con số trên. |
| Evaluation isolation và runtime parity | **PENDING E1/E5:** [preflight hiện có](https://github.com/levuanh2/memvid_baocaototnghiep/blob/900b4a998ccdad4a7a496cd9d4ef29e70496162e/BE/evaluation/preflight.py) gắn với runtime; kiểm dataset có thể đọc rows, và một số đường kiểm model/provider có thể probe ngoài kiểm tra metadata. Không gọi trực tiếp trong đợt này. Claude/Personal Dot phải xác nhận OS/store isolation, adapter parity và typed cleanup trên exact target runtime bằng bằng chứng data-free thích hợp; #326 và fixture #313 không đóng gate đó. |
| Mục không áp dụng | **NOT APPLICABLE**, có lý do theo track: generator/decoder/TTFC sinh văn bản không áp dụng cho **B/D retrieval-only**, nhưng áp dụng cho whole-system; tải model và paid/production execution không thuộc pre-flight; custody mù không áp dụng cho **candidate qualified evaluation** đã khai báo đúng. Không dùng N/A để bỏ điều kiện thiếu, bỏ các cặp hierarchy miss, hoặc hạ mandatory safety. |

## Mini SPEC để chốt trước PR code (đề xuất, chưa thực hiện)

- **Task A:** bổ sung lớp readiness chỉ đọc, đề xuất `BE/evaluation/scripts/benchmark_readiness.py`; không tạo runner thứ hai hoặc sửa runner/aggregate/process isolation/metric engine. Tái dùng hợp đồng từ preflight hiện có, [verify_model_snapshot.py](https://github.com/levuanh2/memvid_baocaototnghiep/blob/900b4a998ccdad4a7a496cd9d4ef29e70496162e/BE/evaluation/scripts/verify_model_snapshot.py) và B6 nếu an toàn; không gọi hàm có thể đọc candidate rows, chạy loader hay dò provider. Chỉ đọc allowlisted metadata/attestations, local file digests được phép và host inventory; không ghi cache, không mở index payload/model bằng loader, không tải model hoặc in đường dẫn cá nhân/secrets.
- **Giao diện cần Dot Anh xác nhận:** các hash và phiên bản nào do manifest runner/B6 sở hữu; quyền đọc digest metadata không phải quyền dùng dataset; status readiness riêng với `RunStatus`. Kiểm tra nhận spec/target inventory; xuất JSON + Markdown có stable reason code, owner, expected/observed metadata an toàn và lệnh kiểm tra tái lập; thiếu điều kiện → `BLOCKED` / **BENCHMARK NOT RUN**. Nếu đủ chỉ là readiness, không tự run hoặc tuyên bố SUCCESS. JSON/Markdown cùng nguồn facts; mọi mismatch phải fail closed.
- **Acceptance:** synthetic manifests/fake FS và probes có thể inject: model thiếu/sai revision/sai hash, loader không an toàn, thiếu dataset/index/rating, sai scope/metric, RAM/disk thiếu, experiment hash mâu thuẫn, vi phạm offline. Một happy path synthetic; negative assertions không thấy file labels, không socket, không loader/runner. CI/review độc lập riêng cho PR code sau khi confirm ownership/schema.
- **Task B/C:** R7-01 đã có [source-first fixture song song](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#issuecomment-7688085736) và [audit corpus hiện hữu](https://github.com/levuanh2/memvid_baocaototnghiep/blob/900b4a998ccdad4a7a496cd9d4ef29e70496162e/BE/evaluation/scripts/audit_corpus_v2.py). Chỉ nhận phần còn thiếu khi Dot Business bàn giao rõ. Đề xuất kiểm schema/validator import bằng synthetic IDs và sidecars: pre-lock không chứa AI/peer, raw khóa trước reveal/adjudication, split tách; reject provenance/scope/offset/overlap không hợp lệ. Không đổi tooling đang có hoặc dùng packet thật.
- **Điểm tiếp tục:** Dot Business chốt ranh giới A và phần có thể bàn giao ở B/C; Dot Anh xác nhận manifest/metric contract; Personal Dot review đúng head #328. Sau đó bắt đầu PR code riêng `codex/dot-le-le/`, chỉ synthetic. Không chạy benchmark từ hồ sơ này.

## Bàn giao B/D retrieval-only · 2026-12-15 ICT

**PENDING E1/E5/E6/E7 cho riêng B/D.** Lần kiểm này: [integration `3d8e1b7ea7d2422350ac218ca1142865387badd6`](https://github.com/levuanh2/memvid_baocaototnghiep/commit/3d8e1b7ea7d2422350ac218ca1142865387badd6) chưa chứa [#327 `b8dde12ddf4495697b2fd51e4e1fad54081ed702`](https://github.com/levuanh2/memvid_baocaototnghiep/pull/327) (Ready, chưa merge); [#329 `66a1325a3e51efc8988a43bfbfe1ed5357e902af`](https://github.com/levuanh2/memvid_baocaototnghiep/pull/329) vẫn Draft. Đây là mốc đối chiếu, không phải run lock. [#332](https://github.com/levuanh2/memvid_baocaototnghiep/pull/332) và [#331](https://github.com/levuanh2/memvid_baocaototnghiep/pull/331) đã qua review trong phạm vi metadata và bộ ca giả; không chứng minh harness B/D hoặc nhãn thật.

- **Vướng ở đường thực thi và xuất báo cáo.** [Runner trên Draft #329](https://github.com/levuanh2/memvid_baocaototnghiep/blob/66a1325a3e51efc8988a43bfbfe1ed5357e902af/BE/evaluation/runner.py#L212-L236) ghi cả retrieval lẫn QA; [exporter chính thức trên cùng Draft](https://github.com/levuanh2/memvid_baocaototnghiep/blob/66a1325a3e51efc8988a43bfbfe1ed5357e902af/BE/evaluation/aggregate.py#L20-L63) chỉ nhận SUCCESS đủ hàng và hai tập query ID duy nhất, trùng nhau. Hai đường này chưa chứng minh được một lượt B/D không sinh câu trả lời. Không đệm QA giả cho đủ schema, không gọi generator để làm vừa exporter, không hạ kiểm tra của whole-system. Đây là kết luận về đường đã đọc, không phải khẳng định repo không có harness khác.
- **Claude:** chỉ ra entrypoint và cấu hình B/D trên exact SHA, kèm receipt synthetic/data-free được review: B và D dùng cùng cặp ID, scope/index/qrels mapping, K và budget; D hierarchy miss có mặt trong mẫu số, không rơi sang B; policy bắt buộc vẫn chạy; không gọi generator/verifier sinh văn bản, không dò provider sinh văn bản. Có ca dương và ca âm bắt chạy nhầm đường; timeout/lỗi tách khỏi miss.
- **Dot Anh:** chỉ ra đường xuất retrieval-only và schema theo track trên cùng SHA, kèm bằng chứng synthetic từ manifest đến kết quả: nhận retrieval-only hợp lệ không QA; từ chối thiếu/lặp ID, sai cặp, metric version thiếu/sai hoặc trạng thái không hoàn tất. QA thiếu ở whole-system vẫn phải bị loại. Digest `sources` của #329 là các bytes exporter đã đọc (có thể gồm run bị loại), không phải danh sách run được nhận hay bằng chứng freeze.
- **Dot Business + custodian + Personal Dot:** khóa phạm vi và ordered-pair digest độc lập; xác nhận các receipt cùng SHA, metric COR-03 đúng version, links export/permissions và nghiệm thu theo track trước khi xét mở gate. E2/E3 và E4 vẫn cần chứng từ riêng. Không chạy benchmark từ bàn giao này.

## Mẫu manifest trống (YAML · worksheet, không phải input trực tiếp của runner)

`null` = chưa điền/chưa xác nhận. Paths bên dưới là **quy ước dự kiến**, không phải artifact đã tạo. Chuyển sang schema runner/plan theo exact SHA và ghi digest của bytes đã ký, không tự suy từ output cần xác minh.

```yaml
study: StudyMap-R7-02
benchmark_status: "BENCHMARK NOT RUN"
run_id: null
study_id: null
identity:
  code_git_sha: null
  git_tree_sha: null
  clean_checkout_attestation: null
  adapter_and_harness_sha256: null
  dependencies_and_runtime_image_sha256: null
  protocol_version: null
  protocol_manifest_sha256: null
  reviewed_plan_sha256_external: null
  shared_identity_sha256: null
  freeze_utc_approvers_and_evidence: null
data:
  track_and_split: null
  corpus_manifest_sha256: null
  dataset_and_split_manifest_sha256: null
  evaluation_set_manifest_sha256: null
  ordered_ids_and_overview_stratum_sha256: null
  scope_sidecar_sha256_and_provenance: null
  exclusions_overlap_exposure_and_custody: null
  blind_pre_unseal_record_if_applicable: null
  rater_attestations_and_adjudication: null
  qrels_sha256_version_and_id_mapping: null
  answerability_rubric_judge_revision_and_masking: null
index:
  index_snapshot_manifest_sha256: null
  read_only_local_locator_and_build_config_sha256: null
  shared_snapshot_component_hashes: null
models:
  embedding_id_revision_and_hash_manifest: null
  reranker_id_revision_and_hash_manifest: null
  generator_id_revision_and_hash_manifest: null
  verifier_and_judge_id_revision_and_hash_manifest: null
  tokenizer_config_decoding_sha256: null
  trusted_source_checksum_and_safe_loader_attestation: null
policy:
  arm_configs_and_prompts_sha256: null
  router_version_and_config_sha256: null
  scope_auth_mandatory_safety_hitl_quota_sha256: null
  optional_verification_and_publication_sha256: null
  retrieval_only_fallback_disabled_proof: null
  retrieval_only_entrypoint_and_no_generation_receipt: null
  actual_route_fallback_and_target_parity_contract: null
metrics:
  retrieval_metric_version_and_cor03_exact_sha_evidence: null
  cutoff_rank_ties_empty_gold_and_denominator: null
  promotion_and_export_integrity_evidence: null
  retrieval_only_export_schema_and_pair_validation_receipt: null
  paired_cluster_ci_effect_guardrails_and_missing_policy: null
runtime:
  seeds_run_order_repetitions_and_concurrency: null
  cpu_gpu_ram_vram_os_drivers_and_topology: null
  authorized_cost_cap_vnd_and_egress_attestation: null
  wallclock_stage_query_worker_timeouts_and_teardown: null
  token_call_retry_retrieval_and_fallback_limits: null
cache:
  cold_policy_and_empty_namespace_attestation: null
  warm_policy_warmup_order_reset_and_per_arm_namespace: null
  cache_epoch_eligibility_and_hit_provenance: null
artifacts:
  protocol_plan_registry_dir: "reports/evaluation/round7/<study_id>/"
  per_run_dir: "reports/evaluation/runs/<run_id>/"
  paired_summary_path: "reports/evaluation/round7/<study_id>/paired_summary.json"
  restricted_storage_acl_retention_and_public_summary_policy: null
  expected_files_hashes_and_terminal_status: null
```

Mỗi run cần manifest, run status/reason/counts, retrieval/timing và per-query/error evidence theo ACL; QA bắt buộc cho whole-system, không áp dụng cho B/D retrieval-only; official aggregates chỉ khi **SUCCESS** hợp lệ, đủ records, đúng lock và version. Không promote PARTIAL/INVALID/FAILED/NOT_RUN, không dùng legacy replay làm kết quả mới. Gói này chỉ đề nghị Personal Dot review tài liệu trên exact head.

**BENCHMARK NOT RUN. Production NO-GO.**

## Worksheet truy vết số liệu Word · Bảng E.2–E.3

**PENDING E6/E7 · BENCHMARK NOT RUN.** Đây là checklist metadata để đối chiếu sau một lượt chạy hợp lệ, không phải schema, kết quả hay quyền chạy. Dùng [Master protocol §2–5](https://github.com/levuanh2/memvid_baocaototnghiep/blob/faa01e7a420ac1d23e945a4723cd63f89b14cdfd/docs/research/modular-rag/master/RESEARCH-PROTOCOL.md#L17-L73). Mỗi ô cần ghi `bảng/hàng/cột | track, contrast, split/stratum | run ID từng arm | artifact ref + SHA-256 + trường | metric/version/K/đơn vị | mẫu số | giá trị hoặc — + reason | review ref`. Các mã dưới đây chỉ dùng cho worksheet, không thay `RunStatus`.

| Gate | Bằng chứng cần đối chiếu | Nếu không đạt |
|---|---|---|
| 1. Hai run được nhận | Link đến hai manifest đã khóa **và** receipt chấp nhận trên đúng track: run ID, `SUCCESS`, exact code SHA/tree/config, protocol, lock corpus/split/scope/qrels/mapping/index, scorer và SHA-256 từng artifact đã nhận; đối chiếu n dự kiến/hoàn tất/lỗi. Cấu hình chung khớp, sai khác chỉ theo contrast đã đăng ký. `sources` của exporter, CI hoặc file tồn tại không chứng minh run được nhận. | `NO_ACCEPTED_RUN` hoặc `LOCK_MISMATCH` |
| 2. Cặp và cụm | Người giữ dữ liệu xác nhận số và digest tập đủ điều kiện/đã thử; ghép scored-query ID **1:1** theo tập đã khóa, kiểm duy nhất/đủ ở cả hai arm, không âm thầm lấy giao. So digest chuẩn hóa của ID sau join với lock (ghi encoding/serialization/sort theo cùng quy ước); giữ ordered digest của manifest riêng, không bác báo cáo chỉ vì đảo thứ tự hàng. Khóa digest mapping ID→cụm theo nguồn; câu đa tài liệu nối nguồn thành connected components, cùng mapping cho hai arm. Ghi n đủ điều kiện/đã thử/hoàn tất/được chấm/ghép/thiếu, excluded theo reason, n cụm nguồn và n thành phần liên thông. | `PAIR_MISMATCH` hoặc `CLUSTER_MISMATCH`; không bỏ hàng để cứu so sánh |
| 3. Kết quả và review | Link + SHA-256 của `paired_summary.json` đã review, liên kết ngược đúng hai accepted run, lock cặp/cụm, các artifact điểm và phiên bản metric/K quan sát. Ghi rõ chiều hiệu ứng (D−B hoặc Adaptive+Verification−Adaptive), giá trị từng arm, chênh lệch theo cặp và CI 95% (bootstrap ≥10.000 lượt, seed khóa, block theo cụm nếu đủ); nếu ít cụm, chỉ báo query-level có điều kiện trong corpus nếu protocol cho phép, nêu rõ giới hạn. Không ghép CI từng arm hoặc zip theo thứ tự. | `METRIC_MISMATCH`, `SUMMARY_UNREVIEWED` hoặc `UNCERTAINTY_NOT_SUPPORTED` cho ô bất định |
| 4. Điền đúng ô | Đối chiếu hàng dưới đây rồi check lại đúng nhãn cột, đơn vị và mẫu số. Chỉ công bố aggregate được duyệt; không đưa ID thật, nội dung câu/nhãn hoặc link riêng vào repo/public report. | `TRACK_MISMATCH` hoặc `NOT_MEASURED` |

| Ô cần điền | Nguồn và mẫu số |
|---|---|
| **E.2 Truy xuất / E.3 Precision@K, Recall@K, MRR, nDCG@K** | Paired retrieval summary cho **Fixed B vs Fixed D**, cùng stratum tổng quan, metric `unique-credit-original-ranks-v2`, cutoff áp dụng cả MRR, nDCG nhị phân theo v2. Macro trên cặp có gold hợp lệ; giữ hierarchy miss như miss được chấm, không gộp D→B fallback, timeout/lỗi không được coi như miss. Ghi coverage và số bị loại riêng. E.3 ba cột đề xuất (véc-tơ, hybrid, modular) **không** tự ánh xạ sang các arm R7; chỉ ghi số trong bảng/nhãn đúng contrast đã đăng ký. |
| **E.2 Câu trả lời/trích dẫn / E.3 Faithfulness, Answer Relevance, Citation Accuracy** | Summary/receipt chấm QA riêng, ví dụ contrast policy Adaptive+Verification vs Adaptive; ghi rubric/version, số cặp đủ điều kiện, số câu thực trả lời, claim/citation đủ điều kiện, coverage/abstain/fail theo mẫu số đã khóa. Không dùng B/D để điền QA; không suy ra tác động riêng của verifier nếu thiếu parity. |
| **E.2 Hiệu năng / E.3 Latency P50/P95, lỗi/timeout, số mẫu hợp lệ** | Timing artifact đã duyệt trên đúng run/tác vụ, tách cold/warm, tải đồng thời, lặp và đơn vị ms. Ghi n đo latency, n lỗi/timeout trên tổng attempts, n hợp lệ và exclusions. Không trộn end-to-end với retrieval-only, không tính lần không có kết quả là 0 ms. |
| **E.2 Câu hỏi sinh ra, chấm bài, gợi ý ôn tập** | Đánh giá riêng có rubric và mẫu số lần lượt theo câu sinh, câu chấm (MAE cùng thang cho tự luận; khớp đáp án cho câu khách quan), mục ôn. Nếu chưa có receipt đúng tác vụ, để **— / chưa thực hiện**. |

**Ví dụ giả, chỉ minh họa, không ghi vào Word.** Hai run giả `F-B` và `F-D` có receipt giả chấp nhận cùng lock; B gửi `[q1,q2,q3]`, D gửi `[q3,q1,q2]`. Digest canonical cả hai là `H([q1,q2,q3])`, với `H` là SHA-256 trên serialization đã khóa. q1 nối S1–S2, q2 thuộc S2, q3 thuộc S3; mapping khóa là `H({q1:C12,q2:C12,q3:C3})`: 3 cặp, 3 nguồn, 2 thành phần. Giả định summary và review cùng trỏ đúng SHA-256 của hai manifest/mapping; v2, K=5, n=3 scored pairs, n thiếu=0. Khi đó worksheet định tuyến riêng ô Recall@5 B/D đến trường tương ứng của summary, không điền cột Modular của biểu mẫu cũ, không suy rộng CI từ 2 cụm.

**Ví dụ giả bị chặn.** Đổi D thành `[q3,q1,q4]`: vẫn 3 hàng nhưng canonical digest lệch. Hoặc giữ ID cũ mà D tách q1 khỏi q2: cluster lock lệch. Ghi `PAIR_MISMATCH` hoặc `CLUSTER_MISMATCH`; các ô liên quan là **— / chưa thực hiện**, không phải 0. Điểm 0 chỉ là quan sát hợp lệ nếu đúng metric và có run/receipt (ví dụ miss thật trong mẫu số); không thay cho dữ liệu thiếu.

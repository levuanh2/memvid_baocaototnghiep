# HITL independent matrix

`test_hitl_gate_matrix`: 5 đường × approve/edit/reject = 15 trường hợp trên compiled graph. Đường: hybrid, memory hit, injected answer-cache hit, empty retrieval, memory miss → hybrid fallback. HITL OFF có một control kết thúc không pending review.

Trước resume: `pending_review` phải khác None, answer cache write dict còn rỗng. Sau resume: hết pending; edit hiển thị `human edit`; reject đặt `cache_write_allowed=False` và không ghi cache. Fixture network-denial bảo đảm không gọi provider thật.

Injected answer-cache callback là graph seam dùng chung cho L1/L2; **không** ghi thành hai end-to-end test độc lập. Memory fallback trong test là callback trả None, không phải timeout. Không mặc định suy coverage cho retrieval cache hoặc single-flight.

| Path | Approve/edit/reject | Resume identity / revoked scope | Restart / duplicate / cancel |
|---|---|---|---|
| Hybrid | Đã chạy | Chưa chạy độc lập trên gate Round 3 | Chưa chạy |
| Memory Tree | Đã chạy | Chưa chạy | Chưa chạy |
| Answer cache graph seam | Đã chạy | Chưa tách L1 và L2 thật | Chưa chạy |
| Empty / memory miss | Đã chạy | Chưa chạy | Chưa chạy |
| Retrieval cache | Chưa chạy | Chưa chạy | Chưa chạy |
| Single-flight | Chưa chạy mới | Chưa chạy | Chưa chạy |

PR #299 thêm resume scope recheck; review không suy một check trước worker là atomic với ownership change sau check. Cần event-scheduled revoke giữa recheck và publish, cùng duplicate resume và restart synthetic checkpoint. Evaluation không được auto-approve: hành vi này đã được PR4 baseline tests kiểm tra.

Không bật HITL production; output draft trong graph/checkpoint không đồng nghĩa response cuối đã được endpoint publish. Các test này kiểm tra graph checkpoint và cache writes, không thay thế HTTP boundary tests.

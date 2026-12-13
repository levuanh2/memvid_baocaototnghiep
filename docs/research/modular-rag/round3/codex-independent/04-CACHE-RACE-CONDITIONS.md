# Concurrency / cache race conditions

Mọi schedule mới dùng Events/Future, không dựa vào random load hay sleep để sắp thứ tự. Mọi worker đều được release trong finally và chờ kết thúc; timeout của Event là watchdog chống deadlock.

| ID | Forced order | Kết quả |
|---|---|---|
| L1-FENCE | key captured → invalidate_query_caches → worker set_cached | PASS: key cũ không xuất hiện |
| CACHE-RACE-01 | semantic_store vào embedding → invalidate_all → embedding được release → store | Strict XFAIL: cache hit trả old answer với generation mới |
| CACHE-RACE-02 | key mang v0 → runtime index v1 → semantic_store → lookup v1 | Strict XFAIL: store dùng index_version hiện hành thay vì reject old key |
| TIMEOUT-LIFETIME | provider chờ Event → caller timeout → kiểm tra chưa completed → release provider | PASS: caller đã timeout nhưng provider vẫn hoàn tất sau đó |
| SNAPSHOT | query capture v1 → publisher đổi v2 → query release | PASS trên oracle snapshot bất biến, chưa phải production atomic rebuild |

CACHE-RACE-01/02 dùng `FakeRedis` của repository; không Redis server, không quyền live. Soft delete có thể không đổi index.json nên generation/epoch cần nằm trong cả key và atomic write guard. Không đủ nếu chỉ check trước embedding rồi ghi Redis sau khi thả lock.

Khuyến nghị acceptance cho implementation Claude: epoch shared; write CAS/Lua so epoch check và set cùng một operation; epoch thay đổi không bị invalidate_all xóa; re-check quyền trước response publication; retrieval cache cũng mang snapshot/permission epoch. Đây là yêu cầu, không phải implementation trong PR QA.

Chưa chạy: real Redis multiworker, query deletion → response publication, scope revocation giữa lookup và return, rebuild thật, late reranker ghi state, usage reservation giải phóng khi provider còn chạy, memory timeout path toàn bộ, deadlock nhiều worker. Test timeout hiện chỉ chứng minh lifetime của `run_with_timeout`; không nói HTTP request đã cancel. Giữ nguyên giới hạn production Redis OFF.

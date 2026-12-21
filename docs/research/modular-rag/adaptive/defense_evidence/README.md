# Minh chứng Adaptive E2/E3 · chỉ mục

| Mục | Nguồn trên Git | Ghi chú |
|---|---|---|
| Số liệu ba cấu hình | [adaptive_benchmark.csv](https://github.com/levuanh2/memvid_baocaototnghiep/blob/f58af23e5ca6e10191238450a29c89df755bc587/tools/studymap_ai150/adaptive-e2e3-v1/adaptive_benchmark.csv), [JSON](https://github.com/levuanh2/memvid_baocaototnghiep/blob/f58af23e5ca6e10191238450a29c89df755bc587/tools/studymap_ai150/adaptive-e2e3-v1/adaptive_benchmark.json), [manifest](https://github.com/levuanh2/memvid_baocaototnghiep/blob/f58af23e5ca6e10191238450a29c89df755bc587/tools/studymap_ai150/adaptive-e2e3-v1/benchmark_manifest.json), [runner](https://github.com/levuanh2/memvid_baocaototnghiep/blob/f58af23e5ca6e10191238450a29c89df755bc587/tools/studymap_ai150/adaptive-e2e3-v1/adaptive_run.py) | Commit `f58af23e5ca6e10191238450a29c89df755bc587` trên #349. Thăm dò, nhãn AI |
| Router và trace | [#357](https://github.com/levuanh2/memvid_baocaototnghiep/pull/357), [thiết kế](../ADAPTIVE-E2E3.md) | Cờ tắt mặc định |
| Test tích hợp ADP-02 | [#358](https://github.com/levuanh2/memvid_baocaototnghiep/pull/358) (đã gộp vào #357) | 5 ca, CI của #357 |
| Bằng chứng graph với provider giả | [#359](https://github.com/levuanh2/memvid_baocaototnghiep/pull/359) | Không phải ảnh giao diện sản phẩm |
| Tóm tắt PPT | [ppt_summary_vi.md](../ppt_summary_vi.md) | |
| 05 kiến trúc | [05_ADAPTIVE_ARCHITECTURE.svg](05_ADAPTIVE_ARCHITECTURE.svg) | |
| 01–04 ảnh giao diện thật | Chưa chụp | Cần stack local có model miễn phí |
| 06–08 biểu đồ, báo cáo | [06](https://github.com/levuanh2/memvid_baocaototnghiep/blob/3dd21811db54a3171fb15376395c340fda7f3eef/tools/studymap_ai150/adaptive-e2e3-v1/06_recall.svg), [07](https://github.com/levuanh2/memvid_baocaototnghiep/blob/3dd21811db54a3171fb15376395c340fda7f3eef/tools/studymap_ai150/adaptive-e2e3-v1/07_latency.svg), [08](https://github.com/levuanh2/memvid_baocaototnghiep/blob/3dd21811db54a3171fb15376395c340fda7f3eef/tools/studymap_ai150/adaptive-e2e3-v1/08_routing.svg), [adaptive_report_vi.md](https://github.com/levuanh2/memvid_baocaototnghiep/blob/3dd21811db54a3171fb15376395c340fda7f3eef/tools/studymap_ai150/adaptive-e2e3-v1/adaptive_report_vi.md) | DOT Le Le (ADP-04). Chú thích 07/08 cần theo đính chính |
| Đính chính thời gian | [LATENCY-ERRATUM-v1.md](https://github.com/levuanh2/memvid_baocaototnghiep/blob/3dd21811db54a3171fb15376395c340fda7f3eef/tools/studymap_ai150/adaptive-e2e3-v1/LATENCY-ERRATUM-v1.md) | Cách đọc p50/p95 và số truy vấn qua rerank |
| Review độc lập | [ADP-06](https://github.com/levuanh2/memvid_baocaototnghiep/pull/349#pullrequestreview-6436679598), [đính chính](https://github.com/levuanh2/memvid_baocaototnghiep/pull/349#pullrequestreview-6437010322) | Personal Dot, review tĩnh, không chạy lại model |

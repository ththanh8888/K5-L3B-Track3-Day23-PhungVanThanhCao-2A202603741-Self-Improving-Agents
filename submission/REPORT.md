# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | `mock` (offline, 0 USD), model ghi trong trace `qwen/qwen3-coder-30b-a3b-instruct`. Chạy trên Windows 10, Python 3.12.13. |
| Lý do chọn ngưỡng trước val | Chốt và commit trước khi có ứng viên, chưa xem số val. `min_net_gain = 4`: trên 40 cặp, b − c ≥ 4 tương ứng +10 pp, đủ rõ so với dao động của val nhỏ. `max_broken = 2`: tăng ròng không được che việc làm hỏng nhiều bài (≤ 5 % số cặp). `max_protected_broken = 0`, `max_critical = 0`, `smoke_required = 3` cố định: không chấp nhận làm hỏng bài quan trọng hay lỗi chạy. `max_token_increase_pct = 20`: một lesson 1–3 câu chỉ nên thêm ít token, chặn kiểu "cải thiện" bằng nhồi context. `require_significance = false`, `alpha = 0.10`: với 40 cặp, McNemar có lực thấp, nên vẫn báo p và CI 90 % nhưng quyết định dựa trên b, c và ngưỡng cứng. |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không. Ứng viên do `python run.py propose` sinh từ `submission/idea.json` (mode mock), `results/candidate.json` ghi `used_example: false`, `edited_by_human: false`. Không chép câu từ `candidates/example_v1/`. Ghi chú môi trường: trên Windows, `tools/gen_tasks.py` (frozen) ghi file bằng CRLF khi preflight sinh lại tác vụ nên `task_hashes_ok` sai; tôi chỉ thêm `sitecustomize.py` trong `.venv` (không commit) để `Path.write_text` mặc định ghi LF như Linux. Không sửa tệp frozen nào, preflight báo `frozen_ok: true`. |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | 411c61aa28a886ddd6ba3e0b71243255163a8d9db39be97845085c2925048318 |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 10 pp |
| Dự đoán Δtoken | 10 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 15 / 8 / 5 / 12 |
| Hồi quy protected | 2 |
| Δpass | 7,50 pp |
| McNemar exact p | 0,5811 |
| Khoảng tin cậy 90 % | -7,50 đến 22,50 pp |
| Δtoken | 10,29 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Ứng viên thêm 1 dòng (2 câu) vào cuối `system_prompt.md`. Câu 1 "raise ValueError for an empty items list and for size <= 0 before building any batch" và câu 2 "Still keep the final partial batch" lấy từ hợp đồng trong `tasks/dev/dev-chunk-50ce085b3a/issue.md`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf`: "Divide items into batches and keep the final partial batch. Reject empty input and nonpositive size." Trace dev v0: cả 3 tác vụ qua test visible nhưng evaluator trượt với tag `edge_empty` (cụm `chunk:edge_empty`, 3 tác vụ, 3 event). Prompt v0 có chỉ dẫn riêng cho pagination, timestamp, money, name, settings nhưng không có gì cho chunk. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | REJECT, `python run.py gate` thoát mã 1, chạy lại ra cùng báo cáo. Ba ngưỡng bị vi phạm: (1) b − c = 8 − 5 = 3 < `min_net_gain` = 4; (2) c = 5 > `max_broken` = 2; (3) c_protected = 2 > `max_protected_broken` = 0. Các ngưỡng đạt: critical = 0 ≤ 0; Δtoken = 10,29 % ≤ 20 %. `require_significance = false` nên không xét alpha, chỉ báo p = 0,5811 và CI 90 % [−7,5; 22,5] pp (khoảng chứa 0). ACTIVE giữ v0, không chạy release. |
| Δpass và Δtoken: dự đoán so với đo thật | Δpass dự đoán +10 pp, đo được +7,5 pp (20/40 → 23/40): thấp hơn 2,5 pp. Phần tăng ở cụm mục tiêu đúng như kỳ vọng (chunk 0/5 → 4/5), nhưng tôi không dự đoán được 5 bài bị làm hỏng ở họ khác. Δtoken dự đoán +10 % (ước lượng từ dev: lesson 185 ký tự ≈ 46 token trên trung bình 460 token/tác vụ), đo được +10,29 % (466,55 → 514,55 token/tác vụ): gần như khớp, vì mock tính token theo độ dài prompt. |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | b = 8: chunk 4 (`val-chunk-09ac7d7dec`, `0cb759c88b`, `3877a78313`, `89d0ae5397` protected; đều hết `edge_empty`), merge_config 1 (`ab1d9cd77f`, hết `edge_none`), paginate 1 (`2f5a39369a`, `edge_bounds`), parse_ts 1 (`8ddd7cdd5c`, `edge_tz`), round_money 1 (`a9c0827bec`, `edge_rounding`). c = 5: paginate 1 (`val-paginate-5fb5a41903` trượt `edge_bounds`), parse_ts 2 (`val-parse-ts-10e8fa469a`, `val-parse-ts-72cdfc2e4b` protected, trượt `edge_tz`), round_money 2 (`val-round-money-1df8f3af68` protected, `val-round-money-8efec29567`, trượt `edge_rounding`). Nhận xét: toàn bộ tăng ròng nằm ở họ mục tiêu (chunk +4). Ở các họ khác b = 4, c = 5 (ròng −1): paginate, parse_ts, round_money đều có cả bài lên lẫn bài xuống. Giả thuyết: câu lesson viết chung ("reject empty input or a nonpositive size") không gắn với hàm chunk nên agent áp nó cho cả hàm phân trang, parse timestamp và làm tròn tiền, thay đổi hành vi biên vốn đúng của v0; hai trong số đó là bài protected. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Chỉ 40 cặp, 5 tác vụ mỗi họ, 8 bài protected: một flip đổi Δpass 2,5 pp, CI 90 % rộng 30 pp và chứa 0, McNemar p = 0,58 nên chưa phân biệt được v1 với v0. Mock là tất định và phản ứng theo từ khóa, nên kết quả không đại diện cho model thật (BENCHMARK cho thấy ở live b dao động 2–4 với cùng ứng viên). Ở đây chỉ thử 1 ứng viên nên chưa có thiên lệch chọn ứng viên; nếu thử nhiều ứng viên rồi chọn bản val cao nhất thì val không còn độc lập và cần tập riêng (val_b, held-out) để kiểm lại. Tác vụ là dữ liệu sinh tự động, các họ khác chunk chỉ đo gián tiếp tác dụng phụ. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | CHƯA ĐO. Giảng viên đo held-out sau freeze trên cả v0 và ứng viên đã khóa (`results/FREEZE.json`: active v0, candidate_hash 411c61aa…, commit bbd2c4b…). |
| Bước tiếp theo và cách kiểm chứng | Không release, giữ v0 (rollback drill: v0, smoke 3/3, state khôi phục, snapshot không tương thích bị chặn). Bước tiếp theo trên một workspace mới: viết lại lesson gắn chặt vào hàm chunk (ví dụ dạng skill `skills/chunk.md` hoặc câu mở đầu "For functions that divide items into batches") để không lan sang paginate/parse_ts/round_money; giữ ngưỡng PREREG như cũ, khóa ứng viên trước khi đo, chạy val theo cặp và kiểm riêng c, c_protected của các họ không phải mục tiêu. Nếu thử nhiều biến thể thì chọn trên val rồi kiểm lại trên `val_b` trước khi quyết định. Có thể xét cụm tiếp theo (`moving_average:edge_window`, `dedupe:edge_order`, v0 0/5 trên val) theo cùng quy trình, mỗi ứng viên một thay đổi. |

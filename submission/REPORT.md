# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | `mock` (offline, 0 USD), model ghi trong trace `qwen/qwen3-coder-30b-a3b-instruct`. Chạy trên Windows 10, Python 3.12.13. |
| Lý do chọn ngưỡng trước val | Chốt và commit trước khi có ứng viên, chưa xem số val. `min_net_gain = 4`: trên 40 cặp, b − c ≥ 4 tương ứng +10 pp, đủ rõ so với dao động của val nhỏ. `max_broken = 2`: tăng ròng không được che việc làm hỏng nhiều bài (≤ 5 % số cặp). `max_protected_broken = 0`, `max_critical = 0`, `smoke_required = 3` cố định: không chấp nhận làm hỏng bài quan trọng hay lỗi chạy. `max_token_increase_pct = 20`: một lesson 1–3 câu chỉ nên thêm ít token, chặn kiểu "cải thiện" bằng nhồi context. `require_significance = false`, `alpha = 0.10`: với 40 cặp, McNemar có lực thấp, nên vẫn báo p và CI 90 % nhưng quyết định dựa trên b, c và ngưỡng cứng. |
| Có dùng ứng viên mẫu hoặc sửa tay không | _(điền)_ |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Cấu hình khóa, ứng viên và cụm dev | _(điền)_ |
| Dự đoán, bảng ghép cặp và thống kê | _(điền)_ |
| Token, quyết định và rollback | _(điền)_ |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | _(điền)_ |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | _(điền)_ |
| Δpass và Δtoken: dự đoán so với đo thật | _(điền)_ |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | _(điền)_ |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | _(điền)_ |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | _(điền)_ |
| Bước tiếp theo và cách kiểm chứng | _(điền)_ |

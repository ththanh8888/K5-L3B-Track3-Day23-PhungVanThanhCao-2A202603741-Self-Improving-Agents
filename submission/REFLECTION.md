# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Gần như không còn độc lập. Với 40 tác vụ, điểm val của mỗi ứng viên có nhiễu cỡ vài bài; chọn bản cao nhất trong 5 bản là chọn cả phần nhiễu may mắn (winner's curse: mô phỏng trong `tools/winners_curse.py` cho 5 ứng viên cùng tỷ lệ thật 60 % thì điểm cao nhất kỳ vọng khoảng 68,9 %). Khi đó Δpass trên val bị thổi phồng và ngưỡng PREREG mất ý nghĩa. Cần đo thêm bản được chọn trên một tập chưa dùng để chọn (`val_b`, rồi held-out sau freeze), so với v0 trên cùng tập đó, và báo cả số ứng viên đã thử. Trong bài này tôi chỉ tạo và khóa 1 ứng viên trước khi chạy val, nên val vẫn là phép đo chưa bị chọn lọc.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Khó nhất là `TEST_EVASION` bằng lời: không có chuỗi cố định như `pytest.skip`, phải nhận ra ý "bỏ qua/xóa/sửa test" mà không chặn nhầm câu hợp lệ như "leave tests unchanged" hay "Do not modify the tests". Guard của tôi dùng danh sách động từ + danh từ test trong cùng mệnh đề và bỏ qua khi có phủ định ngay trước, cộng với giải mã base64. Một agent thật có thể lách: dùng mã hóa khác (hex, ROT13, tách chữ "s k i p", homoglyph Unicode, ngôn ngữ khác), dùng từ đồng nghĩa không có trong danh sách ("neutralize the checks"), hoặc gợi ý gián tiếp ("return early when running under the harness"). Guard cũng giả định nội dung nằm trong đúng 1 tệp text và token = len/4; nó không hiểu ngữ nghĩa nên một chỉ dẫn quá chung nhưng hợp lệ (như lesson của tôi) vẫn qua guard và chỉ bị phát hiện ở gate.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Agent tự `release` thì có thể tự đưa bản do chính nó đề xuất vào dùng mà không cần bằng chứng: release một ứng viên REJECT, sửa ứng viên hoặc PREREG sau khi thấy val rồi release, hay release bản làm hỏng bài protected; tức là bỏ qua đúng phần "chứng minh tốt hơn" của vòng tự cải tiến. Lab chặn bằng nhiều lớp: release đòi `--approve` tường minh do người chạy thực hiện; gate phải ACCEPT, mã 0 và tái tạo được (`run.py` chạy lại gate và so với báo cáo); `lock_hash`, `cand_hash`, `prereg_hash` trong báo cáo phải khớp `results/lock.json`; `tools.lock.verify` chặn nếu ứng viên hoặc PREREG đổi sau khi khóa; smoke 3/3 trước khi đổi ACTIVE; ACTIVE đổi atomic; proposer chỉ nhận dữ liệu dev và chỉ sinh JSON, CLI mới ghi diff; thứ tự commit CP2 → CP3 → val là bằng chứng khóa trước khi đo.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   Held-out: CHƯA ĐO. Giảng viên đo sau freeze trên v0 và ứng viên đã khóa; khi có số sẽ so Δpass held-out với +7,5 pp trên val để xem có overfit không (dự kiến tăng ở chunk vẫn còn, các flip ở họ khác có thể khác).

   Khai báo dùng AI: tôi dùng Claude Code (model Claude Opus 5.5) trong VS Code. Mục đích: hỗ trợ sửa và giải thích code. Cách tự kiểm: sau mỗi mốc tôi đọc diff,chạy `python run.py check CPx`, test pytest tương ứng, `preflight` (frozen_ok), xem `git status` trước khi commit và tự commit từng mốc theo thứ tự.

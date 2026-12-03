# SmartMarket AI — Hướng dẫn dùng thử (cho giám khảo)

> Bản demo chạy trên **một ngày mô phỏng** (Thứ Năm 10/12/2026). Mọi quán, người mua, số liệu đều **giả lập**. Giờ trong demo là **giờ mô phỏng**, không trôi theo giờ thật: bạn bấm "Sang giai đoạn tiếp" để đi tới.

## 1. Bắt đầu (30 giây)
1. Mở trang demo → bấm **"Trải nghiệm ngay"** (hoặc "Phiên với seed ngẫu nhiên" để thử một ngày khác).
2. Bạn đóng **hai vai**, đổi bằng nút trên đầu trang:
   - **Quán:** M01 · Cơm Tấm Cô Ba (giả lập).
   - **Người mua:** Minh · sinh viên (giả lập).
3. 7 quán và ~40 người mua khác là **tác nhân mô phỏng**, tự đặt món, tự đến lấy, tự đăng giờ vàng.
4. **Thanh đồng hồ** luôn hiển thị giai đoạn, giờ mô phỏng, nút **"Sang giai đoạn tiếp"**, nút **tua nhanh** và **đặt lại phiên**.

## 2. Một ngày trong 9 giai đoạn

| Giai đoạn | Giờ mô phỏng | Bạn thử gì | AI làm gì |
|---|---|---|---|
| **P0** Tối hôm trước | T−1 18:00 | *Người mua:* gõ "Tuần này ăn trưa khoảng 35k một bữa, không cay, đừng lặp món" → xem gói 5 ngày kèm lý do → xác nhận. *Quán:* cập nhật tồn bằng câu nói ("gạo còn 8 ký, sườn 1,2 ký"), sửa giá món | Hiểu câu nói (Gemini, có dự phòng theo luật), tìm món (E5), lập gói (CP-SAT) |
| **P1** Khóa đặt trước | T−1 19:00 | *Quán:* hộp thoại **nhu cầu nguyên liệu** → chọn α, "Xác nhận và tham gia gom đơn" hoặc "Tự mua riêng" | Dự báo nhu cầu (CatBoost) + 200 kịch bản → nhu cầu nguyên liệu tối thiểu/đề xuất |
| **P2** Chốt gom đơn | T−1 20:00 | *Quán:* xem **kết quả gom đơn và tiền tiết kiệm**. *Người mua:* đặt trong ngày | Tối ưu gom đơn (MILP), không quán nào trả nhiều hơn mua riêng |
| **P3** Nhận hàng | T 06:00 | Xem lô nguyên liệu vừa nhận | Tạo lô theo hạn dùng (FEFO) |
| **P4** Kế hoạch nấu | T 10:00 | *Quán:* hộp thoại **kế hoạch nấu hai mẻ** (10:00 và 16:00) → duyệt hoặc sửa trong giới hạn | Tối ưu số suất mỗi mẻ theo kịch bản nhu cầu |
| **P5** Giờ trưa | T 12:00 | *Quán:* nhập **mã lấy món** của Minh (xem ở "Đơn của tôi") | Mô phỏng khách 10:00–12:00 |
| **P6** Kiểm kho | T 16:00 | *Quán:* báo số suất bằng câu nói ("sườn còn 6, bì chả 3") → xem **đề xuất giờ vàng** (số suất, giá 80/70/60%) → tick an toàn thực phẩm → đăng / không mở | Bỏ phần mẻ trưa hết hạn giữ; nấu mẻ chiều; tối ưu giờ vàng |
| **P7** Giờ vàng | T 18:00 → 19:00 → 20:00 | *Người mua:* "2 người, khoảng 60k, gần trường" → combo → **đặt giữ 30 phút** → "Tôi đã đến lấy" | Khách mô phỏng mua theo từng giờ |
| **P8** Đóng ngày | T 21:00 | *Quán:* đối soát số dư ("Đúng như sổ" hoặc câu nói) → **Tổng kết** và **North Star** | So sánh với "cách làm thông thường" trên **cùng** nhu cầu mô phỏng |

Ở P1, P4, P6 đồng hồ **dừng lại hỏi bạn**: hệ thống không quyết thay quán. Muốn đi nhanh, dùng nút **tua nhanh** và chọn "chấp nhận đề xuất".

## 3. Đọc thẻ North Star
- **Suất ăn không bị bỏ đi** = số suất bỏ đi theo cách làm thông thường − số suất bỏ đi khi dùng hệ thống.
- Luôn kèm **hai chỉ số chặn**: số **khách bị lỡ** và **lãi gộp**. Chỉ khi cả hai không xấu hơn, thẻ mới ghi "giảm lãng phí". Nếu không, thẻ cảnh báo, để tránh "giảm lãng phí bằng cách nấu ít".
- Kết quả trên 30 ngày mô phỏng (cả cụm 8 quán): lãi gộp cao hơn ở mọi ngày (trung vị +1,54 triệu đồng/ngày), gom đơn tiết kiệm ~1,12 triệu đồng/đêm; số khách bị lỡ trung vị ít hơn 5; số suất bỏ đi **ngang** cách làm thông thường. Chi tiết: `docs/evaluation/README.md`.

## 4. Mẹo
- Tải lại trang bất kỳ lúc nào: hộp thoại quyết định và dữ liệu được khôi phục.
- "Đặt lại phiên" đưa về P0 với cùng seed: cùng thao tác cho cùng kết quả.
- Khi chưa có khóa Gemini, nhãn **"chế độ dự phòng"** cho biết câu nói được hiểu bằng bộ luật.
- Mọi lời giải thích được sinh từ dữ kiện bằng mẫu câu, không do AI tự viết số liệu.

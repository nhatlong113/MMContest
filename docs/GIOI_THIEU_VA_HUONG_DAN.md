# SmartMarket AI — Giới thiệu & Hướng dẫn sử dụng

**Dùng thử ngay:** https://mmcontest.onrender.com · Bản demo cho MoMo Tech Contest 2026 · **Mọi dữ liệu là giả lập**

---

## 1. Vấn đề

Quán cơm, bún, bánh mì quanh trường học và văn phòng mỗi ngày phải đoán ba việc:

- **Tối hôm trước:** mua bao nhiêu nguyên liệu? Mua lẻ thì giá cao. Mua nhiều thì dễ hỏng.
- **Buổi sáng:** nấu bao nhiêu suất? Nấu thiếu thì mất khách. Nấu dư thì cuối ngày phải bỏ.
- **Buổi chiều:** phần đồ ăn dư xử lý thế nào? Thường là bỏ đi, vừa mất tiền vừa lãng phí.

Người mua thì muốn ăn ngon, đúng ngân sách, không phải xếp hàng, và thích mua được giá tốt.

## 2. Giải pháp: ba quyết định mỗi ngày, có AI hỗ trợ

| | Khi nào | Quán được gì | Người mua được gì |
|---|---|---|---|
| **D · Đi chợ chung** | Tối hôm trước, 19:00 → 20:00 | AI tính nhu cầu nguyên liệu và gom đơn với các quán lân cận để đạt giá sỉ. Không quán nào phải trả nhiều hơn khi mua riêng. | Giá ổn định hơn |
| **B · Đặt trước** | Đến 10:00 sáng | Biết trước số suất đã bán. AI lập kế hoạch nấu hai mẻ (10:00 và 16:00) sát với nhu cầu. | Gõ một câu như "ăn trưa khoảng 35k, không cay, đừng lặp món" là có ngay gói 5 ngày, giá rẻ hơn giá thường |
| **A · Giờ vàng** | 18:00 → 21:00 | Bán phần mẻ chiều còn dư với giá giảm 20–40% (không thấp hơn giá sàn quán đặt). AI gợi ý mở bao nhiêu suất và giá nào. | Combo giá tốt gần chỗ mình, giữ chỗ 30 phút, đến lấy là xong |

**Nguyên tắc:**
- **Quán luôn là người quyết định.** AI chỉ đề xuất kèm lý do, quán có thể sửa hoặc từ chối.
- **An toàn thực phẩm:** mỗi suất chỉ bán trong thời hạn giữ của mẻ nấu. Giờ vàng chỉ bán suất của mẻ chiều, và quán phải tick xác nhận an toàn trước khi đăng.
- **Minh bạch:** mọi lời giải thích đều sinh từ số liệu thật bằng mẫu câu. AI không tự bịa số liệu.

## 3. AI làm gì bên trong

| Thành phần | Công nghệ | Vai trò |
|---|---|---|
| Hiểu câu nói tiếng Việt | Gemini, có bộ luật dự phòng | Biến câu nói của người mua và quán thành dữ liệu có cấu trúc |
| Tìm món phù hợp | Mô hình ngữ nghĩa E5 đa ngôn ngữ | Xếp hạng món theo ý muốn; loại tuyệt đối món vi phạm dị ứng, cay, chay |
| Dự báo nhu cầu | CatBoost dự báo theo khoảng (P10–P90) | Ước lượng khách vãng lai từng món; xử lý cả những ngày hết hàng |
| Tối ưu | OR-Tools CP-SAT trên 200 kịch bản nhu cầu | Gom đơn công bằng, kế hoạch nấu hai mẻ, giờ vàng, gói bữa trưa, combo |

## 4. Kết quả mô phỏng

So sánh với "cách làm thông thường" (nấu theo trung bình 7 ngày × 1,1, mua lẻ, không giờ vàng) **trên cùng nhu cầu mô phỏng**, chạy 30 ngày cho cụm 8 quán:

- **Lãi gộp cao hơn ở mọi ngày** (trung vị +1,54 triệu đồng mỗi ngày cho cả cụm).
- **Gom đơn tiết kiệm khoảng 1,12 triệu đồng mỗi đêm**, và không quán nào thiệt.
- **Khách bị lỡ ít hơn** (trung vị ít hơn 5 khách mỗi ngày).
- **Số suất bỏ đi ngang cách cũ.** Vì vậy chúng tôi không tuyên bố "giảm lãng phí" là đã chứng minh. Khi MoMo có dữ liệu thật, đây là chỉ số cần đo lại.

> Đây là kết quả mô phỏng, không phải số liệu thực tế. Các tham số như tỉ lệ chuyển đổi và thời hạn giữ đồ ăn là giả định.

---

## 5. Hướng dẫn sử dụng

### 5.1. Bắt đầu
1. Mở **https://mmcontest.onrender.com**. Nếu trang báo đang khởi động, hãy chờ khoảng 1 phút (máy chủ miễn phí "ngủ" khi không có ai dùng).
2. Bấm **"Trải nghiệm ngay"**. Muốn thử một ngày khác, bấm **"Phiên với seed ngẫu nhiên"**.
3. Bạn đóng **hai vai**, chuyển qua lại bằng nút trên đầu trang:
   - **Quán:** M01 · Cơm Tấm Cô Ba
   - **Người mua:** Minh · sinh viên
4. 7 quán và khoảng 40 người mua khác là **tác nhân mô phỏng**. Họ tự đặt món, tự đến lấy, tự đăng giờ vàng.

### 5.2. Thanh đồng hồ mô phỏng
Ngày demo là **Thứ Năm 10/12/2026**. Giờ trong app là **giờ mô phỏng**, không trôi theo giờ thật.
- **"Sang giai đoạn tiếp"**: đi tới mốc giờ kế tiếp.
- **Tua nhanh** (nút ⏩): đi thẳng tới một giai đoạn, có thể chấp nhận trước các đề xuất.
- **Đặt lại phiên** (nút ↺): quay về đầu ngày. Cùng thao tác sẽ cho cùng kết quả.
- Ở **P1, P4, P6**, đồng hồ dừng lại hỏi bạn. Hệ thống không quyết thay quán.

### 5.3. Đi qua một ngày

| Giai đoạn | Giờ | Nên thử |
|---|---|---|
| **P0** Tối hôm trước | T−1 18:00 | *Người mua* → **Gói bữa trưa**: gõ "Tuần này ăn trưa khoảng 35k một bữa, không cay, đừng lặp món" → xem gói 5 ngày kèm lý do → **Xác nhận gói**. *Quán* → **Nguyên liệu**: gõ "gạo còn 8 ký, sườn 1,2 ký" → kiểm tra bản nháp → xác nhận. Ở **Cài đặt** có thể sửa giá và giá sàn của món. |
| **P1** Khóa đặt trước | T−1 19:00 | Hộp thoại **nhu cầu nguyên liệu**: xem mức tối thiểu và mức đề xuất, đổi mức phục vụ α nếu muốn → **"Xác nhận và tham gia gom đơn"** hoặc **"Tự mua riêng"**. |
| **P2** Chốt gom đơn | T−1 20:00 | *Quán* → **Nguyên liệu & Gom đơn**: xem nhà cung cấp, bậc giá và **tiền tiết kiệm**. *Người mua* có thể **Đặt trong ngày**. |
| **P3** Nhận hàng | T 06:00 | Xem các lô nguyên liệu vừa nhận. |
| **P4** Kế hoạch nấu | T 10:00 | Hộp thoại **kế hoạch nấu hai mẻ**: xem khoảng dự báo và số dư kỳ vọng → **duyệt**, hoặc sửa trong giới hạn rồi duyệt. |
| **P5** Giờ trưa | T 12:00 | *Người mua* → **Đơn của tôi**: lấy **mã lấy món**. *Quán* → **Lấy món**: nhập mã để xác nhận Minh đã nhận suất. |
| **P6** Kiểm kho | T 16:00 | *Quán* → **Giờ vàng**: báo số suất còn ("sườn còn 6, bì chả 3") → xem đề xuất (số suất, giá 80/70/60%) → tick **an toàn thực phẩm** → **Đăng**, hoặc chọn **Không mở**. |
| **P7** Giờ vàng | T 18:00 → 20:00 | *Người mua* → **Giờ vàng**: gõ "2 người, khoảng 60k, gần trường" → chọn combo → **Đặt giữ** (đếm ngược 30 phút mô phỏng) → **"Tôi đã đến lấy"**. Đơn ở quán M01 thì xác nhận bằng mã ở vai Quán. |
| **P8** Đóng ngày | T 21:00 | *Quán* → **Tổng kết**: báo số dư cuối ngày (hoặc bấm **"Đúng như sổ"**) → xem **North Star** và bảng so sánh với cách làm thông thường. |

### 5.4. Đọc thẻ North Star
- **Suất ăn không bị bỏ đi** = số suất bỏ đi theo cách cũ − số suất bỏ đi khi dùng hệ thống.
- Thẻ luôn hiện kèm **hai chỉ số chặn**: **khách bị lỡ** và **lãi gộp**. Thẻ chỉ ghi "giảm lãng phí" khi cả hai không xấu hơn cách cũ. Nếu không, thẻ hiện cảnh báo, để tránh trường hợp "giảm lãng phí bằng cách nấu ít".

### 5.5. Mẹo
- Có thể tải lại trang bất cứ lúc nào: hộp thoại đang chờ quyết định và dữ liệu đều được khôi phục.
- Nhãn **"chế độ dự phòng"** nghĩa là câu nói đang được hiểu bằng bộ luật thay cho Gemini. Chức năng vẫn đầy đủ.
- Chuông 🔔 hiện những việc hệ thống vừa tự chạy (khóa suất, gom đơn, nấu mẻ chiều…).

---

## 6. Giới hạn (nói rõ để trung thực)
- Toàn bộ quán, món, người mua và lịch sử bán hàng đều **giả lập**. Chưa thử nghiệm với quán thật.
- Tỉ lệ chuyển đổi giờ vàng, tỉ lệ khách chuyển kênh và thời hạn giữ đồ ăn (6 giờ) là **giả định**. Khi triển khai thật, MoMo cần đo bằng dữ liệu và thử nghiệm A/B.
- Thanh toán trong app là **mô phỏng**.

## 7. Nếu MoMo triển khai thật
- Dữ liệu từ đơn trong app MoMo và số dư cuối ngày quán báo sẽ thay cho dữ liệu giả lập.
- Thanh toán đặt trước và giữ chỗ chạy qua ví MoMo.
- Nhà cung cấp nguyên liệu trở thành đối tác B2B. Về lâu dài có thể mở rộng sang tài trợ vốn lưu động cho quán.

Mã nguồn: https://github.com/nhatlong113/MMContest · Đặc tả chi tiết: `docs/design/SYSTEM_DESIGN.md`

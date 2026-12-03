# SmartMarket AI — Đặc tả thiết kế hệ thống (A + B + D)

**Phiên bản:** 1.0 · **Ngày:** 02/12/2026 · **Trạng thái:** bản thiết kế chốt để lập trình
**Phạm vi:** Giờ vàng chống lãng phí (A) + Đặt trước bữa trưa (B) + Đi chợ chung (D)

---

## 0. Quan điểm nền tảng và quy ước

### 0.1. Quan điểm (bất biến trong toàn bộ thiết kế)

| # | Quan điểm | Hệ quả thiết kế |
|---|---|---|
| Q1 | Không chạy thử với quán thật, không thu thập dữ liệu thật. | Toàn bộ dữ liệu là **giả lập, có nhãn**, sinh tái lập bằng `seed`. |
| Q2 | MoMo chỉ cần ý tưởng; nếu khả thi, MoMo tự triển khai và gắn dữ liệu thật. | Mọi nguồn dữ liệu đi qua **lớp Adapter** (mục 4.4) để MoMo thay bằng dữ liệu thật mà không sửa AI Core. |
| Q3 | AI phải chạy thật với input mới (yêu cầu đề bài). | Không có kết quả "dựng sẵn"; mọi gợi ý, dự báo, phương án đều tính tại thời điểm yêu cầu. |
| Q4 | Không trình bày số mô phỏng như kết quả thực tế. | Mọi chỉ số hiển thị gắn nhãn **"mô phỏng"**. |
| Q5 | AI đề xuất, con người quyết định. | AI Core **không ghi** dữ liệu nghiệp vụ; mọi thao tác đăng ưu đãi, đặt hàng, chốt số lượng đều do người dùng xác nhận (hoặc do *tác nhân mô phỏng* đã được gắn nhãn). |

### 0.2. Quy ước dữ liệu

| Đại lượng | Quy ước |
|---|---|
| Tiền | Số nguyên VND (`int`), không số thập phân. |
| Số suất ăn | Số nguyên ≥ 0, đơn vị "suất". |
| Nguyên liệu | Số nguyên theo **đơn vị gốc** của nguyên liệu: `g`, `ml` hoặc `cái`. |
| Gói hàng nhà cung cấp | Số nguyên "gói"; mỗi gói = `pack_size` đơn vị gốc. |
| Thời gian | ISO 8601, múi giờ `Asia/Ho_Chi_Minh`. Phân biệt **giờ mô phỏng** (`sim_*`) và **giờ thật** (`created_at`). |
| Giá trị chưa biết | `null` (không dùng 0 thay cho "không biết"). |
| ID | Dữ liệu tham chiếu dùng mã đọc được (`M01`, `I0101`, `G05`, `S01`); dữ liệu phát sinh dùng UUID. |
| Làm tròn giá | Giá giảm được làm tròn **xuống** bội số 1.000 VND. |

### 0.3. Thuật ngữ

| Thuật ngữ | Định nghĩa chính xác |
|---|---|
| **Cụm** | Một khu vực nhỏ (ví dụ quanh một trường đại học) gồm nhiều quán, người mua và được nhà cung cấp phục vụ. Mọi giao dịch diễn ra trong một cụm. |
| **Ngày phục vụ T** | Ngày quán bán hàng. Mọi quyết định A, B, D đều gắn với một ngày T. |
| **Món** | Một món bán ra (ví dụ "Cơm tấm sườn"), thuộc một quán. |
| **Định mức (BOM)** | Lượng từng nguyên liệu (đơn vị gốc) để làm **1 suất** món. |
| **Giá niêm yết** `p` | Giá bán thường của món. |
| **Giá đặt trước** `p_pre` | Giá cho suất đặt trước, `p_pre ≤ p`. |
| **Giá sàn** `f` | Giá thấp nhất quán chấp nhận cho giờ vàng, `f ≤ p`. |
| **Suất đặt trước** | Một đơn bữa trưa đặt trước cho ngày T (từ gói nhiều ngày hoặc đặt trong ngày). |
| **Gói bữa trưa** | Kế hoạch gồm tối đa 5 suất đặt trước cho 5 ngày làm việc kế tiếp của một người mua. |
| **Khách vãng lai** | Người mua tại quán theo giá niêm yết, không đặt trước (mua ngoài app hoặc trong app). |
| **Tồn tự do** | Số suất đã nấu, đang có tại quán, **chưa** bị giữ cho đơn đặt trước hay giờ vàng. |
| **Giờ vàng** | Khung giờ buổi tối quán bán một **số suất giới hạn** với giá giảm (≥ giá sàn). |
| **Đặt giữ** | Người mua giữ suất giờ vàng trong tối đa 30 phút để đến lấy. |
| **Chu kỳ gom đơn** | Một lần gom nhu cầu nguyên liệu của nhiều quán cho ngày T, chốt lúc T−1 20:00. |
| **Mua riêng (standalone)** | Chi phí tối thiểu nếu quán tự mua nguyên liệu một mình (kể cả mua lẻ ở chợ). |
| **Nhu cầu ròng** | Lượng nguyên liệu cần mua thêm = lượng cần dùng − tồn kho còn hạn. |
| **Mức phục vụ α** | Xác suất mong muốn đủ nguyên liệu cho nhu cầu; α ∈ {0,50; 0,75; 0,90}, mặc định 0,75. |
| **Kịch bản** | Một mẫu ngẫu nhiên của nhu cầu tương lai (S = 200 kịch bản, seed cố định). |
| **Tác nhân mô phỏng** | Quán/người mua giả lập do Trình mô phỏng điều khiển theo luật cố định, có nhãn "mô phỏng". |
| **Sự thật ẩn** | Nhu cầu thật do Trình mô phỏng sinh ra; **AI không bao giờ được đọc** (chống rò rỉ dữ liệu). |

---

## 1. Tổng quan sản phẩm

### 1.1. Bài toán gốc

Quán ăn nhỏ không biết trước sẽ bán bao nhiêu. Hệ quả: mua nguyên liệu đắt (mua lẻ, một mình), nấu thừa phải bỏ hoặc nấu thiếu mất khách. Người mua muốn ăn ngon đúng ngân sách nhưng mất công tìm.

### 1.2. Giải pháp: "Phễu ba quyết định" trong một ngày của quán ăn

Ba quyết định của cùng một quán, ở ba thời điểm, với **độ bất định giảm dần**; mỗi quyết định dùng kết quả của quyết định trước.

```mermaid
flowchart LR
  D["<b>D · Đi chợ chung</b><br/>T−1 19:00–20:00<br/>Mua bao nhiêu nguyên liệu?<br/><i>Bất định: cao</i>"]
  B["<b>B · Đặt trước</b><br/>đến T 10:00<br/>Nấu bao nhiêu suất?<br/><i>Bất định: vừa</i>"]
  A["<b>A · Giờ vàng</b><br/>T 16:00–21:00<br/>Bán phần dư cho ai, giá nào?<br/><i>Bất định: thấp</i>"]
  F["Kết quả bán ngày T<br/>→ dữ liệu cho dự báo ngày sau"]
  D -->|"nguyên liệu giới hạn<br/>lượng nấu"| B
  B -->|"lượng nấu − lượng bán<br/>= hàng có thể dư"| A
  A --> F
  F -.->|"vòng phản hồi"| D
  B -.->|"suất đặt trước đã khóa<br/>= nhu cầu chắc chắn"| D
```

| Quyết định | Câu hỏi | Ai quyết | AI giúp gì |
|---|---|---|---|
| **D** | Ngày mai mỗi quán cần mua bao nhiêu nguyên liệu, mua của ai để rẻ nhất? | Quán xác nhận nhu cầu; hệ thống chốt đơn gom (luôn rẻ hơn hoặc bằng mua riêng) | Dự báo nhu cầu → quy đổi nguyên liệu → tối ưu gom đơn (MILP) |
| **B** | Hôm nay nấu bao nhiêu suất mỗi món? | Quán duyệt kế hoạch nấu | Gom suất đặt trước (chắc chắn) + dự báo khách vãng lai → tối ưu lượng nấu |
| **A** | Món nào sẽ dư, mở bao nhiêu suất giờ vàng, giá nào? | Quán duyệt và đăng | Dự báo nhu cầu còn lại → tối ưu số suất và mức giá → ghép với người mua phù hợp |

### 1.3. Giá trị cho ba bên

| Bên | Giá trị | Cơ chế tạo ra |
|---|---|---|
| Người mua | Bữa trưa đúng khẩu vị, ngân sách, có sẵn chỗ; bữa tối rẻ hơn | Gói bữa trưa (B), giờ vàng (A), trợ lý hiểu tiếng Việt |
| Tiểu thương | Nguyên liệu rẻ hơn, nấu sát nhu cầu, phần dư vẫn thu tiền | D, B, A |
| MoMo | Giao dịch hằng ngày, gắn kết tiểu thương, cơ hội dịch vụ tài chính | Thanh toán trước (B), thanh toán giờ vàng (A), thanh toán nhà cung cấp và vay vốn nhập hàng (D) |

### 1.4. Chỉ số North Star

**Số suất ăn không bị bỏ đi mỗi tuần** = (số suất bị bỏ theo cách làm thông thường) − (số suất bị bỏ khi dùng hệ thống), tính trên **cùng một nhu cầu mô phỏng** (mục 10.5). Chỉ số này tăng khi quán nấu sát hơn (B, D) **và** khi bán được hàng dư (A). Vì có thể "giảm lãng phí" bằng cách nấu quá ít, North Star **luôn hiển thị cùng hai chỉ số chặn**: số khách vãng lai bị lỡ (nhu cầu thật − đã bán giá gốc − khách chuyển kênh đã mua giờ vàng) và lãi gộp, đều so với cách làm thông thường (mục 10.6). Chỉ công bố "giảm lãng phí" khi **cả hai** chỉ số chặn đạt: số khách bị lỡ **không cao hơn** và lãi gộp **không thấp hơn** cách làm thông thường. Trong so sánh lãi gộp, doanh thu của suất "không đến lấy" **không** được tính (chỉ tính doanh thu bán lại nếu có), để hệ thống không được lợi từ người mua trả tiền mà không ăn. Đóng góp của từng hướng: **D** giảm chi phí và lãng phí **nguyên liệu**; **B** và **A** giảm lãng phí **suất ăn**.

---

## 2. Mô hình thời gian

### 2.1. Mốc thời gian nghiệp vụ của một ngày phục vụ T

| Mốc | Sự kiện | Hướng |
|---|---|---|
| Trước T−1 19:00 | Người mua tạo/sửa/hủy suất đặt trước cho ngày T trong gói bữa trưa | B |
| **T−1 19:00** | **Khóa** mọi suất đặt trước ngày T (không sửa/hủy được nữa). Tính dự báo và nhu cầu nguyên liệu. | B → D |
| T−1 19:00–20:00 | Quán xem và xác nhận nhu cầu nguyên liệu | D |
| **T−1 20:00** | **Chốt gom đơn**, giải tối ưu, gửi đơn nhà cung cấp. Mở **đặt trước trong ngày** cho ngày T. | D → B |
| T 05:00–06:00 | Nhà cung cấp giao hàng; tạo lô nguyên liệu | D |
| **T 10:00** | **Đóng** đặt trước trong ngày. Tính và duyệt kế hoạch nấu **hai mẻ** (mẻ trưa + mẻ chiều). Nấu **mẻ trưa**; bắt đầu bán. | B |
| T 11:00–13:30 | Người mua lấy suất đặt trước. 13:30: suất chưa lấy → "không đến lấy", trả về tồn tự do. | B |
| **T 16:00** | Mẻ trưa hết thời hạn giữ → phần còn lại bị bỏ. Nấu **mẻ chiều** theo kế hoạch đã duyệt. Quán báo số suất mẻ chiều; AI đề xuất giờ vàng (chỉ cho suất mẻ chiều); quán duyệt trước 18:00. | A |
| **T 18:00–21:00** | Giờ vàng: người mua tìm, đặt giữ (giữ tối đa 30 phút), đến lấy. | A |
| **T 21:00** | Đóng ngày: suất còn lại bị bỏ (an toàn thực phẩm). Ghi kết quả bán → dữ liệu ngày sau. | A → D |

**Mẻ nấu và thời hạn giữ (an toàn thực phẩm):** mỗi ngày có hai mẻ — **mẻ trưa** nấu lúc 10:00 và **mẻ chiều** nấu lúc 16:00, cả hai do kế hoạch nấu lúc 10:00 quyết định. Mỗi suất chỉ được bán trong `[giờ nấu, giờ nấu + max_hold_hours)`, với `max_hold_hours` theo **loại món**, do **hệ thống** quy định (bảng `hold_policy`; trong demo mặc định 6 giờ, là giả định — khi triển khai, MoMo đặt theo quy chuẩn an toàn thực phẩm), **không do quán tự khai**. Vì vậy mẻ trưa bán đến 16:00, mẻ chiều bán đến 21:00; giờ vàng chỉ bán suất **mẻ chiều**, và người mua luôn thấy "nấu lúc 16:00". Giảm lãng phí trước hết bằng cách **nấu đúng mẻ chiều**; giờ vàng chỉ xử lý phần mẻ chiều đã nấu mà dự báo không bán hết. Trách nhiệm an toàn thực phẩm thuộc về quán (điều khoản dịch vụ), có kênh báo cáo sự cố cho người mua.

### 2.2. Đồng hồ mô phỏng (bắt buộc cho bản demo)

Giám khảo có thể dùng thử vào bất kỳ giờ nào, nên hệ thống **không dùng giờ thật** cho nghiệp vụ. Mỗi phiên dùng thử có một **đồng hồ mô phỏng** đi qua 9 giai đoạn. Ngày demo: **T = Thứ Năm 10/12/2026**, T−1 = Thứ Tư 09/12/2026.

| Giai đoạn | Giờ mô phỏng | Việc hệ thống tự chạy khi bước vào | Việc người dùng làm được |
|---|---|---|---|
| **P0** Tối hôm trước | T−1 18:00 | (dữ liệu khởi tạo) | Người mua: tạo gói bữa trưa (có ngày T). Quán: cập nhật tồn nguyên liệu bằng câu nói, sửa cài đặt món (chỉ ở P0). |
| **P1** Khóa đặt trước | T−1 19:00 | Khóa suất đặt trước ngày T; dự báo; tính nhu cầu nguyên liệu | Quán: xem, sửa, xác nhận nhu cầu nguyên liệu; cập nhật tồn nguyên liệu (nhu cầu tự tính lại, BR-23). |
| **P2** Chốt gom đơn | T−1 20:00 | Giải tối ưu mua riêng và gom đơn; tạo đơn nhà cung cấp; mở đặt trong ngày | Quán: xem kết quả, tiết kiệm. Người mua: đặt trước trong ngày. |
| **P3** Nhận hàng | T 06:00 | Tác nhân đặt trong ngày cho khoảng 20:00–06:00 (qua dịch vụ UC-B03); giao hàng → lô nguyên liệu; loại lô hết hạn | Người mua: đặt trước trong ngày. |
| **P4** Kế hoạch nấu | T 10:00 | Tác nhân đặt trong ngày cho khoảng 06:00–10:00; đóng đặt trong ngày; tính kế hoạch nấu hai mẻ | Quán: duyệt kế hoạch nấu. |
| **P5** Giờ trưa | T 12:00 | Mô phỏng bán 10:00–12:00; tác nhân lấy suất (ở mọi quán, kể cả M01, tự xác nhận với nhãn mô phỏng) | Quán: xác nhận người mua lấy suất (mã lấy món). |
| **P6** Kiểm kho | T 16:00 | Theo thứ tự thời gian: tác nhân lấy suất **và** mô phỏng bán 12:00–13:30 → "không đến lấy" lúc 13:30 → mô phỏng bán 13:30–16:00 → 16:00: bỏ phần mẻ trưa còn lại, nấu mẻ chiều, tính đề xuất giờ vàng (UC-S09) | Quán: báo số suất đang có bằng câu nói; duyệt/sửa/đăng giờ vàng. |
| **P7** Giờ vàng | T 18:00 → 19:00 → 20:00 | Mô phỏng bán 16:00–18:00; mở ưu đãi; mỗi bước giờ: mô phỏng khách, hết hạn giữ chỗ | Người mua: tìm, đặt giữ. Quán: xác nhận lấy món. |
| **P8** Đóng ngày | T 21:00 | Mô phỏng giờ 20:00–21:00 (như một bước P7); rồi UC-S06: hết hạn giữ chỗ, đóng ưu đãi, tổng kết **tạm** vào `day_close`, so sánh mô phỏng | Xem tổng kết; quán xác nhận số dư cuối ngày. |

**Luật của đồng hồ:**
1. Chỉ đi tới, không lùi. Muốn làm lại thì **Đặt lại phiên**.
2. Khi tua qua nhiều giai đoạn, mọi việc trong khoảng đó chạy **tuần tự theo thời gian**; tại cùng một thời điểm, việc khóa/đóng chạy trước việc mô phỏng của khoảng kế tiếp. Mô phỏng bán chạy theo **khoảng thời gian nhỏ nhất giữa hai mốc**: giờ 13:00–14:00 được tách thành 13:00–13:30 và 13:30–14:00, nên suất "không đến lấy" trả về lúc 13:30 chỉ bán được cho khách của 13:30–14:00 trở đi; nhu cầu của giờ 13 được chia đều số nguyên cho hai nửa giờ, phần dư cho nửa đầu.
3. Nếu còn việc cần **người dùng quyết định**, hệ thống hỏi trước khi tua và người dùng phải tự chọn một phương án (hệ thống không quyết thay):
   - P1 (nhu cầu nguyên liệu): "Xác nhận theo đề xuất và tham gia gom đơn" / "Tự mua riêng theo đề xuất (không gom)" (BR-15).
   - P4 (kế hoạch nấu): "Duyệt theo đề xuất" / sửa rồi duyệt. Không có lựa chọn bỏ qua vì suất đặt trước đã khóa phải được nấu (BR-24).
   - P6 (giờ vàng): "Đăng theo đề xuất" / sửa rồi đăng / "Không mở giờ vàng hôm nay".
4. **Tua xa nhiều giai đoạn** chạy từng giai đoạn một. Trước khi **rời** hoặc khi vừa **bước vào** P1, P4, P6 mà quán M01 còn quyết định chưa có, quá trình **dừng tại giai đoạn đó** và trả HTTP 200 với `status = "stopped"`, `stopped_at` và dữ liệu cần quyết định (nhu cầu nguyên liệu / kế hoạch nấu / đề xuất giờ vàng); các giai đoạn đã chạy trước điểm dừng được giữ nguyên. "Đã quyết định" được định nghĩa: **P1** — M01 có dòng `groupbuy_participation` (chọn `groupbuy` thì mọi dòng `groupbuy_needs` của M01 đã có `need_confirmed`; hoặc chọn `standalone`), hoặc lời gọi tua có `approvals.p1`; **P4** — mọi `cook_plans` của M01 ở trạng thái `approved`; **P6** — mọi món **đủ điều kiện** giờ vàng (BR-04) của M01 đã có ưu đãi đang hoạt động, hoặc có đề xuất mới nhất với `decision ≠ pending` (M01 không có món đủ điều kiện → không cần quyết định). Lời gọi tua có thể gửi kèm `approvals` để **ủy quyền trước** đúng các lựa chọn: `p1 ∈ {groupbuy, standalone}`, `p4 = accept_recommendation`, `p6 ∈ {accept_recommendation, no_golden_hour}` (`accept_recommendation` phải kèm `safety_attested = true` — BR-19); với đề xuất có `k* = 0` (kể cả khi tồn tự do bằng 0), `accept_recommendation` tương đương "Không mở" (`decision = declined`); các lựa chọn này chỉ áp dụng **sau khi** giai đoạn đó được tính và **chỉ cho những món còn `pending` và chưa có ưu đãi đang hoạt động** (không đụng tới ưu đãi đã đăng). Muốn sửa số thì phải dừng ở giai đoạn đó.
5. **Bước giờ trong P7:** P7 có ba bước `P7a` (18:00), `P7b` (19:00), `P7c` (20:00), lưu ở `demo_sessions.step`; mỗi lần "Sang giai đoạn tiếp" đi đúng một bước. Khi tua từ mốc h sang mốc kế tiếp, theo thứ tự: (i) mô phỏng khách vãng lai trong giờ đó; (ii) tác nhân mô phỏng đặt giữ giờ vàng cho giờ đó (mục 10.3); (iii) tác nhân giờ vàng **luôn** đến lấy ngay trong cùng bước (`p_pickup` chỉ áp dụng cho suất đặt trước — mục 10.3); (iv) hết hạn mọi nhóm đặt giữ có `hold_expires_at ≤ sim_now mới`. Vì tác nhân chỉ hành động khi tua, **trong một bước giám khảo luôn được chọn trước**.
6. **Hạn giữ tính theo giờ mô phỏng.** Giờ mô phỏng không trôi khi người dùng thao tác, nên giám khảo luôn đủ thời gian xác nhận lấy món; đồng hồ đếm trên giao diện hiển thị số **phút mô phỏng** còn lại (không đếm theo giờ thật).
7. **Mỗi phiên chỉ có một lời gọi tua tại một thời điểm.** `/clock/advance` gửi kèm `from_phase`, `from_step` mà giao diện đang thấy; server khóa dòng phiên (`SELECT … FOR UPDATE`; SQLite: `BEGIN IMMEDIATE`) và trả `PHASE_NOT_ALLOWED` (409) nếu không khớp. "Đặt lại phiên" lấy cùng khóa. Sau khi tua xong, mọi tab tải lại trạng thái từ `/clock`.

### 2.3. Vai của giám khảo trong phiên

Trong một phiên, giám khảo đóng **hai vai** chuyển qua lại bằng nút trên đầu trang:
- **Quán của bạn:** `M01 · Cơm Tấm Cô Ba` (giả lập).
- **Người mua của bạn:** `Minh · sinh viên` (giả lập).

7 quán và khoảng 40 người mua còn lại là **tác nhân mô phỏng**; nhờ đó gom đơn có ý nghĩa và ưu đãi giờ vàng có người khác cùng mua.

---

## 3. Quy tắc nghiệp vụ (Business Rules)

| Mã | Quy tắc |
|---|---|
| **BR-01** | Với mọi món: `0 < f ≤ p` và `0 < p_pre ≤ p`. |
| **BR-02** | Giá giờ vàng `g` thuộc tập mức giá cho phép `{⌊0,8p⌋, ⌊0,7p⌋, ⌊0,6p⌋}` (làm tròn xuống 1.000đ) **và** `g ≥ f`. Mức nào < f bị loại. Nếu hai mức trùng giá sau làm tròn (món giá thấp), chỉ giữ **mức cao hơn** (giảm ít hơn). Ưu đãi và đề xuất lưu cả `price_level ∈ {L80, L70, L60}` để Trình mô phỏng dùng đúng conv/θ. |
| **BR-03** | Không ràng buộc `g ≥ p_pre`: suất đặt trước phục vụ **bữa trưa**, giờ vàng phục vụ **bữa tối** — hai dịp ăn khác nhau. Rủi ro "chờ giảm giá" được kiểm soát bằng: mở muộn từ 18:00 (BR-05); số suất mặc định do T4 tính đã trừ phần ăn mòn (tỉ lệ chuyển kênh θ, mục 7.9); và chỉ số theo dõi tỉ lệ chuyển kênh (mục 10.6). |
| **BR-04** | Số suất giờ vàng `k` do quán chọn, `0 ≤ k ≤ tồn tự do` tại lúc đăng; phương án của bộ tối ưu T4 là **giá trị mặc định** hiển thị sẵn. Một món **đủ điều kiện giờ vàng** khi và chỉ khi: `golden_hour_enabled = true`, `window_end > 18:00` (BR-05, tức `max_hold_hours > 2`) và `⌊0,8p⌋₁₀₀₀ ≥ f` (tập mức giá Λ không rỗng). Món không đủ điều kiện: không chạy T4, `Gᵢˢ = 0` trong T3. |
| **BR-05** | Giờ vàng mở 18:00, kết thúc tại `window_end = min(21:00, 16:00 + max_hold_hours của loại món)` (hết thời hạn giữ của mẻ chiều). Chỉ thấy và đặt giữ được trong khung này. |
| **BR-06** | Kế hoạch nấu theo **từng mẻ** không được vượt dự báo: mẻ trưa `c_Lᵢ ≤ Lᵢ + P90(W_Lᵢ)`, mẻ chiều `c_Dᵢ ≤ P90(W_Dᵢ)` (`W_L`, `W_D` = nhu cầu vãng lai 10:00–16:00 và 16:00–21:00): không nấu thêm **để dành bán giờ vàng**. Giờ vàng chỉ là kênh xả hàng dư của mẻ chiều. |
| **BR-07** | Mỗi món có sức chứa đặt trước mỗi ngày `cap_pre`. Tổng suất đặt trước (đang giữ + đã khóa + đã lấy + không đến lấy) của món trong ngày ≤ `cap_pre`. Khi sửa: `cap_pre` không được nhỏ hơn số suất đã nhận của các ngày đang mở, và `Σᵢ cap_pre ≤ sức nấu tối đa/ngày` của quán (bảo đảm suất đặt trước luôn nấu được). |
| **BR-08** | Suất đặt trước ngày T sửa/hủy được đến **T−1 19:00**; sau đó khóa. Suất đặt trong ngày (T−1 20:00 → T 10:00) **khóa ngay** khi đặt. |
| **BR-09** | Đặt trong ngày chỉ được chấp nhận nếu sau khi thêm vẫn thỏa: với mọi nguyên liệu j, `Σᵢ BOMᵢⱼ × Lᵢ ≤ Avail_j(T)` và `Σᵢ Lᵢ ≤ sức nấu tối đa/ngày`, với `Lᵢ` = tổng suất đặt trước đã khóa của món i, `Avail_j(T)` = tồn lô còn hạn tại T **+ hàng đã đặt mua cho ngày T nhưng chưa giao** (sau 06:00 hàng đã thành lô nên không cộng hai lần). |
| **BR-10** | Suất đặt trước không lấy trước 13:30 → trạng thái `không đến lấy`, suất quay về tồn tự do. (Bản MoMo: người mua đã trả trước, quán không mất tiền.) |
| **BR-28** | Đặt giữ giờ vàng được **thanh toán khi đặt** (demo: thanh toán mô phỏng), hoàn tiền tự động (mô phỏng) khi hết hạn giữ, bị hủy hoặc quán không giao; mỗi người mua có tối đa **2** nhóm `held` cùng lúc (chống giữ chỗ rồi bỏ). Vượt → `HOLD_LIMIT`. |
| **BR-11** | Nhóm đặt giữ hết hạn sau `min(lúc đặt + 30 phút, giờ kết thúc sớm nhất của các ưu đãi trong nhóm)`; hết hạn → trả **toàn bộ** suất của nhóm về các ưu đãi. |
| **BR-12** | Mọi lần trừ số lượng (suất đặt trước, suất giờ vàng) là **nguyên tử**: chỉ trừ khi còn đủ; mỗi yêu cầu có `idempotency_key` duy nhất. Không bao giờ âm. |
| **BR-13** | Nhu cầu nguyên liệu quán xác nhận ≥ **nhu cầu tối thiểu** (đủ cho các suất đặt trước đã khóa). |
| **BR-14** | Gom đơn đảm bảo **không quán nào trả nhiều hơn mua riêng** (ràng buộc trong mô hình tối ưu, mục 7.6). |
| **BR-15** | Ở P1, quán chọn một trong hai: (a) xác nhận nhu cầu và **tham gia gom đơn**; (b) **tự mua riêng** theo `need_recommended` (nghiệm T2a). Cả hai đều là quyết định của quán (`decided_by = merchant`). Nếu đến 20:00 quán chưa chọn: hệ thống **không tự đặt hàng** (Q5). Cài đặt `auto_standalone_if_unconfirmed` (mặc định **tắt**) chỉ khi quán đã chủ động bật mới cho phép mua riêng theo `need_recommended` (`decided_by = auto_setting`); khi tắt, quán nhận **danh sách đi chợ** (`need_recommended`, tối thiểu `need_min` cho suất đã khóa) và cảnh báo `auto_obligation`, rồi tự mua và **nhập lượng đã mua ở P3** (UC-M01 mở thêm ở P3 cho trường hợp này). "Mua riêng" trong demo là mô phỏng; khi triển khai, mua riêng nghĩa là quán tự đi mua theo danh sách. Trong demo, quán của giám khảo luôn được hỏi trước khi tua; tác nhân mô phỏng chọn (a). |
| **BR-16** | Lô nguyên liệu dùng được đến hết `ngày hết hạn = ngày nhận + shelf_life_days − 1`. Xuất kho theo **hết hạn trước, xuất trước (FEFO)** với khóa sắp xếp `(expiry_date, received_date, seq)` (`seq` tăng dần trong phiên) để kết quả tái lập được. Giá vốn của mỗi lần xuất ghi ở `inventory_movements.cost_vnd = ⌊abs(qty_delta) × total_cost_vnd / qty_initial⌋`; lần xuất làm lô về 0 nhận phần dư để tổng đúng bằng `total_cost_vnd`. |
| **BR-17** | Ràng buộc an toàn/dị ứng của người mua là **ràng buộc cứng**. Món có thuộc tính tương ứng **chưa rõ** (`null`) bị loại và nêu lý do; không bao giờ khẳng định "phù hợp" khi không biết. |
| **BR-18** | Giá, tồn, sức chứa luôn đọc từ cơ sở dữ liệu tại thời điểm xử lý; giá hiển thị cho người mua được kiểm tra lại khi xác nhận. Lệch → báo và yêu cầu xác nhận lại. |
| **BR-19** | Khi đăng giờ vàng, quán phải tick xác nhận "món còn đảm bảo an toàn thực phẩm đến hết khung giờ". |
| **BR-20** | Suất còn lại khi **hết thời hạn giữ của mẻ** (mẻ trưa: 16:00; mẻ chiều: lúc đóng ngày) bị bỏ, ghi nhận là **lãng phí**. Khách vãng lai không mua được suất đã hết thời hạn giữ. |
| **BR-27** | Giờ vàng chỉ bán suất **mẻ chiều**. Nếu số suất mẻ chiều quán báo lúc 16:00 lớn hơn lượng đã duyệt (`c_D`), phần vượt bị gắn cờ "nấu ngoài kế hoạch": **không** được đưa vào giờ vàng (`k ≤ min(số báo, c_D) − đã giữ`) và không được tính vào North Star. |
| **BR-21** | Mọi lời giải thích hiển thị được sinh từ **dữ kiện có cấu trúc** (mẫu câu), không do LLM tự viết số liệu. |
| **BR-22** | Một lần đặt giữ là một **nhóm** (combo) gồm một hoặc nhiều dòng ưu đãi của **cùng một quán**, giữ theo kiểu **tất cả hoặc không** trong một transaction, có một mã lấy món và một hạn giữ. |
| **BR-23** | Điều chỉnh tồn nguyên liệu chỉ làm được ở P0–P1, và ở P3 **chỉ** cho quán không có đơn nguyên liệu trong chu kỳ (nhập lượng tự mua). Nếu ở P1, nhu cầu nguyên liệu của quán được **tính lại ngay**; xác nhận trước đó và lựa chọn tham gia (`groupbuy_participation`) bị xóa (quán phải chọn lại). |
| **BR-24** | Kế hoạch nấu **bắt buộc được duyệt** trước khi rời P4 (theo đề xuất hoặc đã sửa) — không có lựa chọn bỏ qua, vì suất đặt trước đã khóa phải được nấu. Duyệt = nấu và trừ nguyên liệu FEFO, xử lý các món theo `item_id` tăng dần (quy tắc này cũng áp dụng cho baseline). |
| **BR-25** | Mọi thao tác ghi là **chuyển trạng thái có điều kiện** trong cùng transaction (ví dụ `cook_plans`: recommended → approved; `day_close`: provisional → final; xác nhận nhu cầu; đăng ưu đãi chỉ khi món chưa có ưu đãi đang hoạt động). Mọi POST ghi dữ liệu mang `idempotency_key`: gửi lại cùng khóa + cùng nội dung → trả **đúng kết quả lần đầu**; cùng khóa khác nội dung → `IDEMPOTENCY_CONFLICT`; thao tác lặp lại trên đối tượng đã chuyển trạng thái (bấm đúp, hai tab) → `LOCKED`. Kế hoạch nấu đã duyệt không sửa được. |
| **BR-26** | Mỗi người mua có tối đa **một** suất bữa trưa đang hiệu lực (không `cancelled`) cho mỗi ngày phục vụ: ngày đã có suất bị loại khỏi đề xuất gói mới; đặt trong ngày cho ngày đã có suất → `DUPLICATE_DAY`. |

---

## 4. Kiến trúc hệ thống

### 4.1. Tổng thể (Modular Monolith)

```mermaid
flowchart TB
  subgraph Client["Trình duyệt (mobile-first)"]
    UI["React + Vite + TypeScript<br/>Màn hình Quán · Người mua · Đồng hồ mô phỏng"]
  end
  subgraph Server["Một ứng dụng FastAPI (Docker)"]
    API["API v1<br/>(xác thực phiên, kiểm tra input, mã lỗi)"]
    subgraph Domain["Dịch vụ nghiệp vụ — nơi DUY NHẤT ghi dữ liệu"]
      CAT["Catalog & cài đặt món"]
      INV["Kho nguyên liệu (lô, FEFO)"]
      GB["Gom đơn (D)"]
      PRE["Đặt trước (B)"]
      COOK["Kế hoạch nấu (B)"]
      GH["Giờ vàng & đặt giữ (A)"]
      CLOSE["Đóng ngày & chỉ số"]
    end
    subgraph AICore["AI Core — hàm thuần, chỉ đọc input, trả output"]
      NLU["H · Hiểu tiếng Việt<br/>LLM + schema / dự phòng luật"]
      REC["G · Gợi ý<br/>E5 + lọc cứng + xếp hạng"]
      FC["D · Dự báo<br/>CatBoost phân vị + baseline"]
      SCN["Sinh kịch bản"]
      OPT["T · Tối ưu<br/>CP-SAT: gom đơn · nấu · gói bữa<br/>duyệt toàn bộ: giờ vàng · combo"]
    end
    SIM["Trình mô phỏng<br/>đồng hồ · thị trường · tác nhân<br/>(đọc Sự thật ẩn)"]
    ADP["Lớp Adapter dữ liệu<br/>(giả lập hôm nay → dữ liệu MoMo sau này)"]
  end
  DB[("PostgreSQL<br/>tham chiếu + dữ liệu theo phiên")]
  LLM["Dịch vụ LLM<br/>(structured output)"]

  UI <--> API
  API --> Domain
  Domain --> AICore
  Domain --> ADP --> DB
  SIM --> Domain
  SIM --> DB
  NLU -.-> LLM
```

### 4.2. Nguyên tắc phân lớp

1. **API** chỉ kiểm tra dữ liệu vào/ra và gọi dịch vụ; không chứa logic nghiệp vụ hay AI.
2. **Dịch vụ nghiệp vụ** là nơi duy nhất ghi dữ liệu, trong transaction, có kiểm tra quy tắc BR.
3. **AI Core** là hàm thuần: nhận input có cấu trúc, trả output có cấu trúc + `run_id`. Không truy cập DB, không có tác dụng phụ (trừ ghi log `ai_runs` do dịch vụ gọi thực hiện).
4. **Trình mô phỏng** là thành phần duy nhất đọc **Sự thật ẩn**; nó đóng vai thị trường và tác nhân, thao tác qua dịch vụ nghiệp vụ như một người dùng (nên cũng phải tuân thủ BR).
5. **Adapter** che giấu nguồn dữ liệu: hôm nay đọc bảng giả lập, sau này MoMo thay bằng nguồn thật.

### 4.3. Công nghệ

| Lớp | Công nghệ |
|---|---|
| Frontend | React, Vite, TypeScript, Tailwind CSS, TanStack Query |
| Backend | FastAPI, Pydantic, SQLAlchemy, Alembic |
| Cơ sở dữ liệu | PostgreSQL (SQLite cho chạy cục bộ) |
| Hiểu tiếng Việt | Gemini (structured output, mục 16.3) + bộ phân tích luật dự phòng |
| Gợi ý | `intfloat/multilingual-e5-small`: lúc chạy dùng ONNX Runtime int8 (mục 16.1), embedding món tính sẵn lúc build; cosine trên NumPy |
| Dự báo | CatBoost (MultiQuantile), baseline trung bình trượt |
| Tối ưu | Google OR-Tools CP-SAT |
| Triển khai | Một Docker image (frontend build tĩnh + FastAPI), HTTPS |

### 4.4. Lớp Adapter — chỗ MoMo gắn dữ liệu thật

| Adapter | Hôm nay (giả lập) | Khi MoMo triển khai (giả định, cần MoMo xác nhận) |
|---|---|---|
| `SalesHistorySource` | Bảng `sales_history` giả lập | Dữ liệu QR của MoMo chỉ có **số tiền và giờ**, không có từng món, không thấy tiền mặt và không thấy giờ hết hàng. Dữ liệu từng món đến từ: đơn trong app/QR thực đơn, và **số dư cuối ngày quán báo** (UC-M09) + kế hoạch nấu. Dữ liệu QR dùng cho tổng nhu cầu và tỉ lệ theo giờ; quán mới dùng mức trung bình theo loại món. Cần **sự đồng ý** của quán; dữ liệu thuộc về quán; gom đơn **không bao giờ** cho quán này thấy số lượng của quán khác |
| `MerchantCatalogSource` | Bảng `merchants`, `menu_items`, `recipes` | Hồ sơ đối tác MoMo + thực đơn quán khai báo |
| `SupplierSource` | Bảng `suppliers`, `supplier_offers`, giá bậc thang | **Đối tác B2B sẵn có** (đầu mối, nhà phân phối) — MoMo không tự làm nhà cung cấp. Lợi ích cho nhà cung cấp: khối lượng gộp, **đã trả trước** qua MoMo (không rủi ro công nợ), một lần đối soát; MoMo cung cấp thanh toán và (tầm nhìn) tài trợ vốn nhập hàng |
| `PaymentGateway` | "Thanh toán mô phỏng" (luôn thành công) | Thanh toán trước bằng ví MoMo cho suất đặt trước **và** cho nhóm đặt giữ giờ vàng (hoàn tiền tự động khi hết hạn giữ hoặc quán không giao được) |
| `WeatherCalendarSource` | Bảng `calendar_features` giả lập | Lịch, thời tiết thật |
| `BuyerProfileSource` | Người mua giả lập | Tài khoản MoMo (có đồng ý của người dùng) |

---

## 5. Use Case

### 5.1. Tác nhân (Actor)

| Actor | Mô tả | Ghi chú demo |
|---|---|---|
| **Người mua** | Sinh viên, nhân viên văn phòng trong cụm | Giám khảo đóng vai "Minh"; ~40 người mua là tác nhân mô phỏng |
| **Quán** | Tiểu thương đồ ăn | Giám khảo đóng vai "Cơm Tấm Cô Ba"; 7 quán là tác nhân mô phỏng |
| **Nhà cung cấp** | Đầu mối nguyên liệu (actor thụ động: nhận đơn, giao hàng) | Hoàn toàn mô phỏng, không có giao diện |
| **Đồng hồ hệ thống** | Kích hoạt các việc theo mốc giờ | Đồng hồ mô phỏng (mục 2.2) |
| **Giám khảo** | Người dùng thử | Tạo/đặt lại phiên, tua đồng hồ |

### 5.2. Sơ đồ Use Case tổng thể

![Sơ đồ Use Case tổng thể](img/usecase_overview.svg)

*Hình 5.2. Ba nhóm A, B, D và nhóm chung. Viền nét đứt = use case do Đồng hồ hệ thống kích hoạt. Chữ cái = mô-đun AI tham gia: H Hiểu tiếng Việt · G Gợi ý · D Dự báo · T Tối ưu.*

### 5.3. Bảng tổng hợp Use Case

AI tham gia: **H** = Hiểu tiếng Việt · **G** = Gợi ý · **D** = Dự báo · **T** = Tối ưu.

| Mã | Tên | Actor | Giai đoạn | AI | Ưu tiên |
|---|---|---|---|---|---|
| UC-C01 | Bắt đầu / đặt lại phiên | Giám khảo | bất kỳ | — | P0 |
| UC-C02 | Tua đồng hồ mô phỏng | Giám khảo | P0→P8 | — | P0 |
| UC-M01 | Cập nhật tồn nguyên liệu bằng câu nói | Quán | P0–P1 | H | P0 |
| UC-M02 | Cài đặt món & giá (p, p_pre, f, cap_pre) | Quán | P0 | — | P1 |
| UC-M03 | Xem & xác nhận nhu cầu nguyên liệu | Quán | P1 | D, T | P0 |
| UC-M04 | Xem kết quả gom đơn & tiết kiệm | Quán | P2–P8 | T | P0 |
| UC-M05 | Duyệt kế hoạch nấu | Quán | P4 | D, T | P0 |
| UC-M06 | Xác nhận người mua lấy suất (mã) | Quán | P5, P7 | — | P0 |
| UC-M07 | Báo số suất đang có bằng câu nói | Quán | P6 | H, T | P0 |
| UC-M08 | Duyệt & đăng giờ vàng | Quán | P6 | D, T | P0 |
| UC-M09 | Tổng kết ngày, xác nhận số dư bằng câu nói | Quán | P8 | H | P0 |
| UC-B01 | Lập gói bữa trưa bằng câu nói | Người mua | P0–P8 | H, G, T | P0 |
| UC-B02 | Sửa/hủy suất trước giờ khóa | Người mua | trước khóa | — | P1 |
| UC-B03 | Đặt trước trong ngày | Người mua | P2–P3 | H, G | P0 |
| UC-B04 | Tìm món giờ vàng bằng câu nói | Người mua | P7 | H, G, T | P0 |
| UC-B05 | Đặt giữ giờ vàng | Người mua | P7 | — | P0 |
| UC-B06 | Xem đơn, mã lấy món, tiết kiệm | Người mua | bất kỳ | — | P0 |
| UC-S01 | Khóa suất đặt trước đã qua giờ khóa | Đồng hồ | mỗi lần tua | — | P0 |
| UC-S01b | Dự báo, nhu cầu nguyên liệu ngày T | Đồng hồ | → P1 | D, T | P0 |
| UC-S02 | Chốt gom đơn & tối ưu | Đồng hồ | → P2 | T | P0 |
| UC-S03 | Nhận hàng, tạo lô | Đồng hồ | → P3 | — | P0 |
| UC-S04 | Xử lý "không đến lấy" lúc 13:30 | Đồng hồ | → P6 | — | P0 |
| UC-S05 | Hết hạn giữ chỗ | Đồng hồ | P7–P8 | — | P0 |
| UC-S06 | Đóng ngày, tổng kết, ghi dữ liệu | Đồng hồ | → P8 | — | P0 |
| UC-S07 | Tác nhân đặt trước trong ngày | Đồng hồ | → P3, → P4 | G | P0 |
| UC-S08 | Đóng đặt trong ngày, tính kế hoạch nấu | Đồng hồ | → P4 | D, T | P0 |
| UC-S09 | Tính đề xuất giờ vàng (mọi quán) | Đồng hồ | → P6 | D, T | P0 |
| UC-S10 | Mở ưu đãi, mô phỏng từng giờ giờ vàng | Đồng hồ | → P7a/b/c, → P8 | — | P0 |

### 5.4. Đặc tả chi tiết Use Case

> Mẫu: **Tiền điều kiện · Kích hoạt · Input · Luồng chính · Luồng thay thế/ngoại lệ · Output · Hậu điều kiện · Quy tắc liên quan**.

#### UC-C01 · Bắt đầu / đặt lại phiên
- **Tiền điều kiện:** không.
- **Kích hoạt:** giám khảo mở trang chủ, bấm "Trải nghiệm ngay"; hoặc bấm "Đặt lại phiên".
- **Luồng chính:** (1) Tạo `demo_sessions` với `seed` mặc định (hoặc seed ngẫu nhiên nếu giám khảo chọn "Phiên với seed ngẫu nhiên"), `phase = P0`, `sim_now = 2026-12-09T18:00+07:00`. (2) Sao chép dữ liệu khởi tạo theo phiên: lô nguyên liệu (tồn dự kiến cuối ngày T−1 của từng quán), suất đặt trước có sẵn của tác nhân (đã `held`), và `item_settings` theo công thức: `p = default_list_price_vnd`; `p_pre = ⌊0,9p⌋₁₀₀₀`; `f = ⌊0,6p⌋₁₀₀₀`; `cap_pre = ⌊0,5 × daily_cook_capacity / số món của quán⌋`; `golden_hour_enabled = true` (điều kiện an toàn do BR-04/BR-05 kiểm tra theo `hold_policy`). Người mua "Minh" của giám khảo **không** thuộc 40 tác nhân và không có đơn sẵn. (3) Đặt cookie phiên (httpOnly). (4) Hiển thị hướng dẫn 3 bước.
- **Ngoại lệ:** quá tải → báo "thử lại sau ít phút". Đặt lại chỉ xóa dữ liệu **của phiên hiện tại**.
- **Output:** `session_id` (trong cookie), trạng thái đồng hồ.
- **Hậu điều kiện:** phiên cô lập hoàn toàn với phiên khác.

#### UC-C02 · Tua đồng hồ mô phỏng
- **Kích hoạt:** bấm "Sang giai đoạn tiếp" hoặc chọn một giai đoạn phía sau.
- **Luồng chính:** (1) Lấy khóa phiên (luật 7). (2) Chạy lần lượt từng giai đoạn/bước bị đi qua (mục 2.2), theo thứ tự thời gian; sau mỗi giai đoạn cập nhật `sim_now`, `phase`, `step`. (3) Nếu **đang ở hoặc vừa bước vào** P1/P4/P6 mà M01 còn quyết định chưa có (định nghĩa ở luật 4) và không có `approvals` phù hợp → dừng, trả `status = "stopped"` (luật 4). (4) Trả danh sách việc đã chạy và thông báo mới.
- **Ngoại lệ:** một việc lỗi → dừng tại giai đoạn cuối cùng đã hoàn tất (mỗi giai đoạn một transaction), trả `JOB_FAILED` (500) kèm `phase_reached`.
- **Cờ đang tua:** đầu lời gọi, trong một transaction khóa độc quyền dòng phiên, kiểm tra `from_phase/from_step` rồi đặt `advancing = true`, `advancing_since = giờ thật`; mỗi giai đoạn sau đó (transaction riêng) kiểm tra lại đúng giai đoạn nó chờ; cuối lời gọi (kể cả khi lỗi) đặt `advancing = false`. Trong lúc `advancing = true`, mọi thao tác ghi khác và lời gọi tua khác nhận `PHASE_NOT_ALLOWED`. `advancing_since` được làm mới sau **mỗi** giai đoạn hoàn tất (nhịp tim); cờ không được làm mới quá 2 phút (tiến trình chết) mới được coi là hết hiệu lực và tự xóa.
- **Quy tắc:** chỉ đi tới.

#### UC-M01 · Cập nhật tồn nguyên liệu bằng câu nói
- **Tiền điều kiện:** P0 hoặc P1; ở P3 chỉ cho quán không có đơn nguyên liệu trong chu kỳ (nhập lượng tự mua — BR-15, BR-23).
- **Input:** câu nói, ví dụ "còn 2 ký sườn, 5 ký gạo, trứng còn 30 quả".
- **Luồng chính:** (1) H phân tích → bản nháp `[{tên gốc, ingredient_id, số lượng, đơn vị gốc}]` + các mục chưa khớp. (2) Hiển thị bản nháp để quán sửa. (3) Quán bấm xác nhận. (4) Dịch vụ kho đưa tồn về đúng số đã xác nhận, lý do `manual_adjust`: **giảm** → trừ dần các lô theo FEFO; **tăng** → tạo một lô mới với `received_date` = ngày mô phỏng hiện tại, hạn theo BR-16, `total_cost_vnd = ⌊lượng tăng × price_per_pack_vnd / pack_size⌋` theo bậc 1 của chào hàng có **giá rẻ nhất trên một đơn vị gốc** (price_per_pack_vnd / pack_size) cho nguyên liệu đó.
- **Ngoại lệ:** tên không khớp danh mục → hỏi chọn; đơn vị không quy đổi được → hỏi lại; LLM lỗi → bộ phân tích dự phòng (có nhãn); số âm → từ chối.
- **Output:** tồn nguyên liệu mới; nếu đang ở P1: nhu cầu nguyên liệu của quán được tính lại và xác nhận cũ bị xóa. **Quy tắc:** Q5, BR-16, BR-23.

#### UC-M02 · Cài đặt món & giá
- **Tiền điều kiện:** chỉ P0 (trước khi dự báo và nhu cầu nguyên liệu được tính ở P1; ngoài P0 → `PHASE_NOT_ALLOWED`).
- **Input:** theo món: `p, p_pre, f, cap_pre, golden_hour_enabled`; theo quán: `auto_standalone_if_unconfirmed` (bảng `merchant_settings`).
- **Luồng chính:** kiểm tra BR-01 và BR-07 (`cap_pre` ≥ số suất đã nhận; `Σ cap_pre` ≤ sức nấu); lưu vào `item_settings` của phiên.
- **Ngoại lệ:** vi phạm BR-01 → từ chối, nêu trường lỗi. Đổi giá không ảnh hưởng suất đã đặt (giữ giá tại lúc đặt).

#### UC-M03 · Xem & xác nhận nhu cầu nguyên liệu (D)
- **Tiền điều kiện:** P1 (sau UC-S01b).
- **Input hệ thống:** suất đặt trước đã khóa ngày T; dự báo khách vãng lai và đặt trong ngày; BOM; tồn còn hạn tại T; mức phục vụ α.
- **Luồng chính:** (1) Hiển thị theo nguyên liệu: `nhu cầu tối thiểu`, `nhu cầu đề xuất (theo α)`, `tồn còn hạn`, `cần mua`. (2) Quán có thể đổi α hoặc sửa số cần mua. (3) Quán chọn một trong hai: **xác nhận cả danh sách và tham gia gom đơn** (ghi `need_confirmed` cho mọi dòng trong một transaction) hoặc **tự mua riêng theo đề xuất**; lựa chọn ghi vào `groupbuy_participation`.
- **Ngoại lệ:** số xác nhận < nhu cầu tối thiểu → từ chối (BR-13). **Cảnh báo** (không chặn) khi: Σ_{j cần lạnh} (tồn + cần mua) × `storage_g_per_unit` > `cold_storage_g`; hoặc chi phí mua riêng ước tính (T2a **không chia hạn mức**, vì hạn mức chỉ tính lúc 20:00) > `ingredient_budget_vnd` của quán. α chọn **một giá trị cho cả quán**.
- **Output:** `groupbuy_participation` và (nếu gom đơn) `groupbuy_needs.need_confirmed`. **Quy tắc:** BR-13, BR-15.

#### UC-M04 · Xem kết quả gom đơn
- **Tiền điều kiện:** P2 trở đi. Quán chọn mua riêng cũng xem được: các dòng mua `standalone` của quán và dòng tổng kết (`group_cost = standalone_cost`, tiết kiệm 0).
- **Output:** danh sách nguyên liệu nhận, nhà cung cấp, số gói, đơn giá bậc, chi phí phân bổ, **chi phí nếu mua riêng**, **tiết kiệm**, lời giải thích (mẫu câu).
- **Quy tắc:** BR-14 (tiết kiệm ≥ 0 luôn đúng).

#### UC-M05 · Duyệt kế hoạch nấu (B)
- **Tiền điều kiện:** P4.
- **Input hệ thống:** suất đặt trước đã khóa `Lᵢ`; kịch bản nhu cầu vãng lai; tồn nguyên liệu; sức nấu; giá; chi phí nguyên liệu/suất.
- **Luồng chính:** (1) Hiển thị đề xuất `cᵢ` cho từng món kèm: suất đặt trước, khoảng dự báo vãng lai (P10–P90), dư kỳ vọng, lãi kỳ vọng. (2) Quán sửa (trong giới hạn) và duyệt **cả kế hoạch một lần** (mọi món của quán trong một lời gọi, một transaction). (3) Dịch vụ kiểm tra **đồng thời**: `Lᵢ ≤ c_Lᵢ ≤ Lᵢ + P90(W_Lᵢ)` và `0 ≤ c_Dᵢ ≤ P90(W_Dᵢ)` với mọi i, `Σᵢ BOMᵢⱼ·(c_Lᵢ + c_Dᵢ) ≤ Inv_j(T)` với mọi j, `Σᵢ (c_Lᵢ + c_Dᵢ) ≤ daily_cook_capacity`; đạt thì nấu **mẻ trưa** ngay (trừ nguyên liệu FEFO `Σ BOM × c_L`, ghi `cooked` mẻ trưa), mẻ chiều được giữ chỗ nguyên liệu và tự nấu lúc 16:00 (UC-S09); không đạt thì không ghi gì và chỉ ra ràng buộc bị vi phạm. Không có duyệt từng món riêng lẻ.
- **Ngoại lệ:** sửa `c_Lᵢ < Lᵢ` → từ chối; thiếu nguyên liệu → từ chối, chỉ ra nguyên liệu thiếu; solver `INFEASIBLE` — không thể xảy ra khi BR-07, BR-09, BR-13, BR-15, BR-23 được giữ (vì `cᵢ = Lᵢ` luôn là nghiệm); nếu xảy ra thì là lỗi hệ thống → ghi log, báo lỗi, không ghi dữ liệu.
- **Quy tắc:** BR-06, BR-09, BR-16, BR-24.

#### UC-M06 · Xác nhận người mua lấy suất
- **Input:** mã lấy món 6 ký tự.
- **Luồng chính:** tìm đơn (suất đặt trước hoặc nhóm đặt giữ) của quán, ở trạng thái hợp lệ, trong khung giờ → chuyển `picked_up` (nhóm đặt giữ: mọi dòng cùng lúc).
- **Ngoại lệ:** sai mã, ngoài khung giờ, đã hết hạn → báo lỗi tương ứng.

#### UC-M07 · Báo số suất đang có (A)
- **Tiền điều kiện:** P6.
- **Input:** câu nói "cơm sườn còn 14, bì chả còn 6"; hệ thống hiển thị kèm **số dự kiến** theo sổ sách.
- **Luồng chính:** H phân tích → bản nháp → quán xác nhận → ghi `stock_checkpoints`. Số báo là **số suất mẻ chiều đang có tại quán** (mẻ trưa đã hết hạn giữ lúc 16:00), gồm cả suất của ưu đãi giờ vàng chưa lấy; vì vậy `expected_on_hand = free_stock + open_preorders + open_gh` và sau khi ghi, `free_stock = số báo − open_preorders − open_gh` (chênh lệch ghi thành `count_adjust`). T4 chạy lại với tồn tự do mới (UC-M08) **chỉ cho món chưa có ưu đãi đang hoạt động**; món đã đăng giữ nguyên đề xuất `published` (số suất đã đăng không đổi, phần chênh lệch nằm ở tồn tự do).
- **Ngoại lệ:** số báo < `open_preorders + open_gh` → `COUNT_BELOW_RESERVED`, yêu cầu kiểm lại.

#### UC-M08 · Duyệt & đăng giờ vàng (A)
- **Tiền điều kiện:** P6, có đề xuất (UC-M07 xong hoặc dùng số dự kiến); món **đủ điều kiện giờ vàng theo BR-04** (`golden_hour_enabled = true`, `window_end > 18:00`, `⌊0,8p⌋₁₀₀₀ ≥ f`).
- **Luồng chính:** (1) Hiển thị cho từng món: tồn tự do R, phương án đề xuất (k suất, giá g), 2–3 phương án khác và "không mở", với doanh thu kỳ vọng và số suất bỏ kỳ vọng. (2) Quán chọn/sửa k (0 ≤ k ≤ R) và g (trong tập BR-02). (3) Tick xác nhận an toàn thực phẩm. (4) Đăng → `golden_hour_offers` `published`; k suất chuyển từ tồn tự do sang ưu đãi.
- **Ngoại lệ:** g ngoài tập cho phép (`INVALID_PRICE_LEVEL`), k > R (`QTY_EXCEEDS_STOCK`), chưa tick an toàn (`SAFETY_NOT_ATTESTED`) → từ chối. Mỗi lần quán báo lại số suất (UC-M07), T4 **chạy lại** và tạo `rec_id` mới cho các món chưa có ưu đãi đang hoạt động; đăng bằng `rec_id` cũ → `STALE_RECOMMENDATION`. Chọn **"Không mở"** (API `…/recommendations/{rec_id}/decline`) → không tạo ưu đãi, ghi `decision = declined`; đăng thành công → `decision = published`.
- **Hủy ưu đãi (quán):** chỉ hủy được ưu đãi **trong P6** (trước khi khung giờ vàng mở); hủy → ghi `gh_return` = `qty_remaining` (nếu > 0), đặt `qty_remaining = 0`, đề xuất của ưu đãi đó chuyển `superseded` và **T4 chạy lại** cho món đó (đề xuất mới `pending`) — muốn đăng lại thì đăng theo đề xuất mới. Vì giờ vàng chỉ mở từ 18:00 (P7), lúc hủy chưa thể có nhóm đặt giữ nào.
- **Quy tắc:** BR-02, BR-04, BR-05, BR-19.

#### UC-M09 · Tổng kết ngày
- **Tiền điều kiện:** P8.
- **Output:** suất nấu, bán theo kênh, bỏ đi; doanh thu theo kênh; chi phí nguyên liệu; lãi gộp; tiết kiệm gom đơn; **so sánh với cách làm thông thường (mô phỏng)**.
- **Đối soát cuối ngày:** khi vào P8, UC-S06 ghi `day_close` ở trạng thái `provisional` và **chưa** ghi sự kiện bỏ. Quán báo số dư bằng câu nói (H2) hoặc bấm "Đúng như sổ" → trong **một transaction**: ghi `stock_checkpoints` (`context = end_of_day`); ghi `count_adjust = số báo − free_stock`; ghi sự kiện `discard = số báo`; cập nhật `day_close` sang `final`. Bước đối soát này được miễn kiểm tra `free_stock ≥ 0` vì nó đặt lại tồn theo số đếm thực tế. Nếu chưa đối soát, tổng kết hiển thị bản tạm theo sổ và ghi rõ "chưa đối soát". Số dư cuối ngày cũng là nguồn dữ liệu chính khi MoMo triển khai thật.

#### UC-B01 · Lập gói bữa trưa bằng câu nói (B)
- **Input:** câu nói, ví dụ "Tuần này ăn trưa khoảng 35k một bữa, không cay, đừng lặp món, gần cổng B".
- **Luồng chính:** (1) H → intent (ngân sách/bữa, ràng buộc, sở thích, ngày). Thiếu ngân sách → hỏi lại 1 câu. (2) Xác định các ngày còn đặt được (trước giờ khóa của từng ngày), tối đa 5 ngày làm việc. (3) G → điểm phù hợp từng món ứng viên. (4) T → gói bữa (mục 7.8). (5) Hiển thị gói, mỗi ngày kèm lý do và giá. (6) Người mua xác nhận → tạo suất đặt trước `held` (trừ sức chứa nguyên tử), thanh toán mô phỏng.
- **Ngoại lệ:** ngày không có món hợp lệ → để trống ngày đó, nêu lý do; **mọi ngày đều trống** → không cho xác nhận (`EMPTY_PLAN`), gợi ý nới ngân sách/ràng buộc; xác nhận là **tất cả hoặc không**: nếu bất kỳ ngày nào đã đổi giá, hết sức chứa, đã qua giờ khóa (`sim_now ≥ ngày đó − 1 ngày, 19:00`), hoặc người mua đã có suất cho ngày đó (BR-26) → `PROPOSAL_CONFLICT` kèm `conflicts[{date, reason}]`, không ghi gì, người mua đề xuất lại; gửi trùng → idempotency (BR-25).
- **Quy tắc:** BR-07, BR-08, BR-12, BR-17, BR-18, BR-25, BR-26.

#### UC-B02 · Sửa/hủy suất trước giờ khóa
- Chỉ khi `sim_now < ngày phục vụ − 1 ngày, 19:00`. Hủy → `cancelled`, trả sức chứa.
- **Sửa** = đổi sang món khác cho cùng ngày (số lượng luôn 1): thực hiện như hủy + đặt mới trong một transaction (suất mới mang `idempotency_key` = `Idempotency-Key` của yêu cầu PATCH, không dùng khóa suy ra từ gói), kiểm tra lại giá (BR-18) và sức chứa (BR-07) của món mới; thất bại → giữ nguyên suất cũ.

#### UC-B03 · Đặt trước trong ngày (B)
- **Tiền điều kiện:** P2 hoặc P3.
- **Luồng chính:** câu nói → H → G (chỉ món của ngày T còn nhận đặt) → người mua chọn (gửi kèm `expected_unit_price_vnd`) → kiểm tra giá (BR-18), BR-07 **và** BR-09 nguyên tử → tạo suất `locked`.
- **Ngoại lệ:** BR-09 không thỏa → "Quán đã đủ nguyên liệu cho số suất hiện tại", gợi ý món khác. Người mua đã có suất cho ngày T (BR-26) → `DUPLICATE_DAY`.

#### UC-B04 · Tìm món giờ vàng bằng câu nói (A)
- **Tiền điều kiện:** P7.
- **Input:** "tối nay 2 người, 80k, không cay".
- **Luồng chính:** (1) H → intent (số người N, ngân sách tổng B, ràng buộc). (2) Lọc cứng: ưu đãi đang mở, còn đủ suất, ràng buộc an toàn. (3) G → điểm. (4) T → tối đa 3 **combo** N suất cùng một quán, tổng ≤ B (mục 7.9). (5) Hiển thị kèm lý do, giá gốc, giá giờ vàng, tiết kiệm.
- **Ngoại lệ:** không có kết quả → nói rõ ràng buộc nào loại hết và gợi ý nới (ví dụ tăng ngân sách).

#### UC-B05 · Đặt giữ giờ vàng
- **Luồng chính:** người mua chọn một combo → trong **một transaction**: kiểm tra lại giá và số suất của từng dòng (BR-18), trừ nguyên tử `qty_remaining` của mọi dòng → tạo `reservation_groups` `held` (một mã lấy món, một hạn giữ — BR-11) và các `reservation_lines`.
- **Ngoại lệ:** một dòng không đủ suất → hủy cả nhóm, không trừ gì (BR-22), đề xuất combo kế tiếp; giá đổi → yêu cầu xác nhận lại.
- **Hủy:** người mua hủy nhóm `held` → `cancelled`, trả mọi dòng về ưu đãi (giống hết hạn).

#### UC-B06 · Xem đơn & tiết kiệm
- Danh sách suất đặt trước, đặt giữ, trạng thái, mã lấy món; tổng tiền tiết kiệm (so với giá niêm yết) và số suất giờ vàng đã mua ("đã cứu").
- Nút **"Tôi đã đến lấy (mô phỏng)"**: nếu đơn thuộc quán do tác nhân mô phỏng điều khiển, tác nhân quán xác nhận ngay; nếu đơn thuộc quán M01 (vai quán của giám khảo), phải chuyển sang vai quán và nhập mã (UC-M06). Chỉ dùng được trong khung giờ lấy món. API: `/buyer/orders/{id}/self-pickup`.

#### UC-S01 … UC-S06 (việc của đồng hồ)

| Mã | Khi | Việc | Quy tắc |
|---|---|---|---|
| UC-S01 | **mỗi lần tua** | Khóa (`held` → `locked`) mọi suất có `ngày phục vụ − 1 ngày, 19:00 ≤ sim_now` (ngày T khi vào P1; các ngày sau T khi đồng hồ vượt mốc khóa của chúng) | BR-08 |
| UC-S01b | **chỉ khi vào P1** | Chạy dự báo ngày T; tính nhu cầu nguyên liệu mọi quán; tác nhân mô phỏng tự xác nhận | BR-13 |
| UC-S02 | vào P2 | Chia hạn mức hàng nhà cung cấp (7.6); giải mua riêng T2a cho mọi quán; giải gom đơn T2 cho quán tham gia; quán không tham gia mua theo nghiệm T2a; ghi dòng mua, phân bổ, tổng kết | BR-14, BR-15 |
| UC-S03 | vào P3 | Tạo lô nguyên liệu từ **mọi** dòng phân bổ (gom đơn và mua riêng), cấp `seq` theo thứ tự `(merchant_id, ingredient_id, đơn giá trên đơn vị gốc tăng dần, supplier_id)`; loại lô hết hạn trước ngày T | BR-16 |
| UC-S04 | lúc 13:30 | Suất `locked` chưa lấy → `no_show`, trả tồn tự do | BR-10 |
| UC-S05 | mỗi bước giờ trong P7, và P8 | Nhóm đặt giữ quá hạn → `expired`, trả mọi dòng về ưu đãi | BR-11, BR-22 |
| UC-S06 | vào P8, sau khi mô phỏng 20:00–21:00 | Theo thứ tự: (1) hết hạn mọi nhóm `held`, trả dòng về ưu đãi; (2) đóng ưu đãi (`closed`), ghi `gh_return` = `qty_remaining` (ưu đãi → tồn tự do), đặt `qty_remaining = 0`; (3) ghi `day_close` **tạm** (`provisional`, số bỏ = `free_stock` theo sổ); chạy so sánh mô phỏng. Số bỏ chính thức được chốt khi quán đối soát (UC-M09); (4) với quán do tác nhân điều khiển (M02–M08), tự đối soát ngay: ghi `stock_checkpoints` (`source = agent`, số báo = `free_stock`), sự kiện `discard`, `day_close` → `final`. **Không** ghi vào bảng tham chiếu `sales_history` (mục 8.1) | BR-20 |
| UC-S07 | vào P3 và vào P4 | Tác nhân người mua đặt trong ngày cho khoảng 20:00–06:00 (vào P3) và 06:00–10:00 (vào P4), qua dịch vụ UC-B03 (mục 10.4) | BR-07, BR-09, BR-26 |
| UC-S08 | vào P4 | Đóng đặt trong ngày; tính `kappa_vnd`; chạy T3 cho mọi quán; tác nhân quán duyệt kế hoạch | BR-06, BR-24 |
| UC-S09 | vào P6 (16:00) | Theo thứ tự: (1) bỏ phần mẻ trưa còn lại (hết thời hạn giữ, `discard` mẻ trưa); (2) nấu mẻ chiều theo kế hoạch đã duyệt (trừ nguyên liệu FEFO, `cooked` mẻ chiều); (3) chạy T4 cho mọi món đủ điều kiện, với R = tồn tự do **mẻ chiều**; tác nhân quán đăng theo đề xuất | BR-04, BR-20, BR-27 |
| UC-S10 | vào P7 và mỗi bước giờ, vào P8 | Mở các ưu đãi đã đăng lúc 18:00; mỗi bước: khách vãng lai, khách giờ vàng của tác nhân, lấy món, hết hạn giữ chỗ (luật 5 mục 2.2) | BR-05, BR-11 |

---

## 6. Workflow

### 6.1. Workflow một ngày (ba làn)

![Workflow một ngày](img/workflow_one_day.svg)

*Hình 6.1. Một ngày phục vụ T theo ba làn. Màu viền = hướng (D cam · B xanh · A hồng). Mũi tên nét đứt = dữ liệu ngày T quay về làm dự báo cho ngày T+1.*

### 6.2. Sequence — D: Đi chợ chung (T−1 19:00 → T 06:00)

```mermaid
sequenceDiagram
  autonumber
  participant CLK as Đồng hồ
  participant PRE as Dịch vụ Đặt trước
  participant GB as Dịch vụ Gom đơn
  participant AI as AI Core (D, T)
  participant Q as Quán
  participant NCC as Nhà cung cấp (mô phỏng)
  CLK->>PRE: 19:00 khóa suất ngày T
  PRE-->>GB: Lᵢ đã khóa (mỗi quán, mỗi món)
  GB->>AI: dự báo vãng lai + đặt trong ngày (≤ T−2)
  AI-->>GB: phân vị P10/P50/P75/P90 + kịch bản
  GB->>GB: nhu cầu nguyên liệu = phân vị α của Σ BOM × (L + kịch bản) − tồn còn hạn
  GB-->>Q: nhu cầu tối thiểu / đề xuất
  Q->>GB: xác nhận (≥ tối thiểu)
  CLK->>GB: 20:00 chốt chu kỳ
  GB->>AI: bài toán mua riêng T2a (từng quán, theo hạn mức hàng)
  AI-->>GB: chi phí mua riêng Cₘ
  GB->>AI: bài toán gom đơn + ràng buộc chi phí ≤ Cₘ
  AI-->>GB: số gói, bậc giá, phân bổ, trạng thái solver
  GB->>NCC: đơn gom
  GB-->>Q: phân bổ + tiết kiệm + giải thích
  CLK->>GB: 06:00 giao hàng
  GB->>GB: tạo lô nguyên liệu (hạn dùng theo BR-16)
```

### 6.3. Sequence — B: Gói bữa trưa và kế hoạch nấu

```mermaid
sequenceDiagram
  autonumber
  participant U as Người mua
  participant API as API
  participant AI as AI Core (H, G, T)
  participant PRE as Dịch vụ Đặt trước
  participant COOK as Dịch vụ Kế hoạch nấu
  participant Q as Quán
  U->>API: "ăn trưa 35k/bữa, không cay, đừng lặp món"
  API->>AI: H: trích xuất intent
  AI-->>API: intent hợp lệ (schema)
  API->>PRE: món ứng viên còn sức chứa, đúng ngày
  API->>AI: G tính điểm phù hợp, T lập gói 5 ngày
  AI-->>API: gói đề xuất + lý do
  U->>API: xác nhận (idempotency_key)
  API->>PRE: trừ sức chứa nguyên tử, tạo suất "held"
  Note over PRE: T−1 19:00 → "locked"
  Note over COOK: T 10:00
  COOK->>AI: T: kế hoạch nấu (L, kịch bản vãng lai, nguyên liệu)
  AI-->>COOK: cᵢ đề xuất + dư/lãi kỳ vọng
  COOK-->>Q: hiển thị đề xuất
  Q->>COOK: duyệt
  COOK->>COOK: trừ nguyên liệu FEFO, ghi suất đã nấu
```

### 6.4. Sequence — A: Giờ vàng

```mermaid
sequenceDiagram
  autonumber
  participant Q as Quán
  participant GH as Dịch vụ Giờ vàng
  participant AI as AI Core (H, D, T, G)
  participant U as Người mua
  Q->>GH: 16:00 "cơm sườn còn 14"
  GH->>AI: H: phân tích câu nói
  AI-->>GH: bản nháp → Q xác nhận
  GH->>AI: T: tối ưu (R, kịch bản nhu cầu sau 16:00, mức giá hợp lệ)
  AI-->>GH: k*, g* + các phương án
  Q->>GH: chọn/sửa, tick an toàn, đăng
  GH->>GH: k suất: tồn tự do → ưu đãi (18:00–21:00)
  U->>GH: 18:xx "2 người, 80k, không cay"
  GH->>AI: H → G → T (combo)
  AI-->>U: tối đa 3 combo + lý do + tiết kiệm
  U->>GH: đặt giữ (idempotency_key)
  GH->>GH: kiểm tra giá, trừ nguyên tử, giữ 30 phút
  Q->>GH: xác nhận mã lấy món
```

### 6.5. Máy trạng thái

**Suất đặt trước (`preorders.status`)**

```mermaid
stateDiagram-v2
  [*] --> held: tạo từ gói (trước khóa)
  [*] --> locked: đặt trong ngày (khóa ngay)
  held --> cancelled: người mua hủy (trước T−1 19h00)
  held --> locked: T−1 19h00
  locked --> picked_up: quán xác nhận mã (11h00–13h30)
  locked --> no_show: 13h30 chưa lấy
  picked_up --> [*]
  no_show --> [*]
  cancelled --> [*]
```

**Chu kỳ gom đơn (`groupbuy_cycles.status`)**

```mermaid
stateDiagram-v2
  [*] --> collecting: T−1 19h00
  collecting --> solved: 20h00 giải xong (OPTIMAL/FEASIBLE)
  collecting --> fallback_standalone: solver lỗi/hết giờ → ai cũng mua riêng
  solved --> ordered: gửi đơn nhà cung cấp
  fallback_standalone --> ordered
  ordered --> delivered: T 06h00
  delivered --> [*]
```

**Ưu đãi giờ vàng (`golden_hour_offers.status`)** và **Nhóm đặt giữ (`reservation_groups.status`)**

```mermaid
stateDiagram-v2
  state "Ưu đãi" as O {
    [*] --> published: quán đăng (≤ 18h00)
    published --> sold_out: qty_remaining = 0
    sold_out --> published: nhóm đặt giữ hết hạn hoặc bị hủy → trả suất
    published --> cancelled: quán hủy (chỉ trong P6) → trả qty_remaining về tồn tự do
    published --> closed: hết giờ vàng
    sold_out --> closed: hết giờ vàng
  }
  state "Nhóm đặt giữ (combo)" as R {
    state "held" as res_held
    state "picked_up" as res_picked
    state "expired" as res_expired
    state "cancelled" as res_cancelled
    [*] --> res_held: đặt giữ
    res_held --> res_picked: quán xác nhận mã
    res_held --> res_expired: quá hạn giữ
    res_held --> res_cancelled: người mua hủy
  }
```

---

## 7. AI Core: Input · Xử lý · Output

### 7.1. Danh mục mô-đun

| Mã | Mô-đun | Kỹ thuật | Dùng ở UC |
|---|---|---|---|
| H1 | Hiểu nhu cầu người mua | LLM + JSON Schema + Pydantic; dự phòng luật | B01, B03, B04 |
| H2 | Hiểu câu nói của quán | LLM + JSON Schema; khớp tên bằng E5 + chuẩn hóa | M01, M07, M09 |
| G1 | Gợi ý & xếp hạng | Lọc cứng → E5 cosine → điểm tổng hợp | B01, B03, B04 |
| D1 | Dự báo nhu cầu vãng lai | CatBoost MultiQuantile (mô hình chung) + baseline | S01b, M03, S08, M05, S09, M08 |
| D2 | Dự báo đặt trong ngày | Trung bình 7 ngày + phân phối Poisson | S01b, M03 |
| SG | Sinh kịch bản | Lấy mẫu nghịch đảo từ hàm phân vị | S01b, M03, S08, M05, S09, M08 |
| T1 | Nhu cầu nguyên liệu | Phân vị α trên kịch bản (không cần solver) | S01b, M03 |
| T2 | Gom đơn | CP-SAT (MILP) có ràng buộc công bằng | S02 |
| T3 | Kế hoạch nấu | CP-SAT, tối đa lãi kỳ vọng nhiều kịch bản | S08, M05 |
| T4 | Giờ vàng | Duyệt toàn bộ (chính xác) k × mức giá | S09, M07, M08 |
| T5 | Gói bữa trưa | CP-SAT gán món cho ngày | B01 |
| T6 | Combo giờ vàng | Duyệt toàn bộ trên top-10 ứng viên | B04 |

Mọi mô-đun trả kèm: `run_id`, `module`, `model_version`, `status`, `latency_ms`, `fallback_used`.

### 7.2. H1 — Hiểu nhu cầu người mua

- **Input:** `{text: string (≤ 500 ký tự), screen: "meal_plan" | "same_day" | "golden_hour"}`. Màn hình quyết định ngữ cảnh — LLM **không** đoán người dùng đang ở luồng nào.
- **Output (schema):**

```json
{
  "people": 2,
  "budget_total_vnd": 80000,
  "budget_per_meal_vnd": null,
  "days": null,
  "must": { "not_spicy": true, "vegetarian": null, "exclude_allergens": [] },
  "prefer": { "keywords": ["cơm"], "categories": [], "near": false },
  "avoid_keywords": [],
  "variety": null,
  "missing_fields": [],
  "clarification_question": null
}
```

- **Định nghĩa trường:**

| Trường | Kiểu | Ý nghĩa |
|---|---|---|
| people | int 1–10 \| null | Số suất cần (giờ vàng). Gói bữa trưa luôn 1 suất/ngày. |
| budget_total_vnd | int \| null | Ngân sách tổng cho cả combo (giờ vàng). |
| budget_per_meal_vnd | int \| null | Ngân sách mỗi bữa (gói, đặt trong ngày). |
| days | list[enum mon…fri] \| null | Các thứ muốn đặt trong gói; null = 5 ngày làm việc kế tiếp, **bỏ** ngày `calendar_features.is_holiday`. |
| must.not_spicy / must.vegetarian | bool \| null | Ràng buộc cứng (BR-17); null = không yêu cầu. |
| must.exclude_allergens | list[enum dị ứng] | Ràng buộc cứng. |
| prefer.keywords | list[str] | Sở thích mềm, khớp nếu từ khóa (đã bỏ dấu, chữ thường) xuất hiện trong tên/thẻ/mô tả món. |
| prefer.categories | list[enum loại hình] | Sở thích mềm, khớp `menu_items.category`. |
| prefer.near | bool | "gần", "đi bộ" → true; khớp nếu `walk_distance_m ≤ 300`. |
| avoid_keywords | list[str] | Ràng buộc cứng: món chứa từ khóa bị loại. |
| variety | enum {no_repeat_plan} \| null | "không lặp món" → no_repeat_plan (cả gói); null → không lặp trong 3 vị trí liên tiếp của gói. |

`Uᵢ` (mục 7.4) = số tiêu chí mềm khớp / số tiêu chí mềm có mặt (keywords tính chung là **một** tiêu chí: khớp nếu ít nhất một từ khóa khớp); không có tiêu chí mềm → `Uᵢ = 1`.

- **Quy tắc trích xuất:** chỉ điền điều người dùng nói hoặc suy ra trực tiếp ("80k" → 80000; "hai đứa" → 2). Không tự thêm sở thích. "80k cho 2 người" là **ngân sách tổng**. Thiếu trường bắt buộc của màn hình → `missing_fields` + một câu hỏi lại.
- **Trường bắt buộc:** `meal_plan` cần `budget_per_meal_vnd`; `same_day` không bắt buộc trường nào (thiếu ngân sách → bỏ bộ lọc ngân sách, có ghi chú); `golden_hour`: `people` mặc định 1 nếu không nói, `budget_total_vnd` thiếu → không giới hạn, có ghi chú.
- **Kiểm tra sau LLM (áp dụng cả cho bộ phân tích dự phòng):** Pydantic; tiền > 0 và ≤ 5.000.000; `people` 1–10; dị ứng thuộc danh mục cố định {đậu phộng, hải sản, sữa, trứng, gluten, đậu nành}. Giá trị ngoài khoảng (ví dụ "0 người", "15 người") → đặt `null`, thêm vào `missing_fields` và trả `needs_clarification` với câu hỏi lại; không chạy G/T khi còn trường bắt buộc thiếu. Câu không hiểu được (tiếng nước ngoài, vô nghĩa) → `needs_clarification` với ví dụ câu mẫu.
- **Thất bại:** sai schema → thử lại 1 lần; vẫn sai hoặc LLM lỗi/hết giờ (5 s) → **bộ phân tích luật** (regex số tiền "35k", "35 nghìn"; số người; từ khóa "không cay", "chay"…) với `fallback_used = true`, hiển thị nhãn "chế độ dự phòng".

### 7.3. H2 — Hiểu câu nói của quán

- **Input:** `{text, context: "ingredient_stock" | "afternoon_16h" | "end_of_day", merchant_id}` (hai giá trị sau trùng với `stock_checkpoints.context`).
- **Output:** `{items: [{raw_name, matched_id | null, match_score, quantity, unit_raw, quantity_base | null}], unmatched: [...], needs_confirmation: true}`.
- **Khớp tên:** chuẩn hóa (bỏ dấu, chữ thường) → khớp chính xác bí danh; nếu không, cosine **thô** (vector E5 đã chuẩn hóa độ dài, chưa đổi thang) với danh mục của quán; chấp nhận khi cosine top-1 ≥ 0,88 **và** hơn top-2 ít nhất 0,02, ngược lại `matched_id = null` và hỏi lại. Ngưỡng là giá trị mặc định, hiệu chỉnh trên bộ câu thử giả lập trước khi phát hành.
- **Quy đổi đơn vị:** ký/kg → ×1000 g; lạng → ×100 g; lít → ×1000 ml (chỉ khi `base_unit` tương ứng là g hoặc ml). Từ đếm (quả/cái/hộp/suất) chỉ quy đổi thành số nguyên khi `base_unit = cai`; với nguyên liệu tính theo g/ml thì `quantity_base = null` và hỏi lại (ví dụ "2 hộp sữa" → hỏi "mỗi hộp bao nhiêu ml?"). Không quy đổi được → `quantity_base = null`, hỏi lại.
- **Luôn** cần quán xác nhận trước khi ghi (Q5).

### 7.4. G1 — Gợi ý & xếp hạng

- **Input:** intent (H1), danh sách ứng viên từ dịch vụ nghiệp vụ (đã đúng ngữ cảnh: món nhận đặt trước / ưu đãi đang mở), mỗi ứng viên gồm thuộc tính món, giá áp dụng, giá niêm yết, số lượng còn.
- **Bước 1 — Lọc cứng (bắt buộc, theo thứ tự, ghi lý do loại):**
  1. Giá áp dụng ≤ ngân sách một suất (gói/đặt trong ngày) — với combo, kiểm tra ở T6.
  2. Còn hàng: với gói/đặt trong ngày còn ≥ số suất cần; với combo giờ vàng chỉ cần `qty_remaining ≥ 1` (T6 tự ghép số lượng).
  3. Ràng buộc an toàn/dị ứng (BR-17: `null` → loại).
  4. Từ khóa cần tránh xuất hiện trong tên/thẻ món → loại.
- **Bước 2 — Điểm:**
  - `Rᵢ = (cos(e_q, eᵢ) + 1) / 2`, trong đó `e_q` = E5("query: " + từ khóa ưa thích + văn bản gốc), `eᵢ` = E5("passage: " + tên + mô tả + thẻ). Nếu câu không có nội dung món (chỉ ngân sách) → `Rᵢ = 0,5` cho mọi món.
  - `Vᵢ = min(1, ((pᵢ − giá áp dụngᵢ) / pᵢ) / 0,4)` (giảm 40% trở lên = 1).
  - `Uᵢ` = tỉ lệ sở thích mềm được thỏa (1 nếu không có sở thích mềm).
  - **`Sᵢ = 0,5·Rᵢ + 0,3·Vᵢ + 0,2·Uᵢ`** ∈ [0, 1].
- **Output:** danh sách `{id, score, R, V, U, reasons[], excluded_reason?}`.
- **Lời giải thích (mẫu câu, BR-21):** "Vừa ngân sách: 32.000đ ≤ 40.000đ/suất" · "Không cay (quán đã xác nhận)" · "Tiết kiệm 8.000đ so với giá thường" · "Khớp 'cơm' bạn muốn".

### 7.5. D1, D2, SG — Dự báo và sinh kịch bản

**D1 — Nhu cầu vãng lai cả ngày**
- **Mục tiêu dự báo:** nhu cầu vãng lai cả ngày T của món i theo giá niêm yết. **Xử lý dữ liệu bị chặn (hết hàng):** bỏ ngày hết hàng sẽ làm mất đúng những ngày nhu cầu cao và kéo dự báo thấp xuống, nên **không** bỏ. Ước lượng lại **theo từng mẻ**: mẻ hết hàng trong giờ h thì nhu cầu của mẻ = `ceil(sold_mẻ × Σ_{h' ∈ mẻ} share[h'] / (Σ_{h' ∈ mẻ, h' < h} share[h'] + ½·share[h]))` (tỉ lệ nhu cầu theo giờ của loại món; giờ hết hàng tính là quan sát được một nửa vì hàng hết giữa giờ — kiểm tra trên dữ liệu giả lập: sai lệch nhãn +0,5% so với +9,3% nếu bỏ hẳn giờ đó), giới hạn trên `3 × sold_mẻ`; `sales_history` chỉ có tổng bán vãng lai cả ngày nên số bán từng mẻ được ước lượng theo cùng tỉ lệ quan sát; nhãn ngày = tổng hai mẻ, gắn cờ `label_imputed = true`. Ngày không hết hàng dùng nguyên số bán. Đây là ước lượng có giả định (phân bổ theo giờ ổn định), được ghi trong giới hạn.
- **Thời điểm dữ liệu:** dự báo chạy lúc T−1 19:00, khi ngày T−1 chưa kết thúc ⇒ chỉ dùng dữ liệu **đến hết T−2**. Kế hoạch nấu lúc 10:00 dùng **cùng** dự báo này (một mô hình, một chân trời, không lệch giữa lúc huấn luyện và lúc dùng).
- **Đặc trưng:** `merchant_id, item_id, category` (phân loại); `dow, is_weekend, is_holiday, rain_forecast` (dự báo mưa **có tại T−1 19:00**, không dùng mưa thực tế của ngày T); `list_price`; `lag_2, lag_7, lag_14`; `rmean_7, rmean_28, rstd_7` (cửa sổ kết thúc ở T−2); `stockout_rate_14`; `preorder_locked_T` (số suất đặt trước đã khóa — biết tại 19:00).
- **Mô hình:** CatBoost `MultiQuantile:alpha=0.1,0.5,0.75,0.9`, huấn luyện chung cho mọi quán; chia dữ liệu theo thời gian (train 70% · val 15% · test 15%, không xáo trộn).
- **Hậu xử lý:** sắp xếp để `P10 ≤ P50 ≤ P75 ≤ P90`, cắt dưới 0, làm tròn.
- **Baseline & dự phòng:** `moving_avg` = trung bình bán vãng lai của **cùng món** 7 ngày T−8…T−2, dùng nhãn đã ước lượng lại cho ngày hết hàng (như D1). Món/quán mới (< 14 ngày dữ liệu) → `cold_start` = trung bình các món cùng `menu_items.category` trong cụm × (daily_cook_capacity của quán / trung bình daily_cook_capacity các quán cùng loại). Hai phương pháp này chỉ cho **trung bình m**; phân vị lấy từ `NegBin(mean = m, dispersion = 5)` (m = 0 → mọi phân vị bằng 0).
- **Output:** `{item_id, target_date, p10, p50, p75, p90, method, model_version}`.

**D2 — Đặt trong ngày:** `νᵢ = trung bình số suất đặt trong ngày của 7 ngày T−8…T−2`; phân phối `Poisson(νᵢ)`; phân vị lưu vào `forecasts` (target `preorder_same_day`).

**SG — Sinh kịch bản:** với mỗi món và mỗi đại lượng, lấy S = 200 mẫu `u ~ U(0,1)` từ một luồng ngẫu nhiên riêng, seed = blake2b(seed phiên, item_id, tên đại lượng) — hàm băm ổn định, không dùng `hash()` của Python (bị xáo ngẫu nhiên mỗi tiến trình, sẽ phá INV-12), nhờ đó các món độc lập với nhau, nội suy tuyến tính hàm phân vị qua các điểm (0,1→P10), (0,5→P50), (0,75→P75), (0,9→P90); đuôi dưới tuyến tính từ (0→max(0, P10 − (P50 − P10))) và đuôi trên từ (1→P90 + (P90 − P50)); làm tròn, cắt ≥ 0. Giả định các món độc lập (ghi rõ là giới hạn).

**Tỉ lệ theo giờ:** từ lịch sử, mỗi danh mục có tỉ lệ nhu cầu theo giờ `share[h]`, h = 10…20, Σ = 1. Ký hiệu `ρ₁ = Σ share[16..17]`, `ρ₂ = Σ share[18..20]`.

### 7.6. T1 + T2 — Nhu cầu nguyên liệu và Gom đơn (D)

**T1 — Nhu cầu nguyên liệu của quán m cho ngày T**

Với mỗi kịch bản s và nguyên liệu j:
```
Need_j^s = Σᵢ BOMᵢⱼ × ( Lᵢ + Wᵢ^s + Dᵢ^s )
```
`Lᵢ` = suất đặt trước đã khóa; `Wᵢ^s` = kịch bản vãng lai (D1/SG); `Dᵢ^s` = kịch bản đặt trong ngày (D2).
```
need_min_j  = max(0, Σᵢ BOMᵢⱼ × Lᵢ − Inv_j(T))
need_rec_j  = max(need_min_j, Quantile_α(Need_j^s) − Inv_j(T))
```
`Inv_j(T)` = tổng lô còn hạn tại T (BR-16). Đây là phân vị của **tổng theo nguyên liệu**, không phải tổng các phân vị.

**Hạn mức hàng của nhà cung cấp.** Nếu chào hàng (s, j) có `avail_sj` hữu hạn, chia trước cho **mọi** quán trong cụm có nhu cầu nguyên liệu j (kể cả quán không tham gia) theo tỉ lệ nhu cầu: `quota_msj = ⌊avail_sj × need_mj / Σₘ' need_m'j⌋`, nên `Σₘ quota_msj ≤ avail_sj`; nếu `Σₘ' need_m'j = 0` thì mọi quota = 0. Quán tắt `auto_standalone_if_unconfirmed` và không chọn: dùng `need = need_min` cho cả quota lẫn T2a (nghĩa vụ với suất đã khóa — BR-15), `decided_by = auto_obligation`. (`need_mj` = `need_confirmed` với quán tham gia, `need_recommended` với quán không tham gia.)

**T2a — Bài toán mua riêng của quán m** (chạy cho **mọi** quán): như T2 bên dưới với một quán, không có ràng buộc (7), và ràng buộc (4) dùng `quota_msj` thay cho `avail_sj`. Nhà cung cấp ảo `RETAIL` (chợ lẻ: không mức tối thiểu, gói nhỏ, giá cao, không phí giao, không giới hạn) bảo đảm T2a **luôn có nghiệm**. Kết quả: chi phí `Cₘ` và nghiệm mua riêng. Quán không tham gia (BR-15) mua đúng theo nghiệm này.

**T2 — Bài toán gom đơn**

Tập: quán `m ∈ M` (đã xác nhận), nguyên liệu `j`, nhà cung cấp `s`, bậc giá `k` của chào hàng (s, j).
Dữ liệu: `need_mj` (đơn vị gốc), `pack_sj`, bậc `k`: số gói tối thiểu `min_sjk` (bậc 1 = mức tối thiểu đơn hàng), giá/gói `price_sjk` (không tăng theo k), `avail_sj` (số gói tối đa, có thể vô hạn), phí giao `fee_s` mỗi điểm.

Biến (số nguyên ≥ 0 / nhị phân):
- `a_mjsk` — số gói của (s, j) ở bậc k phân cho quán m
- `n_sjk = Σₘ a_mjsk` — tổng số gói mua ở bậc k
- `z_sjk ∈ {0,1}` — chọn bậc k cho (s, j)
- `y_ms ∈ {0,1}` — nhà cung cấp s giao cho quán m

Ràng buộc:
```
(1) Đủ nhu cầu:        Σ_s Σ_k pack_sj · a_mjsk ≥ need_mj           ∀ m, j
(2) Một bậc giá:       Σ_k z_sjk ≤ 1                                ∀ s, j
(3) Đúng khoảng bậc:   min_sjk · z_sjk ≤ n_sjk ≤ (min_sj,k+1 − 1) · z_sjk   (bậc cuối: ≤ UB_sj · z_sjk)
    với UB_sj = avail_sj nếu hữu hạn, ngược lại UB_sj = max(Σₘ ⌈need_mj / pack_sj⌉, min_sjK) (K = bậc cuối)
(4) Tồn nhà cung cấp:  Σ_k n_sjk ≤ avail_sj − (số gói (s, j) quán không tham gia đã mua theo T2a)   ∀ s, j
(5) Phí giao:          a_mjsk ≤ UB_sj · y_ms                         ∀ m, j, s, k
(6) Chi phí của quán:  Costₘ = Σ_{j,s,k} price_sjk · a_mjsk + Σ_s fee_s · y_ms
(7) Công bằng (BR-14): Costₘ ≤ Cₘ                                     ∀ m
```
Mục tiêu: **min Σₘ Costₘ**.

Tính chất (lý do không có lỗi logic):
- **Luôn có nghiệm:** lấy nghiệm ghép từ các nghiệm T2a của quán tham gia; (4) thỏa vì mỗi nghiệm T2a nằm trong hạn mức và `Σ quota ≤ avail`. Nếu tổng số gói của một (s, j) vượt cận trên `UB_sj` (chỉ xảy ra khi avail vô hạn, do mỗi quán làm tròn lên một gói tối thiểu riêng), bớt các gói thừa xuống đúng `UB_sj` — vẫn ≥ `min_sjK` và vẫn đủ nhu cầu (vì `UB_sj ≥ Σₘ ⌈need_mj / pack_sj⌉`). Tổng số gói ≥ từng phần nên vẫn đạt bậc ≥ bậc của từng quán; giá theo bậc không tăng nên chi phí của mỗi quán ≤ `Cₘ`. Vậy (7) không làm bài toán vô nghiệm.
- **Không ai thiệt:** (7) là ràng buộc cứng → `saving_m = Cₘ − Costₘ ≥ 0`, so với mua riêng **theo bảng giá có trong hệ thống** (nhà cung cấp + chợ lẻ tham chiếu) trong phần hàng được chia công bằng — không phải so với mọi mối quen bên ngoài của quán (khi triển khai, quán nhập được giá tham chiếu của mối quen để so).
- **Không mua thừa nguyên liệu dễ hỏng:** với nguyên liệu `shelf_life_days ≤ 2`, mỗi quán nhận tối đa `need_mj + pack_sj − 1` (chỉ phần làm tròn gói), để bậc giá không khuyến khích mua thừa rồi bỏ.
- **Không có số lẻ:** mọi đại lượng là số nguyên (gói, VND) → chi phí từng quán cộng lại **đúng bằng** tổng tiền trả nhà cung cấp, không phải làm tròn.
- **Dự phòng:** vượt giới hạn hoặc lỗi solver → `fallback_standalone`: mỗi quán dùng nghiệm T2a (luôn hợp lệ vì nằm trong hạn mức).
- **Nghiệm tái lập được:** sau khi có tổng chi phí tối thiểu `C*`, giải lần hai với ràng buộc `Σₘ Costₘ ≤ C*` và mục tiêu **tối đa hóa tiết kiệm nhỏ nhất** `min_m (Cₘ − Costₘ)`. Hai quán giống hệt nhau vẫn có thể hoán đổi phân bổ (nghiệm không nhất thiết duy nhất), nhưng mọi bài toán CP-SAT chạy với `num_workers = 1`, `random_seed = seed phiên` và giới hạn **thời gian tất định** (`max_deterministic_time`: T2a = 2 mỗi quán, T2 lần một = 10, T2 lần hai = 5, T3 lần một = 5, T3 lần hai = 5, T5 = 3; lần giải thứ hai của T2/T3 hết giới hạn → giữ nghiệm lần một), nên cùng input luôn cho cùng nghiệm (INV-12).

**Output:**
```json
{
  "cycle_id": "…", "service_date": "2026-12-10", "solver_status": "OPTIMAL",
  "purchase_lines": [{"mode": "group", "merchant_id": null, "supplier_id": "S01", "ingredient_id": "G03", "tier_no": 2, "packs": 32, "price_per_pack_vnd": 235000}],
  "allocations": [{"merchant_id": "M01", "supplier_id": "S01", "ingredient_id": "G03", "tier_no": 2, "packs": 7}],
  "merchant_summary": [{"merchant_id": "M01", "group_cost_vnd": 0, "standalone_cost_vnd": 0, "saving_vnd": 0}],
  "explanations": ["Thịt nạc vai: gom 32 gói đạt bậc 2 (235.000đ/gói) thay vì 260.000đ/gói khi mua riêng"]
}
```
(số 0 trong mẫu là chỗ điền; giá trị thật do solver tính.)

### 7.7. T3 — Kế hoạch nấu (B)

Biến: `c_Lᵢ` (mẻ trưa), `c_Dᵢ` (mẻ chiều), số nguyên; với mỗi kịch bản s: `x_Lᵢˢ`, `x_Dᵢˢ` (bán vãng lai mẻ trưa/chiều), `vᵢˢ` (bán giờ vàng), `w_Lᵢˢ`, `w_Dᵢˢ` (bỏ đi).
Dữ liệu: `Lᵢ` (suất đặt trước, lấy từ mẻ trưa); kịch bản vãng lai `Wᵢˢ` tách theo mẻ: `W_Lᵢˢ = round(ρ_L·Wᵢˢ)`, `W_Dᵢˢ = Wᵢˢ − W_Lᵢˢ` với `ρ_L = Σ share[10..15]`; `P90(W_Lᵢ) = round(ρ_L·p90)`, `P90(W_Dᵢ) = p90 − P90(W_Lᵢ)`; kịch bản nhu cầu giờ vàng `Gᵢˢ` (mục 10.3, ở mức giá mặc định `ḡᵢ = ⌊0,7pᵢ⌋` nếu hợp lệ, ngược lại mức hợp lệ cao nhất); chi phí nguyên liệu/suất `κᵢ`; trọng số chống lãng phí `λᵢ = 0,5·pᵢ` và chi phí mất khách `μᵢ = 0,5·pᵢ` (đều tính **theo suất**, tỉ lệ với giá bán chứ không với giá vốn — vì North Star và chỉ số chặn đếm **số suất** và **số khách**; nếu phạt theo κ, bộ tối ưu sẽ dồn phần dư vào món rẻ và làm lỡ khách ở món đắt; giá trị 0,5 là giả định, đã kiểm tra trên 10 seed ở mục 10.5b); **giá trị thu hồi** của một suất bán giờ vàng `σᵢ = min(ḡᵢ, κᵢ)` (món không đủ điều kiện giờ vàng theo BR-04: `Gᵢˢ = 0`).

```
max  (1/S) Σₛ Σᵢ [ pᵢ·(x_Lᵢˢ + x_Dᵢˢ) + σᵢ·vᵢˢ − λᵢ·(w_Lᵢˢ + w_Dᵢˢ) − μᵢ·(W_Lᵢˢ − x_Lᵢˢ + W_Dᵢˢ − x_Dᵢˢ) ]  −  Σᵢ κᵢ·(c_Lᵢ + c_Dᵢ)
s.t. Lᵢ ≤ c_Lᵢ ≤ Lᵢ + P90(W_Lᵢ) ,   0 ≤ c_Dᵢ ≤ P90(W_Dᵢ)            (BR-06)
     x_Lᵢˢ ≤ c_Lᵢ − Lᵢ ,  x_Lᵢˢ ≤ W_Lᵢˢ ,  w_Lᵢˢ = c_Lᵢ − Lᵢ − x_Lᵢˢ     (mẻ trưa: dư bị bỏ lúc 16:00)
     x_Dᵢˢ ≤ c_Dᵢ ,  x_Dᵢˢ ≤ W_Dᵢˢ
     vᵢˢ ≤ c_Dᵢ − x_Dᵢˢ ,  vᵢˢ ≤ Gᵢˢ ,  w_Dᵢˢ = c_Dᵢ − x_Dᵢˢ − vᵢˢ        (mẻ chiều: dư xả giờ vàng)
     Σᵢ BOMᵢⱼ·(c_Lᵢ + c_Dᵢ) ≤ Inv_j(T)  (tại 10:00; nguyên liệu mẻ chiều được giữ chỗ, xuất kho lúc 16:00)   ∀ j
     Σᵢ (c_Lᵢ + c_Dᵢ) ≤ sức nấu tối đa/ngày
```
(Doanh thu đặt trước là hằng số, không ảnh hưởng nghiệm.) **Phá hòa:** sau khi có giá trị tối ưu O*, giải lần hai cực tiểu `Σᵢ (c_Lᵢ + c_Dᵢ)` với ràng buộc mục tiêu ≥ O*. Vì `pᵢ > σᵢ`, solver luôn ưu tiên bán vãng lai trước giờ vàng. Vì `σᵢ ≤ κᵢ`, một suất nấu thêm **chỉ để bán giờ vàng** không bao giờ có lãi: giờ vàng chỉ làm giảm rủi ro khi nấu mẻ chiều cho khách vãng lai, không khuyến khích nấu dư (BR-06). Nghiệm luôn tồn tại khi BR-07, BR-09, BR-13, BR-15, BR-23 được giữ (`c_Lᵢ = Lᵢ, c_Dᵢ = 0` là nghiệm hợp lệ).
**Output:** `{item_id, locked_preorders, walk_p10, walk_p50, walk_p90, recommended_lunch_qty, recommended_dinner_qty, expected_walk_sales, expected_gh_sales, expected_waste, expected_profit_vnd}` + `solver_status`.

### 7.8. T5 — Gói bữa trưa

Biến `x_dᵢ ∈ {0,1}`: ngày d chọn món i. Ứng viên của ngày d: món qua lọc cứng, còn sức chứa ngày d, giá đặt trước ≤ ngân sách/bữa.
```
max  Σ_d Σᵢ Sᵢ·x_dᵢ
s.t. Σᵢ x_dᵢ ≤ 1                         ∀ d   (ngày không có ứng viên để trống)
     Σ_{d trong 3 vị trí liên tiếp của gói} x_dᵢ ≤ 1  ∀ i  (variety = no_repeat_plan → Σ_d x_dᵢ ≤ 1 trên cả gói)
     Σ_d Σ_{i ∈ quán m} x_dᵢ ≤ 2         ∀ m   (đa dạng quán)
```
Nếu ràng buộc đa dạng làm ngày nào đó trống trong khi có ứng viên → nới lần lượt: bỏ giới hạn quán, rồi rút "3 ngày" xuống "2 ngày"; ghi rõ đã nới.
Hòa (so sánh điểm sau khi làm tròn 6 chữ số thập phân) → tổng giá thấp hơn, rồi danh sách `item_id` nhỏ hơn theo thứ tự từ điển.

**Output:** `{days: [{date, item_id | null, price_vnd, reasons[], empty_reason?}], total_vnd, relaxations[]}`.

### 7.9. T4 — Tối ưu giờ vàng (A) và T6 — Combo

**T4 (16:00, cho từng món đủ điều kiện giờ vàng — BR-04)**

Dữ liệu: tồn tự do **mẻ chiều** `R` (sau khi quán báo; tối đa `c_D` đã duyệt — BR-27); kịch bản vãng lai cả ngày `Wˢ` → sau 16:00: `W₁ˢ = round(ρ₁·Wˢ)` (16–18 giờ), `W₂ˢ = round(ρ₂·Wˢ)` (18 giờ → hết khung giờ vàng; nếu `window_end` < 21:00 thì ρ₂ chỉ cộng các giờ trong khung); mức giá hợp lệ `ℓ ∈ Λ` (BR-02); nhu cầu giờ vàng `Gˢ(ℓ)`; tỉ lệ chuyển kênh `θ(ℓ)` (người lẽ ra mua giá gốc trong 18–21 giờ chuyển sang mua giờ vàng — đo lường ăn mòn).

Với mỗi phương án (k, ℓ), k = 0…R:
```
Nếu k = 0:  bán giá gốc = min(R, W₁ˢ + W₂ˢ);  giờ vàng = 0
Nếu k > 0:  nhu cầu giá gốc = W₁ˢ + (1 − θ(ℓ))·W₂ˢ
            nhu cầu giờ vàng = Gˢ(ℓ) + θ(ℓ)·W₂ˢ
            bán giá gốc = min(R − k, nhu cầu giá gốc)
            bán giờ vàng = min(k, nhu cầu giờ vàng)
Bỏ đi = R − bán giá gốc − bán giờ vàng
Giá trị(k, ℓ) = (1/S) Σₛ [ p·bán_gốc + ℓ·bán_vàng − λᵢ·bỏ_đi ]      (λᵢ = 0,5·κᵢ như T3)
```
Chi phí nấu đã chi (chi phí chìm) nên không đưa vào. Không gian nhỏ (R ≤ vài chục, |Λ| ≤ 3) ⇒ **duyệt toàn bộ, nghiệm chính xác**. Hòa: lấy tập phương án có giá trị ≥ V* − 1 VND (V* = giá trị lớn nhất), trong tập đó chọn k nhỏ nhất (ưu tiên bán giá gốc), rồi mức giá cao nhất. Phương án k = 0 nghĩa là **không tạo** ưu đãi.
**Output:** `{item_id, free_stock, recommended: {k, price_level, price_vnd}, options: [{k, price_level, price_vnd, exp_revenue_vnd, exp_waste, exp_cannibalized}], no_release: {...}}`; mọi giá trị kỳ vọng làm tròn nửa lên; `exp_cannibalized = (1/S)Σₛ min(θ·W₂ˢ, max(0, k − Gˢ))` (giả định khách mới được phục vụ trước).

**T6 — Combo cho người mua (N người, ngân sách B)**

Ứng viên: top-10 ưu đãi theo `Sᵢ` sau lọc cứng. Combo = vector số suất `q` trên các ưu đãi **cùng một quán** (một lần đến lấy), `Σ q = N`, `qᵢ ≤ qty_remainingᵢ`, `Σ gᵢqᵢ ≤ B`. Mục tiêu: max `Σ Sᵢqᵢ`; hòa (6 chữ số thập phân) → tổng giá thấp hơn → `merchant_id` nhỏ hơn → vector `(item_id, q)` nhỏ hơn theo thứ tự từ điển. Duyệt toàn bộ (N ≤ 10, ứng viên ≤ 10). Trả tối đa 3 combo tốt nhất từ 3 quán khác nhau. Không có combo nào → `no_match` kèm ràng buộc đã loại hết ứng viên.

---

### 7.10. Quy ước số học (dùng chung cho mọi mô-đun)

| Hạng mục | Quy ước |
|---|---|
| Phân vị trên mẫu nguyên | `Quantile_α` = phương pháp *inverted CDF*: giá trị nhỏ nhất x sao cho tỉ lệ mẫu ≤ x là ≥ α; kết quả là số nguyên. |
| `round()` | Làm tròn nửa lên (0,5 → 1). |
| `P90(W_Lᵢ)`, `P90(W_Dᵢ)` trong BR-06/T3 | `P90(W_Lᵢ) = round(ρ_L × forecasts.p90)`, `P90(W_Dᵢ) = forecasts.p90 − P90(W_Lᵢ)` (target `walk_in`, ngày T). |
| `κᵢ` | `Σⱼ BOMᵢⱼ × đơn giá bình quân gia quyền theo lượng của các lô j còn hạn tại 10:00`, làm tròn xuống VND. Tính **một lần** khi vào P4 (trước khi trừ nguyên liệu), lưu ở `cook_plans.kappa_vnd`; T3 và T4 đều đọc giá trị này. Nguyên liệu j không còn lô nào: dùng đơn giá trên một đơn vị gốc của bậc 1 ở chào hàng rẻ nhất (cùng quy tắc UC-M01). |
| Giá giảm | `⌊x⌋₁₀₀₀` = làm tròn xuống bội số 1.000 VND. |
| So sánh điểm thực | Làm tròn 6 chữ số thập phân trước khi so sánh/hòa. |
| Ký hiệu theo ngữ cảnh | Chỉ số trên `ˢ` luôn là **kịch bản**; trong T2, chỉ số dưới `s` là **nhà cung cấp** và `k` là **bậc giá**; trong T4, `k` là **số suất giờ vàng** và `R` là tồn tự do; `Rᵢ` (có chỉ số món) là điểm phù hợp ngữ nghĩa của G1. |
| Hòa trong T4 | Tập phương án có giá trị ≥ V* − 1 VND → k nhỏ nhất → giá cao nhất (quy tắc bắc cầu, không phụ thuộc thứ tự duyệt). |

## 8. Mô hình dữ liệu

### 8.1. Phân vùng dữ liệu

| Vùng | Tính chất | Bảng |
|---|---|---|
| **Tham chiếu** | Toàn cục, chỉ đọc; **toàn bộ vùng này là dữ liệu giả lập** (các bảng gốc `clusters`, `merchants`, `calendar_features` có cờ `is_synthetic = true`) | `clusters, merchants, menu_items, ingredients, recipes, suppliers, supplier_offers, supplier_price_tiers, calendar_features, hourly_profiles, hold_policy, sales_history, synthetic_buyers, gh_demand_params, model_registry` |
| **Sự thật ẩn** | Chỉ Trình mô phỏng đọc | `sim_truth_demand` |
| **Toàn cục, ghi được** | Không thuộc phiên nào | `session_creations` |
| **Theo phiên** | Mỗi bảng có `session_id`, mọi truy vấn lọc theo phiên | các bảng còn lại |

Trong demo, kết quả đóng ngày chỉ ghi vào `day_close` của phiên, **không** chép vào `sales_history` (toàn cục), để các phiên không ảnh hưởng nhau. Khi MoMo triển khai thật, dữ liệu đóng ngày được nạp vào lịch sử bán qua `SalesHistorySource` — đó là vòng phản hồi "dữ liệu ngày T → dự báo ngày T+1".

### 8.2. ERD — Danh mục và tham chiếu

```mermaid
erDiagram
  CLUSTERS ||--o{ MERCHANTS : "gồm"
  MERCHANTS ||--o{ MENU_ITEMS : "bán"
  MENU_ITEMS ||--o{ RECIPES : "định mức"
  INGREDIENTS ||--o{ RECIPES : "dùng trong"
  SUPPLIERS ||--o{ SUPPLIER_OFFERS : "chào bán"
  INGREDIENTS ||--o{ SUPPLIER_OFFERS : "được bán"
  SUPPLIER_OFFERS ||--o{ SUPPLIER_PRICE_TIERS : "bậc giá"
  MENU_ITEMS ||--o{ SALES_HISTORY : "lịch sử"
  MENU_ITEMS ||--o{ SIM_TRUTH_DEMAND : "sự thật ẩn"
  CLUSTERS ||--o{ SYNTHETIC_BUYERS : "cư trú"
```

### 8.3. ERD — Dữ liệu theo phiên

Mọi bảng dưới đây có `session_id` → `DEMO_SESSIONS` (không vẽ để sơ đồ gọn). Bảng `ITEM_SETTINGS`, `FORECASTS`, `STOCK_CHECKPOINTS`, `DAY_CLOSE`, `AI_RUNS` gắn với món/quán qua mã tham chiếu.

**8.3a. Kho nguyên liệu và gom đơn (D)**

```mermaid
erDiagram
  GROUPBUY_CYCLES ||--o{ GROUPBUY_NEEDS : "nhu cầu"
  GROUPBUY_CYCLES ||--o{ GROUPBUY_PARTICIPATION : "lựa chọn"
  GROUPBUY_CYCLES ||--o{ GROUPBUY_PURCHASE_LINES : "dòng mua"
  GROUPBUY_CYCLES ||--o{ GROUPBUY_MERCHANT_SUMMARY : "tổng kết"
  GROUPBUY_PURCHASE_LINES ||--|{ GROUPBUY_ALLOCATIONS : "phân bổ"
  GROUPBUY_ALLOCATIONS ||--o| INGREDIENT_LOTS : "tạo lô"
  INGREDIENT_LOTS ||--o{ INVENTORY_MOVEMENTS : "xuất nhập"
  COOK_PLANS ||--o{ INVENTORY_MOVEMENTS : "trừ nguyên liệu"
```

**8.3b. Đặt trước, nấu, giờ vàng (B, A)**

```mermaid
erDiagram
  MEAL_PLANS ||--o{ PREORDERS : "gồm"
  FORECASTS ||--o{ COOK_PLANS : "đầu vào"
  COOK_PLANS ||--o{ PORTION_EVENTS : "cooked"
  PREORDERS ||--o{ PORTION_EVENTS : "lấy / không đến"
  GOLDEN_HOUR_RECOMMENDATIONS ||--o| GOLDEN_HOUR_OFFERS : "được đăng thành (mỗi đề xuất tối đa 1 ưu đãi)"
  GOLDEN_HOUR_OFFERS ||--o{ RESERVATION_LINES : "được giữ"
  RESERVATION_GROUPS ||--|{ RESERVATION_LINES : "gồm"
  RESERVATION_GROUPS ||--o{ PORTION_EVENTS : "lấy món"
```

### 8.4. Định nghĩa bảng — Tham chiếu

**`clusters`**
| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| cluster_id | text | PK | Mã cụm (`C01`) |
| name | text | not null | "Cụm quanh trường đại học (giả lập)" |
| is_synthetic | bool | = true | Nhãn giả lập |

**`merchants`**
| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| merchant_id | text | PK | `M01`…`M08` |
| cluster_id | text | FK clusters | |
| name | text | not null | Tên quán (giả lập) |
| category | text | enum {com, bun_pho, banh_mi, xoi, do_uong} | Loại hình |
| open_time, close_time | time | open < close | Mặc định 06:00–21:00 |
| daily_cook_capacity | int | > 0 | Số suất nấu tối đa/ngày |
| cold_storage_g | int | > 0 | Sức chứa lạnh quy đổi gram |
| ingredient_budget_vnd | int | > 0 | Ngân sách nhập hàng/ngày (chỉ để cảnh báo) |
| walk_distance_m | int | ≥ 0 | Khoảng cách đi bộ từ điểm mốc của cụm |
| default_auto_standalone | bool | mặc định false | Giá trị khởi tạo cho `merchant_settings.auto_standalone_if_unconfirmed` |
| is_synthetic | bool | = true | |

**`menu_items`**
| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| item_id | text | PK | `I0101` (quán 01, món 01) |
| merchant_id | text | FK | |
| name, description | text | not null | Dùng cho E5 |
| tags | JSON (mảng text) | | Ví dụ ["cơm", "sườn", "nướng"] |
| is_spicy | bool | null = chưa rõ | Ràng buộc an toàn |
| is_vegetarian | bool | null = chưa rõ | |
| allergens | JSON (mảng text) | null = chưa rõ; giá trị ∈ danh mục cố định | |
| default_list_price_vnd | int | > 0 | Giá niêm yết mặc định |

| bom_cost_ref_vnd | int | > 0 | Giá vốn nguyên liệu tham chiếu (từ BOM × giá tham chiếu) |
| category | text | enum như merchants.category | Mặc định = loại hình của quán; dùng cho cold start và `hourly_profiles` |

**`ingredients`**
| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| ingredient_id | text | PK | `G01`… |
| name | text | not null | |
| aliases | JSON (mảng text) | | "sườn", "sườn heo" (khớp câu nói) |
| base_unit | text | enum {g, ml, cai} | Đơn vị gốc |
| storage_g_per_unit | int | > 0 | Quy đổi để kiểm tra sức chứa (g→1, ml→1, cái→khối lượng) |
| needs_cold | bool | not null | Cần bảo quản lạnh |
| shelf_life_days | int | ≥ 1 | Hạn dùng tính từ ngày nhận |

**`recipes`** (BOM)
| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| item_id | text | PK, FK | |
| ingredient_id | text | PK, FK | |
| qty_per_portion | int | > 0 | Đơn vị gốc / 1 suất |

**`suppliers`**
| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| supplier_id | text | PK | `S01`, `S02`, `RETAIL` |
| name | text | | "Đầu mối thịt tươi (giả lập)" |
| kind | text | enum {wholesale, retail_virtual} | `RETAIL` = chợ lẻ ảo |
| delivery_fee_per_drop_vnd | int | ≥ 0 | RETAIL = 0 |
| cutoff_time | time | | 20:00 |
| delivery_time | time | | 06:00 |

**`supplier_offers`**
| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| offer_id | text | PK | |
| supplier_id, ingredient_id | text | FK; unique cặp | |
| pack_size | int | > 0 | Đơn vị gốc / gói |
| available_packs | int | null = không giới hạn | |

**`supplier_price_tiers`**
| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| offer_id | text | PK, FK | |
| tier_no | int | PK, ≥ 1, liên tục | |
| min_packs | int | tăng dần theo tier; tier 1 = mức tối thiểu | |
| price_per_pack_vnd | int | > 0, **không tăng** theo tier | Kiểm tra khi nạp dữ liệu |

**`calendar_features`**: `date` PK, `dow` 0–6, `is_weekend`, `is_holiday`, `rain` (bool, thực tế — chỉ Trình mô phỏng dùng), `rain_forecast` (bool, dùng cho dự báo), `is_synthetic`.

**`hourly_profiles`**: `category, hour (10–20)` PK, `share` (numeric, Σ theo category = 1).

**`hold_policy`**: `category` PK, `max_hold_hours` int > 0 (demo: 6), `is_assumption` = true. Thời hạn giữ của suất đã nấu theo loại món (mục 2.1, BR-05, BR-20) — do hệ thống/MoMo quy định, quán không sửa.

**`sales_history`** (dữ liệu bán **quan sát được**)
| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| item_id, date, channel | | PK | channel ∈ {walk_in, preorder_meal_plan, preorder_same_day, golden_hour} |
| qty_sold | int | ≥ 0 | Số bán quan sát |
| qty_available | int | null = không ghi | Lượng có thể bán của kênh |
| stockout | bool | | Hết hàng trước giờ đóng (walk_in) |
| stockout_hour_lunch, stockout_hour_dinner | int | null hoặc 10–15 / 16–20 | Giờ hết hàng của từng mẻ (dùng ước lượng lại nhãn) |
| unit_price_vnd | int | > 0 | |
| source | text | {synthetic_generator} | Demo không ghi bảng này; khi MoMo triển khai, dữ liệu thật đi vào qua `SalesHistorySource` |

**`sim_truth_demand`** (chỉ Trình mô phỏng): `item_id, date, hour` PK, `true_demand` int ≥ 0 — **chỉ nhu cầu vãng lai** (mục 10.3).

**`session_creations`** (toàn cục, ngoài vùng phiên): `idempotency_key` PK, `session_id`, `created_at` — chống tạo trùng phiên khi bấm đúp "Trải nghiệm ngay".

**`gh_demand_params`**: `item_id` PK, `beta` (numeric, 2 chữ số), `is_assumption` = true. Công thức ở mục 10.3.

**`synthetic_buyers`**: `buyer_id` PK, `cluster_id`, `display_name`, `lunch_budget_vnd`, `prefs` (json: thích/tránh, dị ứng), `p_meal_plan` (xác suất dùng gói), `p_same_day`, `p_golden_hour`, `p_pickup` (xác suất đến lấy).

**`model_registry`**: `model_id` PK, `name`, `version`, `trained_until_date`, `params` json, `metrics` json, `artifact_path`, `dataset_version`.

### 8.5. Định nghĩa bảng — Theo phiên

*(mọi bảng dưới đây có `session_id` **uuid** FK `demo_sessions`, nằm trong khóa hoặc chỉ mục. Kiểu dữ liệu dùng chung cho PostgreSQL và SQLite: uuid qua kiểu `Uuid` của SQLAlchemy; mọi cột mảng (`tags`, `aliases`, `allergens`, `warnings`) lưu dạng **JSON**, không dùng `text[]`.)*

**`pickup_codes`**: (`session_id`, `code`) PK, `owner_type` {preorder, reservation_group}, `owner_id`. Mọi mã lấy món được cấp qua bảng này.

**`demo_sessions`**
| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| session_id | uuid | PK | |
| seed | int | | Tái lập mô phỏng |
| service_date | date | = 2026-12-10 | Ngày T |
| sim_now | timestamptz | | Giờ mô phỏng |
| phase | text | enum P0…P8 | |
| step | text | null, hoặc P7a/P7b/P7c khi phase = P7 | Mục 2.2 luật 5 |
| advancing, advancing_since | bool, timestamptz | | Cờ đang tua (UC-C02) |
| version | int | tăng mỗi lần ghi dữ liệu phiên | Các tab so sánh để tải lại |
| epoch | int | tăng mỗi lần đặt lại phiên | Đặt lại **giữ nguyên** `session_id`, xóa dữ liệu phiên, nạp lại dữ liệu khởi tạo |
| judge_merchant_id | text | = M01 | |
| judge_buyer_id | text | | "Minh" |
| created_at, last_seen_at | timestamptz | | Giờ thật; xóa sau 24 giờ không dùng |

**`merchant_settings`**: (`session_id`, `merchant_id`) PK, `auto_standalone_if_unconfirmed` (bool, khởi tạo từ `merchants.default_auto_standalone`; quán sửa được ở P0). Cài đặt thường trực của BR-15.

**`item_settings`**
| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| item_id | text | PK (với session) | |
| list_price_vnd (p) | int | > 0 | |
| preorder_price_vnd (p_pre) | int | 0 < p_pre ≤ p | BR-01 |
| floor_price_vnd (f) | int | 0 < f ≤ p | BR-01 |
| preorder_capacity (cap_pre) | int | ≥ số suất đã nhận; Σ theo quán ≤ daily_cook_capacity | BR-07 |
| golden_hour_enabled | bool | | |

**`ingredient_lots`**
| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| lot_id | uuid | PK | |
| merchant_id, ingredient_id | text | FK | |
| qty_initial, qty_remaining | int | 0 ≤ remaining ≤ initial | Đơn vị gốc |
| total_cost_vnd | int | ≥ 0 | Giá vốn cả lô (đơn giá = total/initial, tính khi cần) |
| received_date, expiry_date | date | expiry = received + shelf_life − 1 | BR-16 |
| seq | int | tăng dần trong phiên | Phá hòa FEFO (BR-16) |
| source | text | {seed, groupbuy, standalone, manual_adjust} | |
| allocation_id | uuid | null trừ khi source ∈ {groupbuy, standalone} | Truy vết lô về dòng phân bổ (S03) |

**`inventory_movements`**: `move_id` PK, `lot_id`, `qty_delta` (≠ 0), `reason` {seed, delivery, cook_consumption, manual_adjust, expired}, `cost_vnd` (int ≥ 0, giá vốn của lượng xuất/nhập theo BR-16), `ref_id` (text: id của đối tượng gây ra; với kế hoạch nấu là `merchant_id:item_id:service_date`), `sim_at`. Lô khởi tạo có một movement `seed` bằng `qty_initial`. Bất biến: `qty_remaining` = Σ `qty_delta` của lô.

**`meal_plans`**
| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| plan_id | uuid | PK | |
| buyer_id | text | | |
| request_text | text | ≤ 500 ký tự | |
| intent | json | đúng schema H1 | |
| budget_per_meal_vnd | int | > 0 | |
| status | text | {active, cancelled} | |
| idempotency_key | text | unique trong phiên | Khóa của lần xác nhận gói |
| ai_run_id | uuid | FK ai_runs | |

**`meal_plan_proposals`**: `proposal_id` PK, `buyer_id`, `request_text`, `intent` (json), `budget_per_meal_vnd`, `ai_run_id`, `payload` (json: các ngày, món, giá đặt trước tại lúc đề xuất), `created_at` (giờ thật), `expires_at` = created_at + 15 phút, `used` (bool). Xác nhận đề xuất đã hết hạn hoặc đã dùng → `PROPOSAL_EXPIRED`.

**`preorders`**
| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| preorder_id | uuid | PK | |
| buyer_id, merchant_id, item_id | text | | |
| plan_id | uuid | null nếu `source` ∈ {same_day, seed} | |
| service_date | date | | |
| qty | int | ≥ 1 | |
| unit_price_vnd | int | = p_pre tại lúc đặt | |
| source | text | {meal_plan, same_day, seed} | `seed` = suất của tác nhân có sẵn khi khởi tạo (không có `meal_plans`) |
| status | text | {held, locked, picked_up, no_show, cancelled} | Mục 6.5 |
| pickup_code | text | 6 ký tự từ bảng `ABCDEFGHJKMNPQRSTUVWXYZ23456789`, sinh theo luồng ngẫu nhiên của phiên; duy nhất trong phiên trên **cả** preorders và reservation_groups (bảo đảm bằng bảng `pickup_codes`) | |
| list_price_vnd | int | snapshot p lúc đặt | Tính tiết kiệm (B06) |
| picked_up_by | text | null, merchant, auto_agent | Ai xác nhận lấy món |
| idempotency_key | text | unique trong phiên | BR-12; suất tạo từ gói dùng khóa suy ra `<khóa gói>:<ngày phục vụ>` |
| payment_status | text | {simulated_paid} | Thay bằng MoMo sau này |
| sim_created_at, sim_locked_at, sim_closed_at | timestamptz | | |

**`groupbuy_cycles`**: `cycle_id` PK, `cluster_id`, `service_date`, `status` {collecting, solved, fallback_standalone, ordered, delivered}, `solver_status`, `total_group_cost_vnd`, `total_standalone_cost_vnd`, `solve_ms`, `ai_run_id`. Unique (`session_id`, `cluster_id`, `service_date`).

**`groupbuy_needs`**
| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| cycle_id, merchant_id, ingredient_id | | PK | |
| inv_usable | int | ≥ 0 | Tồn còn hạn tại T |
| need_min | int | ≥ 0 | Đủ cho suất đã khóa |
| need_recommended | int | ≥ need_min | Theo α |
| need_confirmed | int | null hoặc ≥ need_min | BR-13 |
| service_level_alpha | numeric | ∈ {0.5, 0.75, 0.9} | |
| confirmed_by | text | {merchant, auto_agent, null} | |
| warnings | JSON (mảng text) | | Vượt sức chứa lạnh / ngân sách |

**`groupbuy_participation`**: (`cycle_id`, `merchant_id`) PK, `choice` {groupbuy, standalone}, `decided_by` {merchant, auto_agent, auto_setting, auto_obligation}, `sim_decided_at`. Không có dòng lúc 20:00 → áp dụng BR-15 (cài đặt thường trực).

**`groupbuy_purchase_lines`**: `line_id` PK, `cycle_id`, `mode` {group, standalone}, `merchant_id` (null khi `group`, bắt buộc khi `standalone`), `supplier_id`, `ingredient_id`, `tier_no`, `packs` (> 0), `price_per_pack_vnd`, `line_cost_vnd` = packs × price. Duy nhất bằng chỉ mục riêng phần: (`cycle_id`, `supplier_id`, `ingredient_id`) khi `mode = group`; (`cycle_id`, `merchant_id`, `supplier_id`, `ingredient_id`) khi `mode = standalone`.

**`groupbuy_allocations`**: `allocation_id` PK, `line_id` FK, `merchant_id`, `packs` (> 0), `qty_base` = packs × pack_size, `cost_vnd` = packs × price của dòng, `delivered` (bool). Bất biến: Σ `packs` phân bổ của một dòng = `packs` của dòng; dòng `standalone` có đúng một phân bổ cho chính quán đó. Lô nguyên liệu (S03) được tạo từ mọi phân bổ.

**`groupbuy_merchant_summary`**: `cycle_id, merchant_id` PK, `participated` (bool), `group_cost_vnd`, `standalone_cost_vnd`, `saving_vnd` (= standalone − group, **≥ 0**; quán không tham gia: group = standalone, saving = 0), `delivery_fee_vnd`.

**`forecasts`**
| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| forecast_id | uuid | PK | |
| item_id, target_date | | | |
| target | text | {walk_in, preorder_same_day} | |
| p10, p50, p75, p90 | int | 0 ≤ p10 ≤ p50 ≤ p75 ≤ p90 | D2: phân vị Poisson. Duy nhất (`session_id`, `item_id`, `target_date`, `target`) |
| data_until_date | date | = target_date − 2 | Chống rò rỉ |
| method | text | {catboost_global, moving_avg, poisson_ma, cold_start} | |
| model_version | text | | |

**`cook_plans`**
| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| merchant_id, item_id, service_date | | PK | |
| forecast_id | uuid | FK forecasts (walk_in) | Dự báo đầu vào |
| locked_preorders | int | ≥ 0 | L |
| kappa_vnd | int | ≥ 0 | κᵢ (mục 7.10) |
| walk_p10, walk_p50, walk_p90 | int | sao chép từ forecasts | Hiển thị và kiểm tra BR-06 trong cùng dòng |
| recommended_lunch_qty, recommended_dinner_qty | int | theo BR-06 (từng mẻ) | Đề xuất T3 |
| approved_lunch_qty, approved_dinner_qty | int | null hoặc theo BR-06 | Đã duyệt |
| dinner_cooked_qty | int | null đến 16:00 | Số thực nấu mẻ chiều (= đã duyệt; số quán báo lớn hơn → BR-27) |
| status | text | {recommended, approved} | BR-24 |
| approved_by | text | {merchant, auto_agent} | |
| expected_walk_sales, expected_gh_sales, expected_waste | int | ≥ 0 | Kỳ vọng mô phỏng (output T3) |
| expected_profit_vnd | int | có thể âm | Lãi kỳ vọng **bằng tiền**: `p_pre·L + (1/S)Σₛ(p·xᵢˢ + ḡ·vᵢˢ) − κ·c`, làm tròn nửa lên. `σ` và `λ` chỉ dùng **bên trong** hàm mục tiêu T3 (CP-SAT nhân mọi hệ số với 2S để thành số nguyên), không hiển thị |
| solver_status | text | | |
| ai_run_id | uuid | | |

**`portion_events`** (sổ suất — nguồn sự thật về suất ăn)
| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| event_id | uuid | PK | |
| merchant_id, item_id, service_date | | | |
| type | text | {cooked, preorder_pickup, no_show_return, walk_in_sale, gh_allocate, gh_return, gh_pickup, count_adjust, discard} | |
| batch | text | {lunch, dinner} | Mẻ của suất. Suất đặt trước, không đến lấy: mẻ trưa; giờ vàng: mẻ chiều; `discard` mẻ trưa ghi lúc 16:00 với lý do hết thời hạn giữ |
| qty | int | > 0 (riêng count_adjust có dấu và ≠ 0) | Sự kiện chỉ được ghi khi số lượng khác 0 (ví dụ không ghi `gh_return` khi `qty_remaining = 0`, không ghi `discard` khi quán báo còn 0) |
| ref_id | text | | Id đối tượng liên quan: suất, nhóm đặt giữ, ưu đãi (uuid) hoặc kế hoạch nấu (`merchant_id:item_id:service_date`) |
| sim_at | timestamptz | | |

Tồn tự do (`free_stock`) không lưu riêng mà tính từ sổ suất theo phương trình cân bằng INV-06 (mục 12). Từ khi nấu (sau duyệt kế hoạch ở 10:00), mọi thao tác trừ suất (đăng giờ vàng, bán vãng lai mô phỏng, điều chỉnh kiểm kho lúc 16:00) kiểm tra `free_stock ≥ 0` trong cùng transaction; riêng đối soát cuối ngày (UC-M09) được miễn vì nó đặt lại tồn theo số đếm thực tế. Trước 10:00, việc nhận suất đặt trước được kiểm soát bằng BR-07 và BR-09, không dùng `free_stock`.

**`stock_checkpoints`**: `checkpoint_id` PK, `item_id`, `context` {afternoon_16h, end_of_day}, `sim_at`, `expected_on_hand`, `reported_on_hand` (≥ 0), `source` {merchant_nl, merchant_form, agent}, `ai_run_id`.

**`golden_hour_recommendations`**: `rec_id` PK, `seq` (int tăng dần theo món trong phiên — "đề xuất mới nhất" = `seq` lớn nhất; khi T4 chạy lại, mọi đề xuất trước đó của món ở trạng thái `pending` hoặc `declined` chuyển `superseded`), `item_id`, `service_date`, `free_stock`, `recommended_k`, `recommended_price_vnd`, `options` (json mục 7.9), `decision` {pending, published, declined, superseded} (mặc định pending; khi T4 chạy lại, đề xuất cũ ở trạng thái pending hoặc declined chuyển thành `superseded`), `ai_run_id`.

**`golden_hour_offers`**
| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| offer_id | uuid | PK | |
| rec_id | uuid | FK | Truy vết về đề xuất |
| merchant_id, item_id, service_date | | tối đa **một ưu đãi đang hoạt động** (published/sold_out) mỗi món/ngày — chỉ mục riêng phần; có thể đăng lại sau khi hủy | |
| qty_total | int | 1 ≤ qty_total ≤ tồn tự do lúc đăng | BR-04 |
| qty_remaining | int | 0 ≤ remaining ≤ total | BR-12 |
| price_vnd | int | ∈ Λ, ≥ f | BR-02 |
| price_level | text | {L80, L70, L60} | Mức giá (khóa conv/θ — mục 10.3) |
| list_price_vnd | int | snapshot p | Tính tiết kiệm |
| window_start, window_end | timestamptz | khung **nửa mở** `[18:00, window_end)`, `window_end = min(21:00, 16:00 + max_hold_hours)` (BR-05) | BR-05: thấy và đặt giữ được khi `window_start ≤ sim_now < window_end` |
| safety_attested | bool | = true | BR-19 |
| published_by | text | {merchant, auto_agent} | |
| status | text | {published, sold_out, cancelled, closed} | |

**`reservation_groups`** (một lần đặt giữ = một combo, BR-22)
| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| group_id | uuid | PK | |
| buyer_id | text | | |
| merchant_id | text | mọi dòng cùng quán này | Một lần đến lấy |
| status | text | {held, picked_up, expired, cancelled} | Mục 6.5 |
| picked_up_by | text | null, merchant, auto_agent | Ai xác nhận lấy món |
| hold_expires_at | timestamptz | = min(đặt + 30′, min window_end các dòng) | BR-11 |
| total_vnd | int | = Σ dòng | |
| payment_status | text | {simulated_paid, simulated_refunded} | BR-28 |
| is_channel_switch | bool | mặc định false | Tác nhân là khách vãng lai chuyển kênh (mục 10.3); dùng tính tỉ lệ chuyển kênh |
| pickup_code | text | unique trong phiên | |
| idempotency_key | text | unique trong phiên | BR-12 |

**`reservation_lines`**
| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| group_id, offer_id | | PK | |
| qty | int | ≥ 1 | |
| unit_price_vnd | int | = price_vnd lúc đặt | |

**`day_close`** (một dòng mỗi món/ngày)
| Cột | Kiểu | Ý nghĩa |
|---|---|---|
| item_id, service_date | PK | |
| cooked_lunch, cooked_dinner | int | Suất đã nấu theo mẻ |
| discarded_lunch, discarded_dinner | int | Bỏ đi theo mẻ (lúc 16:00 và lúc đóng ngày); `discarded` = tổng |
| preorder_picked, no_show | int | |
| walk_in_sold | int | Bán vãng lai (giá niêm yết) |
| gh_sold | int | Bán giờ vàng (đặt giữ đã lấy) |
| gh_switched | int | Phần của gh_sold do khách chuyển kênh (từ `reservation_groups.is_channel_switch`) |
| discarded | int | Bỏ đi |
| status | text | {provisional, final} — chốt khi đối soát (UC-M09) |
| revenue_preorder_vnd, revenue_walk_in_vnd, revenue_gh_vnd | int | Suất không đến lấy: tính vào doanh thu đặt trước (đã trả trước), và suất đó quay lại tồn |
| ingredient_cost_vnd | int | Σ `inventory_movements.cost_vnd` của lần nấu món này (FEFO) |
| baseline_ingredient_cost_vnd | int | Cùng cách tính trên **bản sao bóng** của lô đầu ngày T cộng lô mua theo T2a của cách làm thông thường (mục 10.5) |
| gross_profit_vnd | int | Tổng doanh thu − giá vốn |
| baseline_discarded, baseline_gross_profit_vnd | int | Kết quả cách làm thông thường (mô phỏng, mục 10.5) |
| walk_in_lost | int | ≥ 0. `TrueWalk − walk_in_sold − gh_switched` (khách chuyển kênh đã mua giờ vàng **không** tính là bị lỡ) |
| baseline_walk_in_lost | int | ≥ 0. Số khách **không được phục vụ** trong cách làm thông thường = `(TrueWalk − số suất bán cho khách vãng lai thật) + (khách quy đổi từ suất đặt trước − số suất bán cho họ)`. Khách quy đổi bị lỡ cũng là khách bị lỡ: nếu bỏ qua họ, cách làm thông thường được "đệm" miễn phí (họ tiêu thụ suất dư khi ít khách, và không bị tính khi thiếu), so sánh sẽ thiên lệch. Trong thế giới có hệ thống, khách đặt trước luôn có suất nên chỉ khách vãng lai có thể bị lỡ. |

**`idempotency_records`**: (`session_id`, `key`) PK, `endpoint`, `request_hash`, `response_json`, `http_status`, `created_at`. Lưu kết quả lần đầu của mọi POST ghi dữ liệu (BR-25).

**`ai_runs`**: `run_id` PK, `module` (H1…T6), `input` json (đã lược thông tin cá nhân), `output` json, `status` {ok, fallback, error}, `model_version`, `latency_ms`, `fallback_used`, `created_at`.

---

### 8.9. Bổ sung khi hiện thực (đồng bộ với mã nguồn)

| Bảng / cột | Ý nghĩa |
|---|---|
| `notifications(session_id, seq, sim_at, text)` | Nguồn của `GET /clock.notifications[]` (thứ tự cũ → mới) |
| `baseline_results(session_id, item_id, cooked_lunch, cooked_dinner, sold_walk_in, sold_converted_preorder, discarded, revenue_vnd, ingredient_cost_vnd)` | Kết quả "cách làm thông thường" theo món (mục 10.5), ghi khi vào P8 |
| `cook_plans.lunch_cap`, `cook_plans.dinner_cap` | `P90(W_L)`, `P90(W_D)` lưu lại để kiểm tra BR-06 khi duyệt và để giao diện hiển thị giới hạn sửa |
| `day_close.merchant_id`, `day_close.revenue_no_show_vnd` | Doanh thu suất "không đến lấy" ghi **riêng**; `gross_profit_vnd` = doanh thu đặt trước đã lấy + vãng lai + giờ vàng − giá vốn (không gồm doanh thu "không đến lấy", mục 1.4) |
| `reservation_groups.sim_created_at` | Giờ mô phỏng lúc đặt giữ |
| `data/sim_truth_params.json` | Tham số sinh nhu cầu thật của ngày T (NegBin theo món); Trình mô phỏng rút lại theo từng seed, seed mặc định tái tạo đúng `sim_truth_demand` (mục 10.5b) |

Luồng ngẫu nhiên khóa theo `seed` phiên và khóa nghiệp vụ, **không** theo `epoch`: đặt lại phiên với cùng seed và cùng thao tác cho đúng cùng kết quả (INV-12).

## 9. API (v1)

Mọi API: tiền tố `/api/v1`, cookie phiên bắt buộc (trừ tạo phiên và health), JSON, lỗi theo dạng `{status, code, message, details}`. **Mọi POST/PATCH/DELETE ghi dữ liệu bắt buộc header `Idempotency-Key`** (BR-25, bảng `idempotency_records`); trường `idempotency_key` trong các thân yêu cầu dưới đây chính là giá trị này. **Mọi transaction ghi dữ liệu** khóa **độc quyền** dòng `demo_sessions` (`SELECT … FOR UPDATE`; SQLite: `BEGIN IMMEDIATE`) và kiểm tra `phase`, `step`, `sim_now` cùng mọi điều kiện đếm (BR-07, BR-09, `free_stock ≥ 0`, mã lấy món duy nhất) **bên trong** transaction — nhờ vậy các thao tác ghi của cùng một phiên được tuần tự hóa, không bao giờ cùng vượt một giới hạn. Lời gọi LLM và E5 chạy **trước** khi mở transaction. `last_seen_at` cập nhật bằng câu lệnh riêng, ngoài transaction.

| Nhóm | Method | Endpoint | Mô tả | UC |
|---|---|---|---|---|
| Phiên | POST | `/sessions` | Tạo phiên | C01 |
| | POST | `/sessions/reset` | Đặt lại phiên hiện tại | C01 |
| | GET | `/clock` | Giai đoạn, giờ mô phỏng, việc cần duyệt | C02 |
| | POST | `/clock/advance` | `{from_phase, from_step, target, approvals}`; `target` là một giai đoạn (P1…P8) hoặc một bước P7b/P7c → việc đã chạy; nếu dừng chờ quyết định: 200 với `status = "stopped"`, `stopped_at` và dữ liệu cần quyết định | C02 |
| Quán | POST | `/merchant/nl/parse` | `{context, text}` → bản nháp (không ghi) | M01, M07, M09 |
| | POST | `/merchant/ingredients/adjust` | Ghi tồn đã xác nhận | M01 |
| | GET | `/merchant/items`, `/merchant/items/{id}/settings`, `/merchant/settings` | Xem cài đặt món và quán | M02 |
| | PATCH | `/merchant/items/{id}/settings`, `/merchant/settings` | Sửa cài đặt (chỉ ở P0) | M02 |
| | GET | `/merchant/groupbuy/needs?alpha=` | Nhu cầu nguyên liệu ngày T, tính lại (chỉ đọc) theo α ∈ {0,5; 0,75; 0,9} để xem trước | M03 |
| | POST | `/merchant/groupbuy/needs/confirm` | `{choice: groupbuy hoặc standalone, alpha, needs?: [{ingredient_id, need_confirmed}], idempotency_key}` — server tính lại `need_recommended` theo α đã chọn và lưu; `needs` bỏ trống ⇒ `need_confirmed = need_recommended` | M03 |
| | GET | `/merchant/ingredients` | Tồn nguyên liệu hiện tại theo lô + danh mục nguyên liệu (cho bộ chọn khi khớp tên) | M01 |
| | GET | `/merchant/stock-expected` | Số suất dự kiến theo sổ (`free_stock + open_preorders + open_gh`) từng món | M07, M09 |
| | GET | `/merchant/groupbuy/result` | Phân bổ, tiết kiệm | M04 |
| | GET | `/merchant/cook-plan` | Đề xuất kế hoạch nấu | M05 |
| | POST | `/merchant/cook-plan/approve` | `{items:[{item_id, lunch_qty, dinner_qty}], idempotency_key}` — duyệt **toàn bộ** kế hoạch của quán trong một transaction | M05 |
| | POST | `/merchant/pickups/confirm` | `{pickup_code}` | M06 |
| | POST | `/merchant/stock-checkpoints` | Báo suất đang có (`context`: 16h / cuối ngày) | M07, M09 |
| | GET | `/merchant/golden-hour/recommendations` | Đề xuất | M08 |
| | POST | `/merchant/golden-hour/offers` | Đăng `{rec_id, qty_total, price_vnd, safety_attested}` (`qty_total` ≥ 1; muốn không mở thì dùng API decline) | M08 |
| | POST | `/merchant/golden-hour/recommendations/{rec_id}/decline` | "Không mở giờ vàng" cho món: `decision = declined`, không tạo ưu đãi | M08 |
| | POST | `/merchant/golden-hour/offers/{id}/cancel` | Hủy | M08 |
| | GET | `/merchant/golden-hour/offers` | Ưu đãi của M01: số còn lại, nhóm đang giữ | M08 |
| | GET | `/merchant/day-summary` | Tổng kết | M09 |
| Người mua | POST | `/buyer/intent` | `{screen, text}` → intent | B01, B03, B04 |
| | POST | `/buyer/meal-plans/propose` | intent → gói đề xuất; chỉ ghi `meal_plan_proposals` (không tạo suất, không trừ sức chứa) | B01 |
| | POST | `/buyer/meal-plans` | Xác nhận gói `{proposal_id, idempotency_key}`; kiểm tra lại giá, sức chứa và giờ khóa **từng ngày**; tất cả hoặc không (`PROPOSAL_CONFLICT`) | B01 |
| | PATCH/DELETE | `/buyer/preorders/{id}` | Sửa/hủy trước khóa | B02 |
| | GET | `/buyer/preorders/{id}/alternatives` | Món khác cùng ngày còn nhận đặt, kèm `p_pre` | B02 |
| | POST | `/buyer/same-day/search` | Gợi ý đặt trong ngày | B03 |
| | POST | `/buyer/preorders` | Đặt trong ngày `{item_id, expected_unit_price_vnd, idempotency_key}` | B03 |
| | POST | `/buyer/golden-hour/search` | Combo giờ vàng | B04 |
| | POST | `/buyer/reservations` | `{lines:[{offer_id, qty, expected_unit_price_vnd}], idempotency_key}` → một nhóm đặt giữ (tất cả hoặc không) | B05 |
| | POST | `/buyer/reservations/{id}/cancel` | Hủy giữ | B05 |
| | GET | `/buyer/orders`, `/buyer/impact` | Đơn, tiết kiệm | B06 |
| | POST | `/buyer/orders/{id}/self-pickup` | "Tôi đã đến lấy (mô phỏng)" — chỉ cho đơn ở quán do tác nhân mô phỏng điều khiển | B06 |
| Hệ thống | GET | `/health`, `/ready` | Sống / sẵn sàng (đã nạp mô hình) | — |

**Mã lỗi và trạng thái HTTP:**

| Mã | HTTP | Khi nào |
|---|---|---|
| `VALIDATION_ERROR` | 422 | Sai kiểu/khoảng giá trị đầu vào, thiếu món trong kế hoạch nấu, dòng đặt giữ của 2 quán hoặc trùng ưu đãi |
| `IDEMPOTENCY_KEY_REQUIRED` | 422 | Thiếu header `Idempotency-Key` ở thao tác bắt buộc |
| `NOT_FOUND` | 404 | Id không tồn tại trong phiên, hoặc không thuộc M01/Minh (kể cả id từ trước khi đặt lại phiên) |
| `SESSION_NOT_FOUND` | 401 | Không có hoặc hết hạn cookie phiên |
| `SERVICE_STARTING` | 503 | `/ready` chưa sẵn sàng (đang nạp mô hình) |
| `RATE_LIMITED` | 429 | Quá 60 yêu cầu **ghi hoặc gọi AI**/phút của một phiên (các yêu cầu GET, kể cả `GET /clock` thăm dò mỗi 5 giây, không bị tính) (giới hạn riêng cho LLM là 6 lời gọi/phút — vượt mức đó **không** lỗi mà chuyển bộ phân tích dự phòng) |
| `OVERLOADED` | 503 | Không tạo được phiên mới do quá tải |
| `PHASE_NOT_ALLOWED` | 409 | Thao tác không được phép ở giai đoạn hiện tại, `from_phase` lệch khi tua, hoặc phiên đang tua (`advancing`) |
| `LOCKED` | 409 | Đối tượng đã chuyển trạng thái (đã khóa, đã duyệt, đã chốt) |
| `IDEMPOTENCY_CONFLICT` | 409 | Cùng `idempotency_key` nhưng nội dung khác |
| `CAPACITY_EXCEEDED` | 409 | Vượt `cap_pre` hoặc sức nấu |
| `INGREDIENT_INSUFFICIENT` | 409 | BR-09 không thỏa, hoặc thiếu nguyên liệu khi duyệt nấu |
| `PRICE_CHANGED` | 409 | Giá hiện tại khác `expected_unit_price_vnd` |
| `OUT_OF_STOCK` | 409 | Ưu đãi không còn đủ suất |
| `PROPOSAL_EXPIRED` | 409 | Đề xuất gói đã hết hạn hoặc đã dùng |
| `PROPOSAL_CONFLICT` | 409 | Một hoặc nhiều ngày của đề xuất đổi giá, hết sức chứa, đã qua giờ khóa hoặc trùng ngày đã có suất (kèm `conflicts`) |
| `EMPTY_PLAN` | 422 | Gói không có ngày nào có món |
| `STALE_RECOMMENDATION` | 409 | Đăng giờ vàng bằng `rec_id` không phải mới nhất |
| `OUTSIDE_PICKUP_WINDOW` | 409 | Xác nhận lấy món ngoài khung giờ |
| `HOLD_EXPIRED` | 409 | Nhóm đặt giữ đã hết hạn |
| `INVALID_PICKUP_CODE` | 404 | Mã lấy món không tồn tại ở quán này |
| `MERCHANT_CONFIRM_REQUIRED` | 409 | "Tôi đã đến lấy" với đơn ở quán M01 — phải xác nhận bằng mã ở vai quán |
| `INVALID_SETTINGS` | 422 | Vi phạm BR-01/BR-07 khi cài đặt món |
| `INVALID_PRICE_LEVEL` | 422 | Giá giờ vàng không thuộc Λ (Λ đã loại các mức < f, nên không cần mã riêng cho giá sàn) |
| `QTY_EXCEEDS_STOCK` | 422 | Đăng giờ vàng với k > tồn tự do |
| `OFFER_CLOSED` | 409 | Đặt giữ vào ưu đãi đã đóng/hủy |
| `HOLD_LIMIT` | 409 | Người mua đã có 2 nhóm đặt giữ đang hiệu lực (BR-28) |
| `DUPLICATE_DAY` | 409 | Người mua đã có suất bữa trưa cho ngày đó (BR-26) |
| `SAFETY_NOT_ATTESTED` | 422 | Đăng giờ vàng chưa tick an toàn (BR-19) |
| `NEED_BELOW_MIN` | 422 | Nhu cầu xác nhận < nhu cầu tối thiểu (BR-13) |
| `COOK_BELOW_PREORDERS`, `COOK_ABOVE_CAP` | 422 | `c < L` hoặc `c > L + P90` (BR-06) |
| `COUNT_BELOW_RESERVED` | 422 | Số suất báo < suất đã giữ cho người khác |
| `INTERNAL_INVARIANT` | 500 | Bất biến bị vi phạm (ví dụ solver T3 vô nghiệm) — lỗi hệ thống, không ghi dữ liệu |
| `JOB_FAILED` | 500 | Một việc của đồng hồ lỗi; kèm `phase_reached` |

### 9.1. Hợp đồng đồng hồ

- `GET /clock` → `{phase, step, sim_now, advancing, version, epoch, pending_decision, notifications[]}`; `pending_decision` = `null` hoặc `{phase, kind ∈ {needs, cook_plan, golden_hour}, payload}` (dữ liệu y như API đọc tương ứng); `notifications[]` = `{id, sim_at, text}` của các việc tự động gần nhất.
- `POST /clock/advance` với `{from_phase, from_step, target, approvals}` → `{status ∈ {advanced, stopped}, stopped_at (null nếu advanced), phase, step, sim_now, jobs_run[{name, phase, summary}], pending_decision, notifications[]}`.
- `approvals` = `{"p1": {"choice": "groupbuy" | "standalone", "alpha": 0.75}, "p4": {"choice": "accept_recommendation"}, "p6": {"choice": "accept_recommendation" | "no_golden_hour", "safety_attested": true}}` (mỗi khóa tùy chọn).
- **Sau khi dừng:** đồng hồ đứng ở giai đoạn dừng. Giám khảo quyết định bằng API nghiệp vụ tương ứng (xác nhận nhu cầu / duyệt kế hoạch nấu / đăng hoặc bỏ giờ vàng); giao diện **gửi lại** lời tua với đích ban đầu. Tải lại trang → `GET /clock` trả `pending_decision` để mở lại hộp thoại.
- Tua tới giai đoạn trước hoặc bằng giai đoạn hiện tại, hoặc tua khi đang ở P8 → `PHASE_NOT_ALLOWED`.

### 9.2. Ma trận giai đoạn × API và thứ tự kiểm tra

| API | Giai đoạn cho phép |
|---|---|
| `POST /sessions`, `GET /clock`, `GET /buyer/orders`, `GET /buyer/impact`, `GET /merchant/ingredients`, `POST /buyer/intent`, `POST /buyer/meal-plans/propose`, `POST /buyer/meal-plans` | mọi giai đoạn |
| `POST /sessions/reset` | mọi giai đoạn, trừ khi đang tua |
| `POST /clock/advance` | P0 → P7c |
| `POST /merchant/nl/parse` | theo `context`: ingredient_stock ở P0–P1; afternoon_16h ở P6; end_of_day ở P8 |
| `POST /merchant/ingredients/adjust` | P0–P1; P3 chỉ cho quán không có đơn nguyên liệu (BR-23) |
| `GET /merchant/items`, `GET /merchant/items/{id}/settings`, `GET /merchant/settings` | mọi giai đoạn |
| `PATCH /merchant/items/{id}/settings`, `PATCH /merchant/settings` | P0 |
| `GET /health`, `GET /ready` | không cần phiên |
| `GET /merchant/groupbuy/needs`, `POST …/needs/confirm` | P1 |
| `GET /merchant/groupbuy/result` | P2–P8 |
| `GET /merchant/cook-plan` | P4–P8; `POST …/approve`: P4 |
| `POST /merchant/pickups/confirm`, `POST /buyer/orders/{id}/self-pickup` | suất đặt trước: P5 (trong 11:00–13:30); nhóm đặt giữ: P7 (trong khung giờ vàng) |
| `GET /merchant/stock-expected`, `POST /merchant/stock-checkpoints` | P6 (`afternoon_16h`), P8 (`end_of_day`) |
| `GET /merchant/golden-hour/recommendations`, `POST …/offers`, `POST …/offers/{id}/cancel`, `POST …/recommendations/{rec_id}/decline` | P6 |
| `GET /merchant/golden-hour/offers` | P6–P8 |
| `GET /merchant/day-summary` | P8 |
| `PATCH/DELETE /buyer/preorders/{id}`, `GET /buyer/preorders/{id}/alternatives` | trước giờ khóa của suất đó |
| `POST /buyer/same-day/search`, `POST /buyer/preorders` | P2–P3 |
| `POST /buyer/golden-hour/search`, `POST /buyer/reservations`, `POST /buyer/reservations/{id}/cancel` | P7, trong khung giờ vàng |

API đọc gọi trước khi dữ liệu tồn tại (trong giai đoạn cho phép) → 200 với `status = "not_available_yet"`; ngoài giai đoạn cho phép → `PHASE_NOT_ALLOWED`.

**Thứ tự kiểm tra** (dừng ở lỗi đầu tiên, trừ bước cuối): phiên → `Idempotency-Key` → giới hạn tần suất → kiểu dữ liệu (422) → tồn tại/quyền sở hữu (404) → giai đoạn (409) → trạng thái đối tượng (`LOCKED`, `HOLD_EXPIRED`, `OFFER_CLOSED`) → khung giờ (`OUTSIDE_PICKUP_WINDOW`) → quy tắc nghiệp vụ: kiểm tra **tất cả**, trả mã của vi phạm đầu tiên theo thứ tự BR và liệt kê mọi vi phạm trong `details.violations[]`.

**Idempotency:** bắt buộc cho mọi POST/PATCH/DELETE làm thay đổi dữ liệu nghiệp vụ; **không** áp dụng cho `/buyer/intent`, `/merchant/nl/parse`, các API `…/search` và `/buyer/meal-plans/propose` (chỉ ghi nhật ký/đề xuất, gửi lại vô hại). Lưu cả phản hồi 2xx và 4xx nghiệp vụ (gửi lại trả đúng phản hồi đó); không lưu 5xx. `POST /sessions` dùng bảng toàn cục `session_creations(idempotency_key PK, session_id)` để bấm đúp "Trải nghiệm ngay" không tạo 2 phiên.

### 9.3. Thân yêu cầu chính

| API | Thân yêu cầu |
|---|---|
| `POST /merchant/ingredients/adjust` | `{items:[{ingredient_id, qty_base}], ai_run_id?}` — `qty_base` là **giá trị tuyệt đối** mới của tồn (không phải chênh lệch) |
| `POST /merchant/stock-checkpoints` | `{context, items:[{item_id, reported_on_hand}], source ∈ {merchant_nl, merchant_form}, ai_run_id?}`; `end_of_day` phải gồm **mọi** món của M01 (đối soát cả ngày trong một lời gọi); "Đúng như sổ" = gửi đúng số dự kiến với `source = merchant_form` |
| `PATCH /buyer/preorders/{id}` | `{item_id, expected_unit_price_vnd}` |
| `POST /buyer/meal-plans/propose` | `{text}` (server chạy H1) hoặc `{text, intent}` khi giám khảo sửa intent trên form (server kiểm tra lại bằng schema H1); trả `EMPTY_PLAN` nếu mọi ngày trống |
| `POST /buyer/meal-plans` | `{proposal_id}`; xung đột → `PROPOSAL_CONFLICT` với `conflicts[{date, reason ∈ {price_changed, capacity_full, locked, duplicate_day}}]` |
| `POST /merchant/groupbuy/needs/confirm` | `choice = groupbuy`: `needs` có thể chỉ gồm một phần nguyên liệu (phần còn lại lấy `need_recommended`); `choice = standalone`: không được gửi `needs` (gửi → `VALIDATION_ERROR`) |

Không phải lỗi (trả 200 kèm cờ trong nội dung): `needs_clarification`, `no_match`, `not_available_yet`, `fallback_used = true` (chế độ dự phòng AI), và tua đồng hồ dừng chờ quyết định (`status = "stopped"`, `stopped_at`).

---

## 10. Dữ liệu giả lập và Trình mô phỏng

### 10.1. Quy mô (nhỏ, đủ cho demo)

| Dữ liệu | Số lượng |
|---|---|
| Cụm | 1 |
| Quán | 8 (M01 là quán của giám khảo) |
| Món | 5 món/quán = 40 |
| Nguyên liệu | ~24 |
| Nhà cung cấp | 2 đầu mối + 1 chợ lẻ ảo (`RETAIL`) |
| Người mua mô phỏng | 40 |
| Lịch sử bán | 120 ngày (đến 08/12/2026), ~40 món × 120 ngày × kênh |

Tất cả có nhãn `is_synthetic = true`; tên quán/nhà cung cấp là tên hư cấu kèm "(giả lập)".

### 10.2. Sinh nhu cầu (Sự thật ẩn)

```
TrueWalk(i, t) ~ NegBin(mean = μᵢ · dow(t) · rain(t) · trendᵢ(t) · price_effect(pᵢ), dispersion = rᵢ)
```
- `μᵢ`: mức nền theo món; `dow`: hệ số theo thứ (ví dụ T7–CN thấp hơn quanh trường); `rain`: ngày mưa ×0,85; `price_effect = (p/p_ref)^(−1,2)` với `p_ref = default_list_price_vnd`. Nhu cầu ẩn sinh sẵn ở `p_ref`; nếu quán đổi giá trong phiên, Trình mô phỏng điều chỉnh lúc dùng: hệ số `φ = (p/p_ref)^(−1,2)`; φ ≤ 1 → `Binomial(nhu cầu, φ)`, φ > 1 → nhu cầu + `Poisson(nhu cầu × (φ − 1))`, theo luồng ngẫu nhiên của phiên.
- Khách vãng lai mua từ **mẻ đang còn hạn**: trước 16:00 từ mẻ trưa, từ 16:00 từ mẻ chiều; khách đến khi mẻ tương ứng đã hết hàng hoặc hết hạn giữ thì bị lỡ (không chuyển sang mẻ khác).
- Phân bổ theo giờ bằng `hourly_profiles` (đa thức).
- **Lịch sử quan sát** (cách làm cũ trong 120 ngày): quán nấu theo **cảm nhận không phụ thuộc số bán quan sát** (tránh vòng xoáy giảm dần): mỗi mẻ `lượng nấu_mẻ = ceil(E[TrueWalk_mẻ] × u)`, `u ~ U(1,0; 1,3)` theo luồng ngẫu nhiên riêng; `observed_mẻ = min(TrueWalk_mẻ, lượng nấu_mẻ)`; `stockout` và `stockout_hour_lunch` / `stockout_hour_dinner` = giờ lượt mua cuối cùng của mẻ hết hàng. Đặt trước chỉ xuất hiện từ ngày −60 (khi "ra mắt" B, giả lập).
- **Mưa:** `calendar_features.rain` (thực tế, chỉ Trình mô phỏng dùng) và `rain_forecast` = `rain` bị đảo ngược với xác suất 0,2 (luồng ngẫu nhiên riêng) — dự báo chỉ được dùng `rain_forecast`.
- **Đổi giá trong phiên:** dữ liệu lịch sử chỉ có giá `p_ref`, nên khi quán đổi giá (UC-M02), mọi phân vị dự báo vãng lai được nhân thêm `φ = (p/p_ref)^(−1,2)` (cùng giả định độ co giãn với Trình mô phỏng, làm tròn xuống), ghi chú "điều chỉnh theo giá, giả định".
- Dự báo chỉ huấn luyện trên dữ liệu quan sát; `sim_truth_demand` không bao giờ vào đặc trưng.

### 10.3. Nhu cầu giờ vàng (giả định có nhãn)

Tất cả là **tham số giả định**; khi triển khai thật, MoMo ước lượng từ dữ liệu giao dịch.

- **Mức quan tâm** `βᵢ` (số khách mới có thể quan tâm món i trong cả khung giờ vàng) lưu ở bảng tham chiếu `gh_demand_params(item_id, beta, is_assumption = true)`, tính một lần khi sinh dữ liệu: `βᵢ = 0,5 × K × Σ_{b ∈ Bᵢ} p_golden_hour_b / n_b`, với `K = 20` = số người thật mà mỗi người mua mô phỏng đại diện (giả định), với `Bᵢ` = người mua mô phỏng mà sở thích **không loại** món i (không vi phạm dị ứng/không cay/chay của họ) và `n_b` = số món trong cụm mà b không loại; nhờ chia cho `n_b`, mỗi người mua đóng góp tổng cộng `0,5 × p_golden_hour_b` cho cả cụm (không bị nhân theo số món). Làm tròn 2 chữ số.
- **Theo mức giá** (khóa theo mức, không theo % giảm thực sau làm tròn):

| Mức giá ℓ | conv(ℓ) | θ(ℓ) |
|---|---|---|
| ⌊0,8p⌋ | 0,35 | 0,10 |
| ⌊0,7p⌋ | 0,55 | 0,15 |
| ⌊0,6p⌋ | 0,75 | 0,20 |

- **Kịch bản dùng cho tối ưu (T3, T4):** `Gᵢˢ(ℓ) = F⁻¹_Poisson(ξᵢˢ; βᵢ·conv(ℓ))`, với `ξᵢˢ ~ U(0,1)` lấy từ luồng ngẫu nhiên tên `gh` của SG; **cùng** `ξᵢˢ` cho mọi mức ℓ để so sánh các mức giá công bằng.
- **Hiện thực hóa trong Trình mô phỏng (cùng mô hình với T4):** khi ưu đãi của món i được mở ở mức ℓ: (a) khách **mới** = `Poisson(βᵢ·conv(ℓ))`, chia vào các giờ của khung theo quy tắc chia đều số nguyên (phần dư cho giờ sớm nhất); (b) khách **chuyển kênh** rút **theo từng giờ** h của khung: `Binomial(W₂ₕ, θ(ℓ))` với `W₂ₕ` = khách vãng lai thật của giờ h, và được trừ khỏi đúng giờ đó (không bao giờ âm). Trong mỗi giờ, **khách mới được phục vụ trước**, khách chuyển kênh sau. Khách chuyển kênh gặp ưu đãi đã hết suất thì rời đi (không mua giá gốc). Lượt đặt giữ của tác nhân giờ vàng có giờ mô phỏng = đầu giờ h, `buyer_id` ảo `gh_<item_id>_<số thứ tự>`, `is_channel_switch` đúng theo loại khách. Khách giờ vàng của tác nhân **đặt giữ thì luôn đến lấy** trong cùng bước giờ (mức chuyển đổi đã nằm trong `conv(ℓ)`), nên số bán giờ vàng = `min(k, khách mới + khách chuyển kênh)` đúng như T4. Tình huống hết hạn giữ chỗ chỉ phát sinh từ thao tác của giám khảo.
- `sim_truth_demand` chỉ chứa nhu cầu **vãng lai** theo giờ. Suất đặt trước và khách giờ vàng của tác nhân sinh từ `synthetic_buyers` và `gh_demand_params` bằng luồng ngẫu nhiên theo seed phiên.

### 10.4. Tác nhân mô phỏng (luật cố định)

| Tác nhân | Hành vi |
|---|---|
| Người mua | **Gói bữa trưa** của ngày T: có sẵn trong dữ liệu khởi tạo, số suất mỗi món ~ `Poisson(λ_plan,i)` (cùng tỉ lệ với kênh `preorder_meal_plan` của lịch sử, không vượt `cap_pre`), người mua ẩn danh `pre_<item>_<n>`. **Đặt trong ngày:** mỗi món ~ `Poisson(λ_sd,i)` suất (cùng tỉ lệ với kênh `preorder_same_day`), chia theo tỉ lệ số giờ của hai khung (20:00–06:00: 10/14, 06:00–10:00: 4/14) bằng phân phối nhị thức, thực hiện khi vào P3/P4 qua dịch vụ UC-B03 với người mua ẩn danh `sd_<item>_<n>`; bị từ chối (BR-07/BR-09) thì bỏ. Nhờ cùng tỉ lệ với lịch sử, dự báo D2 không bị lệch hệ thống. Khách giờ vàng theo mô hình mục 10.3. Người mua ẩn danh đến lấy với xác suất `p̄_pickup` (trung bình của `synthetic_buyers`); 40 người mua mô phỏng có hồ sơ chỉ dùng để tính `βᵢ`. Lượt đến lấy của tác nhân được tự xác nhận ở mọi quán, kể cả M01 (nhãn `auto_agent`). |
| Quán M02–M08 | Tự xác nhận nhu cầu đề xuất; duyệt kế hoạch nấu đề xuất; báo đúng tồn; đăng giờ vàng theo phương án đề xuất. Có nhãn `auto_agent`. |
| Thị trường | Mỗi khoảng giờ: khách vãng lai đến theo `sim_truth_demand`, mua nếu còn tồn tự do (cạn hàng → mất khách); trong 18–21 giờ áp dụng chuyển kênh θ nếu có giờ vàng. |

### 10.5. So sánh mô phỏng: "cách làm thông thường"

Trên **cùng** nhu cầu ẩn của ngày T, Trình mô phỏng chạy chính sách cơ sở, cho từng quán:
- **Lượng nấu** món i, chia hai mẻ như hệ thống: mẻ trưa `ceil(m × ρ_L × 1,1)`, mẻ chiều `ceil(m × (1 − ρ_L) × 1,1)` với `m` = trung bình tổng bán quan sát mọi kênh của món i trong 7 ngày T−8…T−2; mẻ trưa còn dư bị bỏ lúc 16:00 như hệ thống; giới hạn bởi sức nấu (nếu vượt: nhân tỉ lệ, làm tròn xuống, phần còn thiếu chia cho các món có phần lẻ lớn nhất; hòa → `item_id` nhỏ hơn).
- **Nguyên liệu:** mua `max(0, Σᵢ BOMᵢⱼ × lượng nấu − tồn còn hạn)` theo nghiệm T2a (mua riêng, cùng hạn mức). Giá vốn từng món tính bằng FEFO trên **bản sao bóng** của lô đầu ngày T + lô mua của baseline, cùng thứ tự và quy tắc làm tròn như thế giới có hệ thống (BR-16), ghi vào `baseline_ingredient_cost_vnd`.
- **Luồng ngẫu nhiên:** mọi lần rút ngẫu nhiên của Trình mô phỏng được khóa theo **khóa nghiệp vụ** (seed phiên, quán, món, giờ, tên đại lượng), không theo UUID, để INV-12 đúng.
- **Khách:** khách vãng lai theo `sim_truth_demand`; trong mỗi giờ, **khách vãng lai thật được phục vụ trước**, sau đó đến khách quy đổi từ suất đặt trước; mỗi suất đặt trước của ngày T **có lượt đến lấy** trong thế giới có hệ thống (dùng **cùng** lượt rút `p_pickup`; suất của giám khảo tính là có đến) trở thành **một khách vãng lai** đến trong khung lấy món 11:00–13:30 (chia đều số nguyên cho các giờ 11, 12, 13, phần dư cho giờ sớm nhất), mua giá niêm yết nếu còn; khách giờ vàng "mới" không tồn tại (không có giảm giá).
- **Không giờ vàng:** phần còn lại lúc đóng ngày bị bỏ. So sánh: suất bỏ đi, lãi gộp, chi phí nguyên liệu, tiền người mua bỏ ra. Hiển thị với nhãn **"kết quả mô phỏng, không phải số liệu thực tế"**. Đây là cơ sở của North Star (mục 1.4).

### 10.5b. Độ bền của kết quả (tránh "tự chứng minh")

- Trình mô phỏng **không** dùng đúng tham số mà bộ tối ưu giả định: mỗi phiên rút `conv`, `θ`, `β` thật từ giá trị giả định nhân hệ số `U(0,7; 1,3)` (luồng ngẫu nhiên của phiên), nên bộ tối ưu phải ra quyết định khi tham số của nó **sai lệch** so với "thực tế" mô phỏng.
- Báo cáo đánh giá (tài liệu, slide) dùng **≥ 30 seed**: trung vị, khoảng (min–max) và **% số ngày hệ thống thua** cách làm thông thường; kèm độ nhạy theo hệ số nấu của cách làm thông thường ∈ {1,0; 1,1; 1,2; 1,3}.
- Giám khảo có thể bấm "Phiên với seed ngẫu nhiên" (UC-C01) thay vì seed mặc định.
- Tỉ lệ chuyển kênh θ và mức chuyển đổi conv là **giả định**; giá trị thật phải đo bằng thử nghiệm A/B khi MoMo triển khai.

### 10.6. Chỉ số theo dõi (hiển thị cho quán và trong slide, đều là mô phỏng)

| Nhóm | Chỉ số | Công thức |
|---|---|---|
| North Star | Suất không bị bỏ | baseline_discarded − discarded (demo: một ngày mô phỏng; triển khai thật: cộng 7 ngày) |
| Chỉ số chặn | Khách vãng lai bị lỡ | `walk_in_lost` so với `baseline_walk_in_lost` (định nghĩa ở `day_close`) — **luôn hiển thị cạnh North Star** |
| Chỉ số chặn | Lãi gộp | gross_profit_vnd so với baseline_gross_profit_vnd — **luôn hiển thị cạnh North Star** |
| Quán | Tỉ lệ bỏ | discarded / cooked |
| | Tiết kiệm gom đơn | Σ saving_vnd |
| | Lãi gộp so với cách cũ | gross_profit_vnd − baseline_gross_profit_vnd |
| Người mua | Tiền tiết kiệm | Σ (p − giá trả) × qty |
| Rủi ro ăn mòn | Tỉ lệ chuyển kênh | gh_switched / gh_sold — trong demo chỉ phản ánh giả định θ (mục 10.5b), **không** phải bằng chứng kiểm soát ăn mòn |
| Quán | Lãng phí nguyên liệu | Σ `cost_vnd` của movement `expired` (VND) |
| AI | Sai số dự báo trên tập test | MAE, WAPE so với baseline (đo một lần, ghi trong tài liệu) |

---

## 11. Giao diện (màn hình chính)

| Màn hình | Vai | Nội dung | UC |
|---|---|---|---|
| Trang chủ | Giám khảo | Giới thiệu 1 câu, nút "Trải nghiệm ngay", hướng dẫn 3 bước | C01 |
| Thanh đồng hồ (luôn hiển thị) | Giám khảo | Giai đoạn hiện tại, giờ mô phỏng, nút "Sang giai đoạn tiếp", việc cần duyệt; khi `pending_decision` khác null → mở hộp thoại quyết định (khôi phục được sau khi tải lại trang). Mọi tab gọi `GET /clock` mỗi 5 giây và tải lại dữ liệu khi `version` hoặc `epoch` đổi | C02 |
| Thẻ North Star | Quán | Số suất không bị bỏ + hai chỉ số chặn; nếu số khách bị lỡ cao hơn cách cũ → **không** hiển thị nhãn "giảm lãng phí", thay bằng cảnh báo "giảm lãng phí do nấu ít, làm mất khách" | M09 |
| Người mua · Gói bữa trưa | Người mua | Ô nhập câu nói, intent đã hiểu, gói 5 ngày + lý do, xác nhận | B01, B02 |
| Người mua · Đặt trong ngày | Người mua | Ô nhập, danh sách gợi ý, đặt | B03 |
| Người mua · Giờ vàng | Người mua | Ô nhập, combo + tiết kiệm, đặt giữ, đồng hồ đếm hạn giữ | B04, B05 |
| Người mua · Đơn của tôi | Người mua | Mã lấy món, trạng thái, tiết kiệm | B06 |
| Quán · Hôm nay | Quán | Dòng thời gian trong ngày, việc cần làm theo giai đoạn | — |
| Quán · Nguyên liệu & Gom đơn | Quán | Câu nói cập nhật tồn, nhu cầu, kết quả gom đơn, tiết kiệm | M01, M03, M04 |
| Quán · Kế hoạch nấu | Quán | Suất đặt trước, dự báo P10–P90, đề xuất, duyệt | M05 |
| Quán · Giờ vàng | Quán | Báo tồn, các phương án, đăng | M07, M08 |
| Quán · Lấy món | Quán | Nhập mã lấy món | M06 |
| Quán · Tổng kết | Quán | Chỉ số ngày, so sánh mô phỏng | M09 |

---

## 12. Bất biến hệ thống (kiểm tra tự động)

| Mã | Bất biến | Kiểm tra bằng |
|---|---|---|
| INV-01 | Mọi đại lượng là số nguyên. Giá, chi phí, số suất, số gói, lượng nguyên liệu **mô tả trạng thái** đều ≥ 0. Các cột **biến động hoặc kết quả** được phép âm: `inventory_movements.qty_delta`, sự kiện `count_adjust`, `day_close.gross_profit_vnd`, `baseline_gross_profit_vnd`, `cook_plans.expected_profit_vnd`. | Kiểu dữ liệu + ràng buộc CHECK |
| INV-02 | `qty_remaining` của ưu đãi, lô nguyên liệu không bao giờ âm; nhóm đặt giữ không bao giờ được giữ một phần. | CHECK + test tranh chấp (2 yêu cầu cùng lấy suất cuối) + test combo thiếu một dòng |
| INV-03 | Σ suất đặt trước theo (món, ngày), trừ trạng thái `cancelled`, ≤ `cap_pre`. | Test + truy vấn kiểm toán |
| INV-04 | Không có suất đặt trước `held` cho ngày T khi `sim_now ≥ T−1 19:00`. | Test chuyển giai đoạn |
| INV-05 | `saving_vnd ≥ 0` với mọi quán tham gia; Σ cost phân bổ = Σ line_cost; tổng số gói mua từ mỗi chào hàng ≤ `avail_sj`. | Kiểm tra sau solver |
| INV-06 | Cân bằng suất **theo từng (món, mẻ)**, **từ khi mẻ đó được nấu** trở đi: **cooked + Σ count_adjust = preorder_picked + walk_in_sold + gh_sold + discarded + open_preorders + open_gh + free_stock**, trong đó `open_preorders` = suất đặt trước `locked` chưa lấy, `open_gh` = `qty_remaining` + suất đang `held` của ưu đãi, `free_stock` ≥ 0. Sau đối soát cuối ngày (UC-M09): `open_preorders = open_gh = 0`, `free_stock = 0` và `discarded` = số dư quán báo. | Test cân bằng sau mỗi giai đoạn |
| INV-07 | Mọi món: `L ≤ c_L ≤ L + P90(W_L)` và `0 ≤ c_D ≤ P90(W_D)` (BR-06); suất mẻ trưa không bán sau 16:00; giờ vàng chỉ chứa suất mẻ chiều (BR-27). | Test kế hoạch nấu, test sổ suất |
| INV-08 | Mọi ưu đãi: `price ≥ f`, `price ∈ Λ`, `window_end ≤ 16:00 + max_hold_hours`, `qty_total ≤ tồn tự do mẻ chiều lúc đăng`, và chỉ chứa suất mẻ chiều (BR-27). | Validator dịch vụ + test |
| INV-09 | Không gợi ý món vi phạm ràng buộc cứng của người mua (kể cả `null`). | Test bộ lọc với dữ liệu biên |
| INV-10 | Dự báo chỉ dùng dữ liệu bán `≤ T−2`, các trường lịch cố định (thứ, ngày lễ), `rain_forecast` và số suất đã khóa lúc 19:00; không đặc trưng nào tham chiếu `sim_truth_demand` hay `calendar_features.rain`. | Test rò rỉ + kiểm tra import mã nguồn |
| INV-11 | Dữ liệu phiên A không đọc/ghi được từ phiên B. | Test cô lập phiên |
| INV-12 | Cùng `seed` + cùng thao tác ⇒ cùng kết quả mô phỏng, với điều kiện các lần chạy có cùng `solver_status`, `fallback_used` **và cùng `ai_runs.output` của H1/H2** (kiểm thử dùng `LLM_MODE=replay`, mục 16.3) (bộ canh giờ thật và hạn mức Gemini phụ thuộc tải máy chủ, đã được ghi ở `ai_runs`). | Test tái lập |
| INV-13 | Mọi output LLM qua kiểm tra schema trước khi dùng; không output LLM nào ghi trực tiếp vào DB. | Kiến trúc + test |

Ghi chú về INV-06: suất `no_show` rời `open_preorders` và quay lại `free_stock`, sau đó có thể được bán tiếp (vãng lai/giờ vàng) hoặc bị bỏ; doanh thu của suất `no_show` đã được ghi ở kênh đặt trước (khách đã trả trước) — khi suất đó bán lại, doanh thu lần hai cũng được ghi. Đây là hành vi đúng của mô hình trả trước.

---

## 13. Truy vết (Traceability)

| Use Case | Mô-đun AI | Bảng ghi | API | Bất biến/Quy tắc |
|---|---|---|---|---|
| C01 | — | session_creations, demo_sessions, merchant_settings, item_settings, ingredient_lots, inventory_movements, preorders (của tác nhân), pickup_codes | /sessions, /sessions/reset | INV-11, INV-12 |
| C02 | (theo giai đoạn) | demo_sessions (+ mọi bảng của các việc tự động) | /clock, /clock/advance | Luật 1–7 mục 2.2 |
| M02 | — | item_settings, merchant_settings | /merchant/items/{id}/settings, /merchant/settings | BR-01, BR-07 |
| B02 | — | preorders | /buyer/preorders/{id} | BR-07, BR-08, BR-18 |
| S01 / S01b | D1, D2, SG, T1 | preorders, forecasts, groupbuy_needs, groupbuy_participation | (đồng hồ) | BR-08, BR-13, INV-04 |
| S07 | G1 | preorders, pickup_codes | (đồng hồ) | BR-07, BR-09, BR-26 |
| S08 | D1, SG, T3 | cook_plans, inventory_movements, portion_events | (đồng hồ) | BR-06, BR-24, INV-07 |
| S09 | D1, SG, T4 | golden_hour_recommendations, golden_hour_offers, portion_events | (đồng hồ) | BR-04 |
| S10 | — | golden_hour_offers, reservation_groups, reservation_lines, portion_events | (đồng hồ) | BR-05, BR-11, BR-22 |
| S04 | — | preorders, portion_events | (đồng hồ, 13:30) | BR-10 |
| S05 | — | reservation_groups, reservation_lines, golden_hour_offers | (đồng hồ) | BR-11, BR-22 |
| M01 | H2 | ingredient_lots, inventory_movements, groupbuy_needs và groupbuy_participation (tính lại/xóa ở P1) | /merchant/nl/parse, /merchant/ingredients/adjust | BR-16, BR-23, INV-01 |
| M03 | D1, D2, SG, T1 | groupbuy_needs, groupbuy_participation, forecasts | /merchant/groupbuy/needs(/confirm) | BR-13, BR-15, INV-10 |
| S02 / M04 | T2a, T2 | groupbuy_cycles, groupbuy_participation, groupbuy_purchase_lines, groupbuy_allocations, groupbuy_merchant_summary | /merchant/groupbuy/result | BR-14, BR-15, INV-05 |
| S03 | — | ingredient_lots | (đồng hồ) | BR-16 |
| B01 | H1, G1, T5 | meal_plan_proposals, meal_plans, preorders, pickup_codes | /buyer/intent, /buyer/meal-plans(/propose) | BR-07, BR-08, BR-12, BR-17, BR-18, BR-26, INV-03 |
| B03 | H1, G1 | preorders, pickup_codes | /buyer/intent, /buyer/same-day/search, /buyer/preorders | BR-07, BR-09, BR-18, BR-26, INV-03 |
| M05 | D1, SG, T3 | cook_plans, portion_events, inventory_movements | /merchant/cook-plan(/approve) | BR-06, BR-09, BR-16, BR-24, BR-25, INV-07 |
| M07 | H2, T4 | stock_checkpoints, portion_events, golden_hour_recommendations | /merchant/stock-expected, /merchant/stock-checkpoints | INV-06 |
| M08 | D1, SG, T4 | golden_hour_recommendations, golden_hour_offers, portion_events (gh_allocate, gh_return) | /merchant/golden-hour/* | BR-02, BR-03, BR-04, BR-05, BR-19, INV-08 |
| B04 / B05 | H1, G1, T6 | reservation_groups, reservation_lines, golden_hour_offers, pickup_codes | /buyer/intent, /buyer/golden-hour/search, /buyer/reservations(/{id}/cancel) | BR-11, BR-12, BR-17, BR-18, BR-22, INV-02, INV-09 |
| M06 / B06 | — | preorders, reservation_groups, portion_events | /merchant/pickups/confirm, /buyer/orders/{id}/self-pickup | BR-22 |
| S06 / M09 | H2 | day_close, stock_checkpoints, portion_events, golden_hour_offers, reservation_groups | /merchant/day-summary, /merchant/stock-checkpoints | BR-20, BR-21, INV-06, INV-13 |

---

## 14. Giới hạn đã biết (ghi trung thực)

1. Toàn bộ dữ liệu và kết quả là **mô phỏng**; không chứng minh hiệu quả ngoài thực tế (đúng quan điểm Q1, Q2).
2. Giả định các món độc lập về nhu cầu; một lần quyết định nấu mỗi ngày; một khung giờ vàng.
3. Tham số giờ vàng (`conv`, `θ`) là giả định; cần MoMo ước lượng từ dữ liệu thật.
4. Không có giao diện nhà cung cấp, không có thanh toán thật, không giao hàng đến người mua (người mua tự đến lấy).
5. Mỗi phiên chỉ mô phỏng **một ngày T**; gói bữa trưa các ngày sau T được lưu nhưng không mô phỏng. Vòng phản hồi "dữ liệu ngày T → dự báo ngày T+1" là **thiết kế, chưa trình diễn** trong demo.
9. Mẻ chiều được quyết định lúc 10:00; chưa điều chỉnh lại lúc 15:30 theo số bán buổi chiều (cải tiến khi triển khai: dự báo có điều kiện theo giờ).
10. Mô-đun H dùng được với **bất kỳ** LLM có structured output; khi triển khai, MoMo có thể thay bằng mô hình của mình để dữ liệu người dùng (kể cả thông tin dị ứng) không ra khỏi hạ tầng MoMo. "Vay vốn nhập hàng" là **tầm nhìn**, chưa có cơ chế trong thiết kế này.
11. Quán có 4 điểm chạm mỗi ngày (P1, P4, P6, P8); mỗi điểm có phương án mặc định do AI đề xuất để duyệt **một chạm**.
6. T4 dùng kịch bản nhu cầu cả ngày nhân tỉ lệ theo giờ, chưa cập nhật theo số đã bán đến 16:00 (cải tiến sau: dự báo có điều kiện theo giờ).
7. "Không quán nào thiệt" được so với mua riêng **trong phần hàng chia theo tỉ lệ nhu cầu** khi nhà cung cấp có giới hạn hàng.
8. Nhãn của ngày hết hàng là **ước lượng lại** theo tỉ lệ giờ (D1), không phải nhu cầu quan sát được.

## 15. Thay đổi so với các đề xuất trước (để nhất quán)

| Trước | Nay | Lý do |
|---|---|---|
| "Giá giờ vàng không thấp hơn giá đặt trước" | Bỏ ràng buộc này (BR-03) | Đặt trước là bữa trưa, giờ vàng là bữa tối; giữ ràng buộc sẽ làm giờ vàng mất ý nghĩa. Ăn mòn được kiểm soát bằng BR-05 và phương án mặc định T4 (đã tính θ), và được đo (mục 10.6). |
| Giờ vàng 17:00–21:00 | 18:00–21:00, chỉ cho suất mẻ chiều | Giảm ăn mòn chủ yếu nhờ **giới hạn số suất** (T4 đã tính θ) và chỉ xả hàng dư; khung giờ có thể tinh chỉnh khi có dữ liệu thật. |
| Nấu một lần lúc 10:00, bán giờ vàng buổi tối | Hai mẻ (10:00, 16:00), thời hạn giữ do hệ thống quy định, giờ vàng chỉ cho mẻ chiều | An toàn thực phẩm: không bán buổi tối đồ nấu từ sáng. |
| Mặc định tự mua riêng khi quán chưa xác nhận | Mặc định **không** tự đặt hàng, gửi danh sách đi chợ | AI không tự hành động thay quán (Q5). |
| Đặt trước trong ngày trước 10:00 | Mở từ T−1 20:00 đến T 10:00 | Chỉ nhận đặt khi đã biết nguyên liệu mua cho ngày T (BR-09). |
| Khóa gói tuần không rõ giờ | Khóa từng ngày lúc T−1 19:00 | Để gom đơn (20:00) dùng được số đã khóa. |
| North Star "suất ăn được giải cứu" | "Suất ăn không bị bỏ đi" so với cách làm thông thường | Bản cũ giảm khi dự báo tốt hơn. |
| "Chuẩn bị nhiều hơn vì có giờ vàng" | Cấm nấu vượt P90 vãng lai + suất đặt trước (BR-06) | Tránh khuyến khích làm dư. |
| Giải thích do LLM viết | Giải thích bằng mẫu câu từ dữ kiện (BR-21) | Không để LLM tạo số liệu. |
| Dự báo dùng lag 1 ngày | Dữ liệu đến T−2 | Lúc 19:00 ngày T−1 chưa có số bán của T−1. |
| Đặt giữ từng món riêng | Nhóm đặt giữ (combo) tất cả hoặc không, một mã lấy món | Tránh giữ dở dang khi 2 người chọn 2 món. |
| Suất giờ vàng tính theo giá giờ vàng khi lập kế hoạch nấu | Tính theo giá trị thu hồi `min(ḡ, κ)` | Không để kế hoạch nấu có lãi từ việc nấu dư. |

## 16. Triển khai miễn phí và Gemini (quyết định 02/12/2026)

Quyết định của nhóm: **hosting miễn phí** (chấp nhận rủi ro) và **Gemini** cho mô-đun H1/H2. Mục này đặt ràng buộc kỹ thuật để sản phẩm vẫn ổn định trên gói miễn phí.

### 16.1. Ràng buộc thiết kế do gói miễn phí

| Ràng buộc | Quy định |
|---|---|
| RAM | Toàn bộ ứng dụng (FastAPI + mô hình) chạy được trong **≤ 512 MB**. Không dùng PyTorch lúc chạy: E5-small chạy bằng **ONNX Runtime** (bản lượng tử hóa int8), embedding món tính sẵn lúc build và lưu file `.npy`. CatBoost nạp từ file `.cbm`. |
| Ngủ / khởi động lạnh | Ứng dụng nạp mô hình một lần khi khởi động; `/ready` chỉ trả 200 khi đã nạp xong. Giao diện hiển thị "Đang khởi động máy chủ (~30–60 giây)" khi `/ready` chưa sẵn sàng. Một dịch vụ ping miễn phí gọi `/health` định kỳ (≤ 10 phút/lần) để hạn chế ngủ. Ping không thay đổi sản phẩm nên không vi phạm quy định cấm cập nhật sau hạn nộp. |
| Đĩa tạm thời | Ổ đĩa của container có thể bị xóa khi khởi động lại → **dữ liệu phiên lưu ở PostgreSQL bên ngoài** (gói miễn phí của nhà cung cấp Postgres có lưu trữ bền vững). Mô hình và dữ liệu tham chiếu nằm trong image. |
| CPU yếu | Giới hạn solver tính bằng **thời gian tất định** của CP-SAT (`max_deterministic_time`: T2a = 2 mỗi quán, T2 lần một = 10, T2 lần hai = 5, T3 lần một = 5, T3 lần hai = 5, T5 = 3 đơn vị) để kết quả tái lập được (INV-12). Thêm một bộ canh **giờ thật 30 s** chỉ để kích hoạt dự phòng (`solver_status = TIMEOUT_WALL`): T2 → `fallback_standalone`; T3 → đề xuất `cᵢ = Lᵢ + P50(Wᵢ)`; nếu thiếu nguyên liệu/sức nấu thì giảm dần phần `P50(Wᵢ)` của các món, **không bao giờ dưới `Lᵢ`** (`cᵢ = Lᵢ` luôn khả thi); T5 → gán tham lam theo điểm. Lần giải thứ hai của T2 (tối đa hóa tiết kiệm nhỏ nhất) hết giới hạn → giữ nghiệm lần một. T4, T6 là duyệt toàn bộ nên luôn nhanh. |
| Mã nguồn | Không dùng nền tảng mà mã nguồn của app hiển thị công khai trong thời gian thi (thể lệ cấm chia sẻ mã nguồn cho đội khác). |

### 16.2. Lựa chọn nền tảng (xác minh khi tạo tài khoản)

Chính sách gói miễn phí thay đổi thường xuyên; tài liệu chính thức của Hugging Face hiện ghi Docker Space cần gói trả phí, nên **không mặc định** nền tảng nào. Tiêu chí chọn, theo thứ tự: (1) chạy Docker, (2) RAM ≥ 512 MB, (3) HTTPS công khai, (4) không bắt buộc công khai mã nguồn, (5) đủ giờ chạy liên tục đến hết 11/12/2026, (6) cho phép ping giữ thức. Nếu không nền tảng miễn phí nào đạt (1)–(5), báo lại nhóm trước khi triển khai.

### 16.3. Gemini cho H1/H2

| Hạng mục | Quy định |
|---|---|
| Model | Dòng Gemini Flash hỗ trợ structured output; **model ID cụ thể xác minh bằng API key của nhóm** khi cài đặt và ghi vào `ai_runs.model_version`. |
| Đầu ra | Dùng JSON Schema của H1/H2 làm schema đầu ra bắt buộc; luôn kiểm tra lại bằng Pydantic. |
| Hạn mức gói miễn phí | Hạn mức tính theo project (yêu cầu/phút, token/phút, yêu cầu/ngày), không cố định. Ứng dụng tự giới hạn: tối đa 6 lời gọi/phút mỗi phiên và một bộ đếm toàn cục; vượt mức → dùng bộ phân tích dự phòng. |
| Bộ nhớ đệm | Cache kết quả **LLM hợp lệ** theo (màn hình, văn bản đã chuẩn hóa) trong 24 giờ: câu mẫu giám khảo hay thử không tốn hạn mức. Kết quả của bộ phân tích dự phòng **không** được cache. |
| Chế độ kiểm thử | `LLM_MODE=replay`: H1/H2 trả kết quả ghi sẵn theo văn bản (không gọi Gemini) để test tái lập; đồng hồ giờ thật (TTL đề xuất gói, cờ đang tua) được tiêm vào để test điều khiển được. |
| Lỗi | Hết giờ (5 s), lỗi 429 hoặc lỗi khác → bộ phân tích luật dự phòng, gắn nhãn "chế độ dự phòng" (mục 7.2). Không bao giờ chặn luồng chính vì LLM. |
| Bí mật | `GEMINI_API_KEY` chỉ ở biến môi trường của server; không nằm trong mã nguồn, log, ZIP nộp bài. |
| Dữ liệu gửi đi | Chỉ gửi câu người dùng gõ và danh sách tên nguyên liệu/món giả lập; không gửi dữ liệu cá nhân. |

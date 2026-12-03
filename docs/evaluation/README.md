# Đánh giá trên 30 seed (mô phỏng — không phải số liệu thực tế)

Chạy: `cd backend && uv run python ../scripts/evaluate.py --seeds 30` · Kết quả thô: `summary_30_seeds.json`.

Mỗi seed là **một ngày T khác nhau**: nhu cầu khách vãng lai rút lại từ phân phối sinh dữ liệu, và tham số giờ vàng (conv, θ, β) của Trình mô phỏng lệch ×U(0,7; 1,3) so với giả định của bộ tối ưu (§10.5b). Quán của giám khảo chấp nhận mọi đề xuất. Số liệu là tổng **cả cụm 8 quán**, so với "cách làm thông thường" (§10.5) trên **cùng** nhu cầu.

| Chỉ số (cả cụm, mỗi ngày) | Trung vị | Thấp nhất – cao nhất | % ngày hệ thống kém hơn |
|---|---|---|---|
| Lãi gộp tăng thêm | **+1.540.600đ** | +794.297đ – +2.148.199đ | **0%** |
| Tiết kiệm nhờ gom đơn (D) | **1.119.850đ** | 1.073.400đ – 1.170.100đ | 0% (BR-14: không quán nào trả nhiều hơn) |
| Khách bị lỡ (hệ thống − cách cũ) | **−5** | −28 – +26 | 26,7% |
| Suất ăn không bị bỏ (cách cũ − hệ thống) | +0,5 | −30 – +28 | 46,7% |
| Cả ba cùng không kém | | | đạt ở 50% số ngày |

**Đọc kết quả một cách trung thực**
- Giá trị chắc chắn nhất trong mô phỏng là **lãi gộp** (mọi ngày đều cao hơn) và **tiết kiệm nguyên liệu nhờ gom đơn** (~1,1 triệu đồng/đêm cho 8 quán, chi phí nguyên liệu thấp hơn ~9%).
- **Số suất bỏ đi ngang với cách làm thông thường**: kế hoạch nấu cân bằng giữa bỏ đi và lỡ khách (phạt mỗi suất bỏ và mỗi khách lỡ bằng 0,5 giá bán, §7.7). Trong dữ liệu giả lập, nhiễu nhu cầu từng ngày (NegBin) lớn, nên dự báo không thể "biết trước" tốt hơn trung bình 7 ngày quá nhiều. Vì vậy chúng tôi **không** tuyên bố North Star "giảm lãng phí" như một kết quả đã chứng minh; thẻ North Star trong sản phẩm chỉ hiện nhãn "giảm lãng phí" khi cả hai chỉ số chặn đạt.
- Thử nghiệm độ nhạy (10 seed): phạt lỡ khách thấp (μ = 0) → bỏ đi ít hơn ở 10/10 ngày nhưng lỡ khách nhiều hơn rõ; μ = p → lỡ khách ít hơn nhưng bỏ đi nhiều hơn. Đây là đánh đổi thật, quán có thể chọn.
- Khi MoMo triển khai: dữ liệu thật (đơn trong app, số dư cuối ngày quán báo) sẽ cho biết nhu cầu có quy luật hơn nhiễu giả lập hay không — đó là nơi dự báo tạo khác biệt.

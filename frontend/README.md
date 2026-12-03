# SmartMarket AI · Frontend (bản demo, dữ liệu giả lập)

React 18 + Vite 5 + TypeScript (strict) + Tailwind CSS 3 + TanStack Query 5 + React Router 6. UI tiếng Việt, mobile-first.

## Chạy

```bash
cd frontend
npm ci
npm run dev        # http://localhost:5173, proxy /api → http://localhost:8000 (FastAPI)
npm run dev:mock   # API giả trong trình duyệt (chỉ để xem giao diện; ?mock_phase=P6 để nhảy giai đoạn)
npm run build      # → frontend/dist (FastAPI phục vụ ở "/", SPA fallback; API ở /api/v1 cùng origin)
```

Cổng chất lượng (đều phải sạch): `npm run typecheck`, `npm run lint` (0 warning), `npm test` (vitest), `npm run build`.

Mock (`src/mock/`) chỉ được nạp khi `vite --mode mock`; hằng `__MOCK__` = `false` khi build nên mã mock không có trong `dist/`.

## Cấu trúc

| Thư mục | Nội dung |
|---|---|
| `src/api/types.ts` | **Mọi** kiểu request/response của API v1 (hợp đồng với backend, xem `API_ASSUMPTIONS.md`) |
| `src/api/client.ts`, `idempotency.ts`, `errors.ts`, `endpoints.ts` | fetch wrapper (`credentials: 'include'`), `Idempotency-Key` theo thao tác (dùng lại khi thử lại), mã lỗi → tiếng Việt |
| `src/hooks/clock.tsx` | Thăm dò `GET /clock` mỗi 5 s, tải lại mọi dữ liệu khi `version`/`epoch` đổi, tua đồng hồ, hộp thoại quyết định |
| `src/lib/` | Hàm thuần: định dạng tiền/giờ mô phỏng, đếm ngược theo phút mô phỏng, đồng hồ P0–P8, luật thẻ North Star |
| `src/pages/merchant`, `src/pages/buyer` | Màn hình §11 |

## Quy tắc hiển thị

- Tiền `32.000đ`; giờ mô phỏng `Thứ Năm 10/12 · 18:00` (luôn theo giờ Việt Nam, không phụ thuộc múi giờ máy).
- Hạn giữ đếm bằng **phút mô phỏng** (`hold_expires_at − sim_now`), không bao giờ theo giờ thật.
- Mọi KPI gắn nhãn "mô phỏng"; lời giải thích hiển thị nguyên văn từ server (BR-21); client không tự tính số liệu nghiệp vụ.
- Thẻ North Star luôn kèm hai chỉ số chặn; nếu số khách vãng lai bị lỡ cao hơn cách cũ → thay nhãn bằng cảnh báo "giảm lãng phí do nấu ít, làm mất khách"; lãi gộp thấp hơn → không công bố "giảm lãng phí".

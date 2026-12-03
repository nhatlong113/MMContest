# SmartMarket AI — MoMo Tech Contest 2026

Trợ lý AI cho quán ăn nhỏ quanh trường/văn phòng: **ba quyết định mỗi ngày** để bớt đồ ăn bỏ đi, bớt mất khách và tăng lãi:

| | Khi nào | Quyết định | AI |
|---|---|---|---|
| **D · Đi chợ chung** | T−1 19:00 → 20:00 | Mua bao nhiêu nguyên liệu, gom đơn với quán lân cận (không quán nào trả nhiều hơn mua riêng) | Dự báo CatBoost + kịch bản, MILP CP-SAT |
| **B · Đặt trước** | đến T 10:00 | Người mua đặt bữa trưa bằng một câu nói; quán nấu hai mẻ (10:00, 16:00) sát nhu cầu | NLU tiếng Việt, E5, CP-SAT |
| **A · Giờ vàng** | 16:00 → 18:00–21:00 | Xả đúng phần mẻ chiều dư với giá 80/70/60% (≥ giá sàn), giữ chỗ 30 phút | Tối ưu theo kịch bản |

> **Mọi dữ liệu là giả lập.** Bản demo chạy trên một ngày mô phỏng (Thứ Năm 10/12/2026) với đồng hồ mô phỏng P0→P8; giám khảo đóng vai quán **M01 · Cơm Tấm Cô Ba** và người mua **Minh**; 7 quán và ~40 người mua khác là tác nhân mô phỏng.

## Tài liệu
- Đề xuất ý tưởng 3 trang: `docs/de-xuat-y-tuong/SmartMarket_AI_De_xuat_y_tuong.pdf`
- Đặc tả hệ thống (nguồn chuẩn): `docs/design/SYSTEM_DESIGN.md` (+ PDF)
- Kế hoạch mã nguồn: `docs/design/CODE_PLAN.md`
- Đánh giá trên nhiều seed: `docs/evaluation/`
- Khai báo AI & tài sản bên thứ ba: `THIRD_PARTY_ASSETS.md`

## Chạy trên máy
Yêu cầu: Python 3.12 + [uv](https://docs.astral.sh/uv/), Node 22.

```bash
cd frontend && npm ci && npm run build && cd ..
```

```bash
cd backend && uv sync && uv run uvicorn app.main:create_app --factory --port 8000
```

Mở http://localhost:8000 → "Trải nghiệm ngay". Không có `GEMINI_API_KEY` thì hệ thống dùng bộ phân tích câu nói theo luật (có ghi rõ trên giao diện). Cấu hình: `.env.example`.

## Kiểm thử
```bash
cd backend && uv run ruff check app tests ../scripts && uv run mypy && uv run pytest -q
```

```bash
cd frontend && npm run typecheck && npm run lint && npm test
```

## Triển khai
Một container (`Dockerfile`): FastAPI phục vụ API `/api/v1` và giao diện React đã build. `render.yaml` cho Render (gói miễn phí); cơ sở dữ liệu PostgreSQL (Neon) qua `DATABASE_URL`. Khóa Gemini chỉ đặt trong biến môi trường của dịch vụ, không bao giờ trong repo.

## Cấu trúc
`backend/app/{domain,ai,services,sim,api,db}` — tách lớp `api → services → (ai, sim) → domain`; AI Core không phụ thuộc DB/web. `scripts/` sinh dữ liệu, huấn luyện, dựng E5, đánh giá. `frontend/` React + Vite + TypeScript.

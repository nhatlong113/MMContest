# SmartMarket AI — Kiến trúc mã nguồn & Kế hoạch code

Tài liệu này biến `SYSTEM_DESIGN.md` thành **cách tổ chức code** và **thứ tự làm**. Khi hai tài liệu mâu thuẫn, `SYSTEM_DESIGN.md` thắng; mọi thay đổi thiết kế phải sửa ở đó trước.

## 1. Nguyên tắc chất lượng (bắt buộc cho mọi dòng code)

| Nguyên tắc | Cách bảo đảm |
|---|---|
| Không lỗi logic | Mỗi quy tắc BR-xx và bất biến INV-xx có **test tự động** mang đúng mã đó trong tên test. |
| Không lỗi code | `ruff` (lint + format), `mypy --strict` cho `app/domain` và `app/ai`, `pytest` xanh; frontend `tsc --strict`, `eslint`. Không merge khi một cổng đỏ. |
| Tái lập | Mọi ngẫu nhiên đi qua `app/domain/rng.py` (blake2b theo khóa nghiệp vụ); CP-SAT 1 worker + seed + thời gian tất định. |
| Tách lớp | `api → services → (ai, sim, adapters) → domain`. AI Core và domain **không** import SQLAlchemy/FastAPI. Chỉ `services` ghi DB. |
| Tối ưu | Mô hình nạp một lần lúc khởi động; embedding món tính sẵn; không dùng pandas lúc chạy; truy vấn có chỉ mục; mục tiêu RAM ≤ 512 MB, đo bằng test. |
| An toàn | Không bí mật trong repo; `.env.example`; key chỉ ở biến môi trường server. |

## 2. Cấu trúc thư mục

```
backend/
  pyproject.toml            # phụ thuộc khóa phiên bản (uv.lock)
  app/
    main.py                 # FastAPI factory, phục vụ frontend tĩnh, /health /ready
    config.py               # Settings từ biến môi trường
    domain/                 # thuần Python: enum, tiền/thời gian, rng, quy tắc giá, đồng hồ mô phỏng
    ai/                     # AI Core thuần (mục 7 thiết kế)
      types.py              # dataclass input/output dùng chung
      scenarios.py          # SG
      forecast.py           # D1 (CatBoost), D2, baseline, cold start
      ingredients.py        # T1
      groupbuy.py           # T2a, T2 (CP-SAT)
      cookplan.py           # T3 (CP-SAT, 2 mẻ)
      goldenhour.py         # T4 (duyệt toàn bộ)
      mealplan.py           # T5 (CP-SAT)
      combo.py              # T6
      retrieval.py          # G1 (E5 ONNX + lọc cứng + điểm)
      nlu/                  # H1, H2: gemini.py, rules.py (dự phòng), schemas.py
    db/
      base.py, engine.py    # SQLAlchemy 2, khóa dòng phiên
      models/               # đúng các bảng mục 8 thiết kế
      migrations/           # Alembic
    adapters/               # SalesHistorySource, SupplierSource, PaymentGateway… (mục 4.4)
    sim/                    # Trình mô phỏng: market.py, agents.py, baseline.py, truth.py
    services/               # nghiệp vụ + transaction: session, clock, inventory, groupbuy,
                            # preorder, cookplan, goldenhour, reservation, dayclose, metrics
    api/
      errors.py, idempotency.py, ratelimit.py, deps.py
      v1/                   # routers theo nhóm, schemas Pydantic
    seed/                   # nạp dữ liệu tham chiếu từ data/ vào DB
  tests/
    unit/ (domain, ai)  integration/ (services + DB)  api/ (TestClient)  e2e/ (kịch bản ngày)
data/                       # CSV/JSON giả lập sinh tái lập (có nhãn giả lập)
models/                     # forecast.cbm, e5-small-int8.onnx, tokenizer.json, item_embeddings.npy, manifest.json
scripts/                    # generate_data.py, train_forecast.py, build_e5.py, evaluate.py
frontend/                   # React + Vite + TS + Tailwind + TanStack Query
Dockerfile, .env.example, README.md, THIRD_PARTY_ASSETS.md
```

## 3. Quy tắc phụ thuộc giữa các lớp

```
api ──► services ──► ai, sim, adapters ──► domain
          │                                  ▲
          └──► db (models, engine) ──────────┘
```
- `ai/*` nhận dataclass, trả dataclass + `RunMeta(run_id, module, model_version, status, latency_ms, fallback_used)`.
- `sim/*` là nơi **duy nhất** đọc `sim_truth_demand`; thao tác nghiệp vụ qua `services` như một người dùng.
- `services/*` mở transaction, khóa dòng phiên (`FOR UPDATE` / `BEGIN IMMEDIATE`), kiểm tra BR theo thứ tự mục 9.2, ghi `ai_runs`.

## 4. Thứ tự làm (các lớp và cổng nghiệm thu)

| Lớp | Nội dung | Cổng nghiệm thu (phải xanh mới sang lớp sau) |
|---|---|---|
| **L0** Nền móng | Skeleton, `pyproject`, ruff/mypy/pytest, `config`, `/health` | `pytest` chạy, lint sạch |
| **L1** Domain + Data model | enum, tiền/thời gian, rng, quy tắc giá Λ, đồng hồ (P0–P8, P7a–c); toàn bộ models mục 8 + migration | Test domain; tạo/xóa schema trên SQLite **và** PostgreSQL |
| **L2** Dữ liệu giả lập | `generate_data.py`: cụm, 8 quán, 40 món, BOM, nguyên liệu, nhà cung cấp + bậc giá, 40 người mua, 120 ngày lịch sử 2 mẻ, sự thật ẩn, mưa/dự báo mưa, `gh_demand_params`, `hold_policy`; seed loader | Dữ liệu tái lập (băm file ổn định); kiểm tra ràng buộc dữ liệu (giá bậc không tăng, Σshare = 1…) |
| **L3** AI Core | SG, D1/D2 (+ huấn luyện, baseline), T1, T2a/T2, T3, T4, T5, T6, G1, H1/H2 | Unit test theo đặc tả + ví dụ số vòng 8b; benchmark D1 vs baseline ghi vào `AI_EVALUATION.md` |
| **L4** Services + Simulator + Clock | Toàn bộ UC-S01…S10, UC-M/B nghiệp vụ, sổ suất, FEFO, baseline, chỉ số | Test bất biến INV-01…13; kịch bản cả ngày P0→P8 chạy hết, cân bằng sổ |
| **L5** API | Routers mục 9, lỗi + HTTP, idempotency, giới hạn tần suất, ma trận giai đoạn | Test API cho từng endpoint × giai đoạn × mã lỗi chính |
| **L6** Frontend | Trang chủ, thanh đồng hồ + hộp thoại quyết định, vai Quán (6 màn hình), vai Người mua (4 màn hình) | `tsc` sạch; e2e Playwright trọn ngày demo trên máy local |
| **L7** Đánh giá + hiệu năng | ≥ 30 seed, độ nhạy; RAM ≤ 512 MB; thời gian phản hồi | Báo cáo số liệu thật (không bịa) |
| **L8** Triển khai + hồ sơ | Docker, Render + Neon, ping giữ thức, README, khai báo tài sản/AI, Guide PDF, slide, video, ZIP | URL công khai chạy e2e từ ngoài; 4 thành phần nộp đúng định dạng |

## 5. Làm song song

Sau L1 (hợp đồng dữ liệu cố định), các phần độc lập chạy song song, mỗi phần chỉ sửa thư mục của mình:
- **AI tối ưu** (`app/ai/groupbuy.py, cookplan.py, goldenhour.py, mealplan.py, combo.py`)
- **AI dự báo + kịch bản** (`app/ai/scenarios.py, forecast.py, ingredients.py`, `scripts/train_forecast.py`)
- **AI ngôn ngữ + gợi ý** (`app/ai/nlu/`, `app/ai/retrieval.py`, `scripts/build_e5.py`)
- **Frontend** (`frontend/`) — bắt đầu khi schema API (L5) cố định.
- Lõi `services/`, `sim/`, `api/` do một luồng duy nhất làm để giữ nhất quán transaction và bất biến.

## 6. Ngân sách thời gian (đến hạn nộp 23:59:59 ngày 03/12/2026)

| Mốc | Việc |
|---|---|
| 02/12 22:30 → 03/12 01:30 | L0, L1, L2; khởi động 3 luồng AI song song |
| 01:30 → 06:30 | L3 hợp nhất; L4 services + simulator + clock |
| 06:30 → 09:30 | L5 API; frontend song song |
| 09:30 → 12:00 | Deploy (cần tài khoản Render + Neon, Gemini key), e2e online |
| 12:00 → 16:00 | L7 đánh giá, sửa lỗi, khóa tính năng 16:00 |
| 16:00 → 21:00 | README, Guide PDF, slide, video, ZIP |
| 21:00 → 23:59 | Kiểm tra cuối, nộp (trưởng nhóm), đóng băng bản deploy |

**Mốc cắt giảm** (nếu 12:00 luồng chính chưa chạy online): giữ nguyên AI Core và luồng chính; giản lược giao diện phụ (cài đặt món, xem trước α, chỉ số phụ) — không cắt bất biến hay test.

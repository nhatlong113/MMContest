# Tài sản bên thứ ba & công cụ AI (khai báo theo thể lệ)

## Công cụ AI dùng để làm sản phẩm
| Công cụ | Dùng vào việc |
|---|---|
| Claude Code (Anthropic) | Hỗ trợ thiết kế hệ thống, viết mã nguồn, kiểm thử, tài liệu và sơ đồ. Mọi quyết định thiết kế do nhóm duyệt. |
| Google Gemini (API, khi chạy) | Phân tích câu nói tiếng Việt thành dữ liệu có cấu trúc (H1/H2). Có bộ phân tích theo luật làm dự phòng; Gemini không bao giờ tạo số liệu hiển thị (BR-21). |

## Mô hình và dữ liệu
| Tài sản | Nguồn | Giấy phép | Ghi chú |
|---|---|---|---|
| multilingual-e5-small | Hugging Face `intfloat/multilingual-e5-small` (revision ghi trong `models/e5-manifest.json`) | MIT | Lượng tử int8, cắt từ vựng còn chữ Latin + tiếng Việt (`scripts/build_e5.py`) |
| Mô hình dự báo `models/forecast.cbm` | Tự huấn luyện (`scripts/train_forecast.py`) trên dữ liệu giả lập | — | |
| Toàn bộ dữ liệu trong `data/` | Tự sinh (`scripts/generate_data.py`, seed 20261210) | — | **Dữ liệu giả lập**, không phải dữ liệu thật của quán, người mua hay MoMo |
| Phông Be Vietnam Pro (tài liệu PDF, giao diện) | Google Fonts | SIL OFL 1.1 | |

## Thư viện mã nguồn mở chính
Backend (Python): FastAPI (MIT), SQLAlchemy (MIT), Pydantic (MIT), Uvicorn (BSD-3), OR-Tools CP-SAT (Apache-2.0), CatBoost (Apache-2.0), ONNX Runtime (MIT), Hugging Face Tokenizers (Apache-2.0), NumPy (BSD-3), google-genai (Apache-2.0), psycopg (LGPL-3.0), Alembic (MIT).
Frontend: React, React DOM, React Router, TanStack Query, Vite, Tailwind CSS, lucide-react (đều MIT/ISC); TypeScript (Apache-2.0).
Phiên bản chính xác: `backend/uv.lock`, `frontend/package-lock.json`.

## Tài sản có từ trước cuộc thi
Gói ý tưởng ban đầu (`SmartMarket_AI_Full_Agent_Handoff.zip`) do nhóm chuẩn bị trước; toàn bộ thiết kế, dữ liệu và mã nguồn trong repo này được làm trong thời gian cuộc thi.

Không dùng logo, thương hiệu hay dữ liệu của MoMo; tên quán, người mua đều là giả lập.

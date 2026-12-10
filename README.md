# Database Design (TKCSDL) — Agent Skill

Agent Skill theo kiến trúc **AI suy luận kết hợp Python kiểm chứng tất định**, giúp **Developer và Solution Architect (Dev/SA)** thiết kế cơ sở dữ liệu quan hệ từ **Input CSDL** (file Excel hoặc link Google Sheets) của BA và tự động tạo mới (**Create Mode**) hoặc cập nhật (**Update Mode**) tài liệu **Thiết kế Cơ sở Dữ liệu (`TKCSDL.docx`)** kèm **1 file ERD riêng (`.drawio`)** để chỉnh sửa độc lập trên biểu mẫu Word nội bộ chuẩn.

> **Bản thử nghiệm nội bộ (Internal Pilot):** Dev/SA vẫn là người rà soát và ký duyệt thiết kế cuối cùng. Tài liệu quy ước gốc nằm tại [references/output-contract.md](references/output-contract.md) và điểm vào của Agent là [SKILL.md](SKILL.md).

---

## Tài liệu hướng dẫn chi tiết

| Tài liệu | Nội dung chính |
| :--- | :--- |
| **[Hướng dẫn sử dụng (USER_GUIDE.md)](docs/USER_GUIDE.md)** | Cài đặt chi tiết, chuẩn bị file Excel/Word, câu lệnh mẫu cho Create & Update Mode, cách tương tác khi AI hỏi xác nhận và xử lý sự cố (FAQ). |
| **[Nguyên lý hoạt động (ARCHITECTURE.md)](docs/ARCHITECTURE.md)** | Kiến trúc AI + Python, hợp đồng Design IR v1.1.0, vai trò 6 script, cơ chế bảo vệ dữ liệu BA, Update Mode an toàn, ERD Fingerprint và 7 cổng kiểm định `ready_for_review`. |
| **[Hợp đồng đầu ra (output-contract.md)](references/output-contract.md)** | Bộ quy ước chuẩn về phạm vi Phần 2, trình bày bảng, PK/FK/Nullable/Unique, lịch sử thay đổi và điều kiện bàn giao. |

---

## Tổng quan nguyên lý hoạt động

Skill **không code cứng tên sheet Excel hay vị trí đoạn văn Word**. Thay vào đó, mọi công việc được tách thành 2 lớp phối hợp qua chuẩn trung gian **Design IR (`1.1.0`)**:

- **AI Agent (Lớp suy luận nghiệp vụ):** Hiểu ngữ nghĩa bảng/cột, chuẩn hóa 1NF–3NF, xác định PK/FK/Unique và Index/Partition có lý do (giữ nguyên 100% kiểu dữ liệu/độ dài từ Sheet, không suy luận Trigger), tích hợp skill `diagram-design` vẽ 1 sơ đồ ERD tổng thể theo màu template Word, lập bản đồ ánh xạ động vào template và kiểm tra trực quan từng trang DOCX.
- **8 Python Scripts (Lớp xử lý & kiểm chứng tất định):** Tự chuẩn bị môi trường Python, tải/đối chiếu lịch sử thay đổi từ link Google Sheets (quyền Viewer), trích xuất nguyên vẹn Excel (không chạy macro, không tự tính công thức), kiểm tra cấu trúc IR & chặn tự bịa độ dài trường dữ liệu, so sánh diff an toàn khi cập nhật, xuất file `.drawio` chỉnh sửa độc lập, điền vào **bản sao** của template Word và đối chiếu ngược độc lập giữa IR và file `.docx` đầu ra.

![Kiến trúc 2 lớp của Skill Database Design](docs/images/architecture-overview.png)

### Quy trình 6 bước thống nhất (Create & Update Mode)

Mọi file trung gian (JSON, diff, mapping, HTML/PNG của ERD, báo cáo QA) đều do Agent tự quản lý trong một thư mục làm việc riêng ngoài Git (`--workspace-root`). Người dùng đưa file Excel hoặc link Google Sheets và nhận lại **1 file `.docx`** kèm **1 file ERD `.drawio` riêng** để chỉnh sửa độc lập cùng tóm tắt ngắn gọn trong chat.

![Quy trình 6 bước Create Mode và Update Mode](docs/images/workflow-6-steps.png)

### Minh họa sơ đồ ERD cấp cột do Skill sinh ra

Skill luôn sinh **duy nhất 1 sơ đồ ERD tổng thể** (`level: 1`, `db-schema`) chứa đầy đủ mọi bảng, cột, kiểu dữ liệu + độ dài cuối cùng, nhãn `PK`/`FK`/`UQ`/`NN`, danh sách index và đường nối khóa ngoại đến đúng từng cột kèm lực lượng quan hệ (`0..1`, `0..N`) và hành vi tham chiếu (`ON DELETE` / `ON UPDATE`), sử dụng **bảng màu lấy trực tiếp từ template Word** trên khổ giấy Word không thay đổi:

![Minh họa sơ đồ ERD cấp cột](docs/images/erd-example.png)

---

## Cài đặt (chỉ 1 lệnh duy nhất)

Chỉ cần máy có **Node.js (`npx`)** và **Python 3.10+**. **Không cần tự chạy `pip install` hay tạo `.venv`** — trong lần chạy đầu tiên, Agent tự gọi `scripts/ensure_runtime.py` để chuẩn bị môi trường Python cách ly ngoài Git.

### Cài nhanh theo từng loại Agent

| Agent | Lệnh cài 1 dòng (cấp dự án) | Cách gọi trong phiên chat mới |
| :--- | :--- | :--- |
| **Tất cả Agent (tự cài hết)** | `npx skills add MinhElly/database-design --all -g` | Dùng cú pháp tương ứng bên dưới |
| **Codex** | `npx skills add MinhElly/database-design -a codex -y` | `$database-design` |
| **Claude Code** | `npx skills add MinhElly/database-design -a claude-code -y` | `/database-design` |
| **Antigravity (IDE)** | `npx skills add MinhElly/database-design -a antigravity -y` | Yêu cầu dùng `database-design` |
| **Antigravity CLI** | `npx skills add MinhElly/database-design -a antigravity-cli -y` | Yêu cầu dùng `database-design` |
| **Gemini CLI** | `npx skills add MinhElly/database-design -a gemini-cli -y` | `/skills reload` → gọi `database-design` |
| **Cursor** | `npx skills add MinhElly/database-design -a cursor -y` | Gọi `database-design` trong Agent |
| **GitHub Copilot** | `npx skills add MinhElly/database-design -a github-copilot -y` | Gọi `database-design` trong Chat |
| **Windsurf / Cline / OpenCode / Agent bất kỳ** | `npx skills add MinhElly/database-design -a <ten-agent> -y` | Gọi `database-design` *(vd. `windsurf`, `cline`, `opencode`, `universal` hoặc `'*'`)* |

> **Mẹo nhanh:**
> - Thêm **`-g`** vào cuối lệnh để cài **toàn máy** (dùng chung cho mọi dự án); bỏ `-g` để chỉ cài trong thư mục dự án hiện tại.
> - Thêm **`--copy`** nếu máy Windows bị khóa quyền tạo symlink.
> - Cập nhật / gỡ chỉ 1 lệnh: `npx skills update database-design` · `npx skills remove database-design`.
> - **Bắt buộc cho ảnh ERD & tùy chọn để đạt `ready_for_review`:** cài sẵn skill `diagram-design` (+ Playwright/Chromium) để vẽ ảnh ERD nhúng Word (không dùng renderer tự chế) và Microsoft Word / LibreOffice để soi trực quan từng trang.

<details>
<summary>Cài thủ công / máy nội bộ không có Node.js (dùng <code>install_skill.py</code>)</summary>

```sh
git clone https://github.com/MinhElly/database-design.git
python database-design/install_skill.py --project-root <duong-dan-du-an>
# Hoặc cài toàn máy: python database-design/install_skill.py --scope user
# Quản lý: --check | --refresh | --uninstall | --copy-claude
```

Nếu máy hoàn toàn offline (không truy cập được PyPI khi auto-bootstrap lần đầu), cài thủ công 4 thư viện từ mirror nội bộ:

```sh
pip install -r .agents/skills/database-design/requirements.txt
```

</details>

---

## Ví dụ câu lệnh sử dụng ngay

Mở **phiên Agent mới** sau khi cài, rồi yêu cầu trực tiếp bằng tiếng Việt/tiếng Anh:

### Ví dụ 1 — Tạo mới tài liệu TKCSDL (Create Mode)

> *"Dùng skill `database-design` để thiết kế CSDL từ file `local/Input_CSDL.xlsx` và xuất tài liệu `out/TKCSDL_PhanHeA.docx` theo template `local/Template_TKCSDL.docx`. DBMS mục tiêu là PostgreSQL 16."*

### Ví dụ 2 — Cập nhật tài liệu TKCSDL đã có (Update Mode)

> *"Dùng skill `database-design` để cập nhật file `local/TKCSDL_v1.docx` theo bổ sung mới tại `local/Input_CSDL_v2.xlsx` (cập nhật một phần — `partial` cho phân hệ đơn hàng), giữ mẫu chuẩn `local/Template_TKCSDL.docx` và lưu bản mới ra `out/TKCSDL_v2.docx`."*

*(Xem thêm hướng dẫn chuẩn bị file, cách trả lời khi AI hỏi xác nhận và xử lý lỗi tại [docs/USER_GUIDE.md](docs/USER_GUIDE.md).)*

---

## Các quy ước cốt lõi của tài liệu đầu ra

- **Đầu vào bắt buộc tại runtime:** Input CSDL (file Excel `.xlsx`/`.xlsm` hoặc **link Google Sheets**) và template Word nội bộ chuẩn (`.docx`). Với link Google Sheets quyền **Viewer**, skill tải bản sao `.xlsx`, đọc tab lịch sử trong Sheet (nếu có) và đối chiếu 3 chiều với Bảng Ghi Nhận Thay Đổi của DOCX cũ + `diff_ir` (báo rõ giới hạn không đọc được Google Drive Version History API ở quyền Viewer). Không phân phối file nội bộ thật trong repo.
- **Tuân thủ tuyệt đối độ dài trường dữ liệu từ Sheet:** Giữ nguyên 100% kiểu dữ liệu/độ dài, `nullable` và cờ `filter` từ Sheet. **Không tự suy luận hay đoán mò độ dài** cho các kiểu chưa ghi độ dài (vd. `VARCHAR` giữ nguyên là `VARCHAR`, không điền `VARCHAR(255)` hay `VARCHAR(chưa cấp)`). Tự thêm hoặc sửa kiểu/bound không có `input_adjustment_approval` sẽ bị chặn lỗi QA (`QA-INPUT-BOUND-FABRICATED` / `QA-INPUT-ADJUSTMENT`).
- **Trigger:** Không suy luận hay đề xuất trigger; luôn ghi cố định `N/A`.
- **ERD & File `.drawio` riêng:** Chỉ tích hợp sử dụng skill `diagram-design` có sẵn để vẽ ảnh ERD nhúng DOCX; đồng thời xuất kèm 1 file `.drawio` (`scripts/export_drawio.py`) để chỉnh sửa độc lập sau này. Ô `Link ERD` điền URL chia sẻ thực nếu upload được, không thì để `N/A`.
- **Không tự chọn DBMS mặc định:** Nếu chưa cung cấp DBMS, giữ `null`/`unknown` và đánh trạng thái `draft` cho đến khi được xác nhận.
- **Phạm vi tài liệu:** Chỉ phát triển **Phần 2**; các **Phần 3–7** giữ tiêu đề và chuyển thân về `N/A` (đồng bộ dòng Phần 5 ở Phần 1 thành `N/A`). Không đóng dấu `DRAFT` lên trang bìa; chỉ dùng `chưa cấp` cho metadata tổ chức chưa có.
- **An toàn khi Update:** Luôn hiển thị bảng thay đổi cụ thể và xin xác nhận (gắn SHA-256) trước khi áp dụng; đầu vào `partial`/`unknown` tuyệt đối không tự ý xóa bảng/cột vắng mặt; bảo toàn nội dung viết tay và lịch sử phiên bản cũ.
- **Phân biệt trạng thái:** `draft` và `ready_for_review` chỉ báo trong QA/chat. `ready_for_review` yêu cầu vượt qua đủ 7 cổng kiểm định (bao gồm soi trực quan từng trang) và **không thay thế phê duyệt cuối cùng của Dev/SA**.

---

## Kiểm thử & Giới hạn kỹ thuật

Dành cho người đóng góp mã nguồn (cài thêm `requirements-dev.txt`):

```sh
python -m pip install -r requirements-dev.txt
python -m ruff check .
python -m pytest -q
```

- **Bộ test tự động:** 137 test bao phủ Create/Update Mode, cấu trúc OOXML, bảo toàn dữ liệu BA, độ tươi/an toàn đường dẫn/giới hạn 64MP của ERD, và cơ chế bảo vệ của installer. Workflow CI ([.github/workflows/tests.yml](.github/workflows/tests.yml)) cấu hình chạy trên Windows, Ubuntu, macOS (Python 3.10–3.13).
- **Giới hạn & khuyết điểm hiện tại cần lưu ý (Internal Pilot):**
  - **ERD chưa tự chủ 100%:** Skill ưu tiên `diagram-design` (+ Playwright) và chưa đóng gói sẵn script dựng ERD tất định; máy không có vẫn chạy fallback local hoặc xuất bản `draft` (chờ ERD), nhưng tốc độ và độ ổn định hình ảnh phụ thuộc công cụ sẵn có trên máy.
  - **Soi trang & Mục lục Word:** `python-docx` không tự tính lại số trang/Mục lục (đã bật cờ tự cập nhật khi mở bằng Word), và chưa có script gọn tích hợp để tự render `.docx` → ảnh (cần Word/LibreOffice để đạt `ready_for_review`).
  - **Update Mode trên tài liệu nhiều bảng:** Hỗ trợ tốt nhất khi sửa cột/mô tả trong các bảng đã có; `build_docx.py` chưa có thao tác thêm khối bảng mới hoặc xóa hẳn cả bảng (`remove_table`/`remove_block`) trên file `.docx` v1 đã bung nhiều bảng, và chưa hỗ trợ vừa Update vừa đổi sang template khác hoàn toàn.
  - **Cấu trúc Word chưa hỗ trợ tự động:** Gộp ô dọc (`vMerge`) trong dòng dữ liệu lặp, bảng lồng bảng (nested table), SmartArt, Textbox/Shape, Tracked Changes, Word Comments hoặc đối tượng OLE (các tài liệu cũ có tính năng không hỗ trợ sẽ bị giữ ở trạng thái `draft`).
  - **Đầu vào Excel & QA tự động:** `parse_input.py` không chạy công thức/macro (dữ liệu quan trọng dùng công thức cần Save bằng Excel trước; công thức trả chuỗi rỗng `""` có thể gây cảnh báo cache nhiễu; Chartsheet bị bỏ qua kèm cảnh báo). `qa_check.py` chỉ kiểm tra cấu trúc, **không thay thế** đánh giá 3NF, hiệu năng hay phê duyệt cuối cùng của Dev/SA.
  - **Môi trường & backlog kỹ thuật:** Auto-bootstrap lần đầu cần truy cập PyPI (máy offline/sandbox chặn mạng cần cài từ mirror nội bộ). Xem chi tiết đầy đủ các điểm hạn chế và hướng khắc phục tại [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#5-giới-hạn--khuyết-điểm-hiện-tại-internal-pilot) và [docs/USER_GUIDE.md](docs/USER_GUIDE.md#6-hạn-chế--điểm-cần-lưu-ý-khi-sử-dụng).
  - Manifest `SKILL.md` tuân theo [Agent Skills Specification](https://agentskills.io/specification) (bao gồm trường `compatibility`), được kiểm định bởi [tests/test_skill_manifest.py](tests/test_skill_manifest.py).

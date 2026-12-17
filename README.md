# Database Design (TKCSDL) — Agent Skill

Skill hỗ trợ **Developer và Solution Architect (Dev/SA)** thiết kế cơ sở dữ liệu quan hệ từ **Input CSDL của BA** (file Excel `.xlsx`/`.xlsm` hoặc **link Google Sheets**) và tự động tạo mới (**Create Mode**) hoặc cập nhật (**Update Mode**) tài liệu **Thiết kế Cơ sở Dữ liệu (`TKCSDL.docx`)** kèm **1 file ERD riêng (`.drawio`)** trên biểu mẫu Word nội bộ chuẩn.

> **Dành cho người mới:** Bạn **không cần** viết JSON, không cần tự chạy script Python hay `pip install`. Chỉ cần cài skill trong 1 lệnh, mở phiên chat Agent mới và gửi đường dẫn file Excel (hoặc link Google Sheets) + template Word nội bộ.

---

## 1. Bắt đầu nhanh cho người mới (3 bước)

### Bước 1 — Cài đặt trong 1 lệnh duy nhất

Yêu cầu tối thiểu trên máy: **Node.js (`npx`)** và **Python 3.10+**. Lần chạy đầu tiên, Agent tự gọi `scripts/ensure_runtime.py` để tạo môi trường Python cách ly ngoài Git.

| Agent bạn đang dùng | Lệnh cài 1 dòng (cấp dự án) | Cách gọi trong phiên chat mới |
| :--- | :--- | :--- |
| **Tất cả Agent (cài toàn máy)** | `npx skills add MinhElly/database-design --all -g` | Dùng cú pháp tương ứng bên dưới |
| **Codex** | `npx skills add MinhElly/database-design -a codex -y` | `$database-design` |
| **Claude Code** | `npx skills add MinhElly/database-design -a claude-code -y` | `/database-design` |
| **Antigravity (IDE / CLI)** | `npx skills add MinhElly/database-design -a antigravity -y` | Nhắc dùng skill `database-design` |
| **Gemini CLI** | `npx skills add MinhElly/database-design -a gemini-cli -y` | `/skills reload` → gọi `database-design` |
| **Cursor / Copilot / Agent khác** | `npx skills add MinhElly/database-design -a <ten-agent> -y` | Gọi `database-design` trong chat |

> **Mẹo nhanh:**
> - Thêm **`-g`** vào cuối lệnh nếu muốn cài dùng chung cho mọi dự án; thêm **`--copy`** nếu Windows chặn quyền symlink.
> - Cập nhật / gỡ: `npx skills update database-design` · `npx skills remove database-design`.
> - **Để nhúng ảnh ERD vào Word & soi trang tự động:** nên cài sẵn skill `diagram-design` (+ Playwright/Chromium) và có Microsoft Word hoặc LibreOffice trên máy.

<details>
<summary>Cài thủ công khi máy không có Node.js / chạy offline</summary>

```sh
git clone https://github.com/MinhElly/database-design.git
python database-design/install_skill.py --project-root <duong-dan-du-an>
# Cài toàn máy: python database-design/install_skill.py --scope user
# Nếu máy hoàn toàn offline (không vào được PyPI):
pip install -r .agents/skills/database-design/requirements.txt
```

</details>

### Bước 2 — Chuẩn bị đầu vào

| Đầu vào | Bắt buộc? | Lưu ý |
| :--- | :---: | :--- |
| **Input CSDL của BA** (`.xlsx`, `.xlsm` hoặc **link Google Sheets**) | Bắt buộc | Nếu là Excel có công thức, nên mở bằng Excel và bấm **Save** trước để lưu giá trị cache. Với Google Sheets, quyền **Viewer** là đủ (skill tuyệt đối không sửa file Sheet gốc). |
| **Template Word nội bộ chuẩn** (`.docx`) | Bắt buộc | Skill chỉ điền vào **bản sao**, không làm hỏng file mẫu gốc. |
| **File `TKCSDL.docx` phiên bản cũ** | Chỉ khi **Update Mode** | Kèm phạm vi cập nhật: `full` (toàn bộ) hay `partial` (chỉ một phần/một vài bảng). |
| **Mockup giao diện / Tên DBMS** (vd: PostgreSQL 16, MySQL 8) | Tùy chọn | Giúp kiểm tra độ khớp trường dữ liệu và chốt các quyết định vật lý phụ thuộc DBMS. |

### Bước 3 — Gửi câu lệnh mẫu trong phiên chat Agent mới

- **Tạo mới từ file Excel (Create Mode):**
  > *"Dùng skill `database-design` thiết kế CSDL từ `local/Input_CSDL.xlsx` theo chuẩn checklist, xuất tài liệu `out/TKCSDL_PhanHeA.docx` theo template `local/Template_TKCSDL.docx`. DBMS mục tiêu là PostgreSQL 16."*
- **Tạo mới từ link Google Sheets (Create Mode):**
  > *"Dùng skill `database-design` thiết kế CSDL từ link Google Sheets `https://docs.google.com/spreadsheets/d/...`, xuất `out/TKCSDL_PhanHeA.docx` theo template `local/Template_TKCSDL.docx`."*
- **Cập nhật từ bản cũ (Update Mode):**
  > *"Dùng skill `database-design` cập nhật file `local/TKCSDL_v1.docx` theo thay đổi mới tại `local/Input_CSDL_v2.xlsx` (phạm vi `partial` — chỉ cập nhật phân hệ đơn hàng), giữ template `local/Template_TKCSDL.docx` và lưu ra `out/TKCSDL_v2.docx`."*

**Đầu ra bạn nhận được:**
1. **1 file tài liệu `TKCSDL.docx`** hoàn chỉnh (phát triển Phần 2, giữ nguyên cấu trúc Phần 1, đặt `N/A` cho Phần 3–7, nhúng 1 sơ đồ ERD cấp cột).
2. **1 file ERD riêng `.drawio`** (`<ten_tai_lieu>_erd.drawio`) để Dev/SA tự mở và chỉnh sửa độc lập trên draw.io về sau.
3. **Bản tóm tắt ngắn trong chat:** liệt kê các điểm đã chuẩn hóa theo Checklist, đối chiếu lịch sử thay đổi với Sheet, các giả định/giới hạn (nếu có) và trạng thái (`draft` hoặc `ready_for_review`).

---

## 2. Những chỗ nào AI tự suy luận & áp dụng — Những chỗ nào cần User duyệt?

Đây là ranh giới trách nhiệm quan trọng nhất để người mới biết lúc nào AI tự làm luôn và lúc nào AI sẽ dừng lại chờ bạn xác nhận:

### A. Những chỗ AI tự suy luận & tự áp dụng (không cần hỏi lại)

| Hạng mục | AI tự động làm gì? |
| :--- | :--- |
| **Đối chiếu & chuẩn hóa theo Checklist nội bộ (`RCHK-*`)** | **Tự động áp dụng thẳng, không dừng lại hỏi từng cột**: chuẩn hóa tên bảng/cột sang `snake_case` (≤ 30 ký tự, số ít, không từ khóa SQL, loại từ chung chung `data`/`info`/`temp`, bỏ tiền tố `is_`/`can_`/`has_` cho boolean, quy ước `*_date`/`*_at`). |
| **Khóa chính, xóa mềm & cột Audit bắt buộc** | Tự chuẩn hóa PK là `id UUID` (`pk_<table>_<col>`), bắt buộc có cột `status` (xóa mềm `'ACTIVE'`/`'DELETED'`) và đủ 4 cột audit (`created_date DATETIME`, `last_modified_date DATETIME`, `created_by VARCHAR(50)`, `last_modified_by VARCHAR(50)`). |
| **Kiểu dữ liệu & độ dài theo bảng chuẩn Checklist (#28–38)** | Tự căn chỉnh về chuẩn (vd: cột năm → `SMALLINT`, cột tiền/lương → `DECIMAL(19,4)`, gán độ dài hợp lý cho `CHAR`/`VARCHAR` khi Sheet BA chưa ghi) mà **không hỏi lại**. Giá trị gốc từ Sheet BA vẫn được lưu vết trong IR và báo tóm tắt cho bạn ở cuối phiên. |
| **Chuẩn hóa 1NF–3NF & Quan hệ giữa bảng** | Tự phân tích phụ thuộc nghiệp vụ, tách bảng trung gian `N-N` theo thứ tự bảng chữ cái (`[bảng_1]_[bảng_2]`), xác định lực lượng quan hệ (`1-1`, `1-n`, `n-n`). |
| **FK logic, Index, Partition, Bảo mật & Trigger** | Thiết kế **FK logic (`logical_fk_only: true`, không tạo FK constraint vật lý)** kèm index đơn `idx_<col>` cho mọi cột FK và cột filter hợp lý (không tạo composite index, không đánh index lên `BOOLEAN`/`ENUM`/`TINYINT`/`status`); tự đánh partition theo năm/tháng cho bảng log/history (`*_history`, `*_log`); đánh dấu mã hóa (`encrypted: true`) cho trường nhạy cảm (mật khẩu, token, CCCD…); cố định Trigger = `N/A`. |
| **Vẽ ERD, xuất `.drawio` & điền Word** | Tự lấy bảng màu từ template Word, gọi skill `diagram-design` vẽ 1 sơ đồ ERD tổng thể cấp cột, xuất file `.drawio` đi kèm, ánh xạ động vào bản sao template Word và đối chiếu lịch sử theo tab `Tổng quan` / `Revision Log` của Sheet (chỉ đọc). |

> **Lưu ý:** Nếu bạn **không** dùng chế độ Checklist chuẩn (chạy chế độ giữ nguyên gốc BA), AI sẽ giữ nguyên kiểu không có độ dài từ Sheet (vd: `VARCHAR`) và sẽ hỏi xác nhận trước mọi thay đổi kiểu/độ dài/nullable.

### B. Những chỗ BẮT BUỘC cần User duyệt / xác nhận

| Tình huống | Vì sao cần bạn duyệt? |
| :--- | :--- |
| **1. Trước mọi lần Cập nhật (Update Mode)** | AI luôn hiển thị bảng diff chi tiết (thêm/sửa/xóa bảng, cột, kiểu dữ liệu) và chờ bạn xác nhận trước khi ghi ra DOCX mới (kể cả thay đổi không phá hủy). |
| **2. Phạm vi cập nhật không rõ (`full` / `partial` / `unknown`)** | Khi file input mới thiếu một bảng/cột từng có ở bản cũ, AI **không bao giờ tự ý xóa** mà sẽ hỏi bạn xác nhận đó là cập nhật một phần hay chủ đích xóa. |
| **3. Thay đổi cấu trúc hoặc khổ giấy Template Word** | AI không tự ý thêm mục/cột mới vào biểu mẫu chuẩn hay đổi khổ giấy ngang/dọc cho trang ERD nếu chưa được bạn đồng ý. |
| **4. Quyết định vật lý phụ thuộc DBMS chưa xác định** | Skill không tự chọn DBMS mặc định. Nếu bạn chưa nêu DBMS (PostgreSQL / MySQL / SQL Server / Oracle…) và có lựa chọn vật lý phụ thuộc DBMS, AI sẽ hỏi và tạm giữ trạng thái `draft`. |
| **5. Mâu thuẫn nghiệp vụ hoặc sai lệch lịch sử trên Google Sheet** | Nếu `diff_ir` phát hiện bảng/cột thay đổi nhưng tab `Tổng quan` trên Google Sheet chưa ghi log (hoặc tài liệu BA mâu thuẫn), AI chỉ báo cáo lại để bạn quyết định/cập nhật Sheet — **tuyệt đối không tự sửa Google Sheet**. |
| **6. Phê duyệt kỹ thuật cuối cùng (Dev/SA Sign-off)** | Trạng thái `ready_for_review` chỉ xác nhận đã qua kiểm tra tự động + soi hiển thị trang; **Dev/SA vẫn là người rà soát nghiệp vụ, hiệu năng và ký duyệt cuối cùng**. |

---

## 3. Các điểm đang có hạn chế (Internal Pilot Limitations)

Người mới cần nắm rõ các giới hạn kỹ thuật hiện tại để tránh bất ngờ khi sử dụng:

1. **Google Sheets ở quyền Viewer & quy tắc chỉ đọc:**
   - Khi chỉ có quyền **Viewer**, Google Drive khóa API lịch sử phiên bản (`revisions.list`). Skill khắc phục bằng cách đọc tab `Tổng quan` / `Revision Log` trong Sheet và đối chiếu 3 chiều với hash snapshot cục bộ + lịch sử DOCX cũ + `diff_ir`, đồng thời thông báo rõ giới hạn này.
   - Ngay cả khi có quyền Editor, skill **không bao giờ sửa hay ghi ngược lên Google Sheet gốc**; nếu thiếu log thay đổi trên Sheet, bạn cần tự cập nhật.
2. **Ảnh ERD phụ thuộc skill `diagram-design` (+ Playwright):**
   - Skill không dùng bộ vẽ ERD tự chế để đảm bảo chất lượng hình ảnh. Nếu máy chưa cài `diagram-design` (và Playwright/Chromium), bước nhúng ảnh ERD PNG sẽ bị hạn chế (tài liệu ở trạng thái `draft`), tuy nhiên file **`.drawio` vẫn xuất bình thường** để bạn mở và chỉnh sửa bằng draw.io.
3. **Mục lục Word (TOC) & soi trang in trực quan:**
   - Thư viện `python-docx` không tự tính lại số trang/Mục lục (skill đã bật cờ tự cập nhật khi mở bằng Word — bạn chỉ cần bấm *Update Field* khi mở file).
   - Để kiểm tra trực quan từng trang đạt mức `ready_for_review`, máy cần có **Microsoft Word** hoặc **LibreOffice**; nếu không có, skill vẫn bàn giao bản `draft` và báo rõ chưa soi được layout trang in.
4. **Hạn chế của Update Mode trên file DOCX phức tạp:**
   - Hoạt động ổn định nhất khi thêm/sửa cột, kiểu dữ liệu, mô tả trong các bảng đã có.
   - Chưa hỗ trợ thao tác tự xóa hẳn nguyên một khối bảng (`remove_table`) trên file `.docx` v1 đã bung nhiều bảng, và chưa hỗ trợ vừa Update vừa chuyển sang một template khác hoàn toàn.
   - Chưa hỗ trợ xử lý tự động các cấu trúc Word đặc biệt như: gộp ô dọc (`vMerge`) trong dòng lặp dữ liệu, bảng lồng bảng (nested table), SmartArt, Textbox/Shape, Tracked Changes, Word Comments hoặc đối tượng OLE (gặp các phần tử này tài liệu sẽ giữ ở trạng thái `draft`).
5. **Đầu vào Excel có công thức/macro & dữ liệu mẫu nội bộ:**
   - `parse_input.py` không chạy macro và không tự tính lại công thức Excel (để an toàn). Nếu file Excel dùng công thức sinh tên bảng/cột/kiểu dữ liệu, hãy mở bằng Excel và bấm **Save** trước để Excel ghi sẵn giá trị cache.
   - Repo không phân phối file Excel/Template Word nội bộ thật của công ty; bạn phải cung cấp file thật khi chạy.
6. **QA tự động (`qa_check.py`) không thay thế đánh giá của Dev/SA:**
   - Công cụ QA tự động kiểm tra schema JSON, tính nhất quán cấu trúc và các quy tắc tất định `RCHK-*`, nhưng **không thể thay thế** tư duy đánh giá 3NF chuyên sâu, tối ưu truy vấn thực tế trên production hay chữ ký duyệt của Dev/SA.
7. **Môi trường mạng lần chạy đầu:**
   - Bước tự động bootstrap Python lần đầu cần truy cập PyPI. Nếu máy chạy trong mạng nội bộ bị chặn internet, cần cài thủ công từ mirror nội bộ bằng `pip install -r requirements.txt`.

---

## 4. Kiến trúc tổng quan (2 lớp: AI + 8 Python Script)

Skill **không code cứng tên sheet Excel hay vị trí đoạn văn Word**. Mọi bước phối hợp qua chuẩn trung gian **Design IR (`v1.1.0`)**:

- **AI Agent (Lớp suy luận):** Đọc hiểu ngữ nghĩa nghiệp vụ, chuẩn hóa 3NF, áp dụng Checklist `RCHK-*`, gọi `diagram-design` vẽ 1 sơ đồ ERD cấp cột, lập bản đồ ánh xạ động vào template Word và rà soát trực quan từng trang.
- **8 Python Scripts (Lớp xử lý & kiểm chứng tất định):**
  - `ensure_runtime.py`: tự chuẩn bị môi trường Python cách ly.
  - `fetch_sheet.py`: tải/ingest snapshot Google Sheets (chỉ đọc) & đối chiếu lịch sử 3 chiều với tab `Tổng quan`.
  - `parse_input.py`: trích xuất nguyên vẹn Excel kèm tọa độ ô gốc.
  - `qa_check.py`: kiểm định cấu trúc IR và 38 tiêu chí Checklist `RCHK-*`.
  - `diff_ir.py`: so sánh diff an toàn khi Update Mode.
  - `export_drawio.py`: xuất file `.drawio` chỉnh sửa độc lập.
  - `ir_utils.py`: tính fingerprint ERD & quản lý lịch sử thay đổi.
  - `build_docx.py`: `inspect` template, `build` trên bản sao DOCX và `verify` đối chiếu ngược IR ↔ DOCX.

![Kiến trúc 2 lớp của Skill Database Design](docs/images/architecture-overview.png)

### Quy trình 6 bước thống nhất (Create & Update Mode)

Mọi file trung gian (JSON, diff, mapping, HTML/PNG của ERD, báo cáo QA) được Agent tự quản lý trong thư mục làm việc riêng ngoài Git (`--workspace-root`).

![Quy trình 6 bước Create Mode và Update Mode](docs/images/workflow-6-steps.png)

### Minh họa sơ đồ ERD cấp cột

![Minh họa sơ đồ ERD cấp cột](docs/images/erd-example.png)

---

## 5. Tài liệu tham khảo chi tiết

| Tài liệu | Nội dung chính |
| :--- | :--- |
| **[SKILL.md](SKILL.md)** | Điểm vào và quy trình vận hành chuẩn của AI Agent. |
| **[Checklist Thiết Kế CSDL (`RCHK-*`)](references/checklist-standards.md)** | 38 tiêu chí thiết kế CSDL nội bộ + bảng chọn 23 kiểu dữ liệu chuẩn. |
| **[Hợp đồng đầu ra (output-contract.md)](references/output-contract.md)** | Quy ước gốc về phạm vi Phần 2, trình bày bảng, PK/FK/Nullable/Unique, lịch sử thay đổi và điều kiện bàn giao. |
| **[Hướng dẫn sử dụng (USER_GUIDE.md)](docs/USER_GUIDE.md)** | Hướng dẫn chi tiết chuẩn bị file, câu lệnh mẫu và FAQ xử lý sự cố. |
| **[Kiến trúc chi tiết (ARCHITECTURE.md)](docs/ARCHITECTURE.md)** | Thiết kế Design IR v1.1.0, cơ chế Update Mode an toàn, ERD Fingerprint và 7 cổng kiểm định `ready_for_review`. |

---

## 6. Dành cho người đóng góp mã nguồn (Dev / Contributor)

Cài công cụ kiểm thử và chạy lint + unit test:

```sh
python -m pip install -r requirements-dev.txt
python -m ruff check .
python -m pytest -q
```

- Workflow CI ([.github/workflows/tests.yml](.github/workflows/tests.yml)) chạy tự động trên Windows, Ubuntu, macOS (Python 3.10–3.13).
- Manifest `SKILL.md` tuân theo [Agent Skills Specification](https://agentskills.io/specification) và được kiểm định bởi [tests/test_skill_manifest.py](tests/test_skill_manifest.py).

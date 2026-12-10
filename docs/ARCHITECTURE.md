# Nguyên lý hoạt động & Kiến trúc Skill Database Design (TKCSDL)

Tài liệu này giải thích chi tiết cách Skill `database-design` vận hành bên trong, dành cho **Developer, Solution Architect và người bảo trì/mở rộng Skill**.

---

## 1. Triết lý thiết kế: AI làm ngữ nghĩa, Python làm tất định

Một trong những rủi ro lớn nhất khi dùng AI tạo tài liệu kỹ thuật là AI dễ "bịa" số liệu, vô tình làm hỏng định dạng Word, xóa nhầm bảng cũ khi cập nhật, hoặc khai báo đã kiểm tra nhưng thực tế chưa kiểm tra.

Skill này giải quyết bài toán đó bằng kiến trúc **2 lớp tách bạch** giao tiếp qua hợp đồng dữ liệu JSON chuẩn hóa (**Design IR `1.1.0`** tại [assets/ir.schema.json](../assets/ir.schema.json)):

![Kiến trúc 2 lớp của Skill Database Design](images/architecture-overview.png)

- **Lớp Suy luận (AI Agent):** Đọc [SKILL.md](../SKILL.md) và chỉ nạp dần từng file trong `references/` khi bước đó áp dụng (progressive disclosure, tiết kiệm context):
  - [references/output-contract.md](../references/output-contract.md) — Hợp đồng đầu ra duy nhất.
  - [references/input-schema.md](../references/input-schema.md) — Cách phân loại sheet, gộp header nhiều tầng, phân biệt `status` và nguồn `sources`.
  - [references/rules-3nf.md](../references/rules-3nf.md) — Quy tắc phân tích 1NF–3NF (`R3NF-01..06`), candidate key, phụ thuộc hàm (FD) và ngoại lệ phi chuẩn hóa có phê duyệt.
  - [references/rules-performance.md](../references/rules-performance.md) — Quy tắc thiết kế kiểu dữ liệu, Index theo truy vấn thực tế (`RPERF-01..07`), đánh giá Partition (`RPERF-08`) và quy ước đặt tên (`RNAME-01..03`).
  - [references/rules-erd-partition.md](../references/rules-erd-partition.md) — Quy tắc vẽ 1 ERD tổng thể, màu template, fallback renderer và giới hạn pixel.
  - [references/doc-structure.md](../references/doc-structure.md) — Hợp đồng ánh xạ động vào template Word, `build` và `verify`.
  - [references/update-mode.md](../references/update-mode.md) — Tái dựng baseline, bảo vệ phạm vi `input_scope` và quy trình xác nhận thay đổi.
- **Lớp Tất định (8 script Python trong `scripts/`):** Thực thi các bước chuẩn bị runtime, nạp/đối chiếu link Google Sheets, trích xuất Excel, kiểm tra QA, băm hash, so sánh diff, xuất `.drawio` và thao tác OOXML với đầu ra hoàn toàn lặp lại được (deterministic).

---

## 2. Luồng vận hành 6 bước & vai trò từng Script

![Quy trình 6 bước thống nhất Create Mode và Update Mode](images/workflow-6-steps.png)

### Bảng vai trò các Python Scripts

| Script | Trách nhiệm cốt lõi | Lệnh CLI tiêu biểu |
| :--- | :--- | :--- |
| **[scripts/ensure_runtime.py](../scripts/ensure_runtime.py)** | Chỉ dùng thư viện chuẩn Python; tự phát hiện hoặc tự khởi tạo venv cách ly trong cache người dùng (ngoài Git và ngoài thư mục Skill) khi chạy lần đầu sau `npx skills add`, giúp người dùng không phải chạy `pip install` thủ công. | `ensure_runtime.py` · `ensure_runtime.py --check-only` · `ensure_runtime.py --exec qa_check.py -- --help` |
| **[scripts/fetch_sheet.py](../scripts/fetch_sheet.py)** | Nạp link Google Sheets dưới quyền **Viewer** (tải hoặc nhận snapshot `.xlsx`), trích xuất bảng lịch sử thay đổi bên trong Sheet (nếu có) và thực hiện đối chiếu 3 chiều giữa Sheet Log ↔ Bảng Ghi Nhận Thay Đổi của DOCX cũ ↔ `diff_ir.py`, báo rõ giới hạn không đọc được Google Drive Version History API ở quyền Viewer. | `fetch_sheet.py fetch --url <sheet_url> --output-dir <work/sheet> --json`<br>`fetch_sheet.py reconcile --sheet-meta <meta.json> --prev-docx-revisions <prev.json> --diff <diff.json> --json` |
| **[scripts/parse_input.py](../scripts/parse_input.py)** | Trích xuất không mất mát toàn bộ sheet Excel (kể cả ẩn/rỗng), giữ nguyên tọa độ ô, vùng merge (không copy chui giá trị sang ô phụ), dropdown validation, comment, hyperlink, màu/đậm/gạch ngang và công thức kèm trạng thái cache. Không chạy macro, không tự tính công thức. | `parse_input.py --input <in.xlsx> --output <raw.json>` |
| **[scripts/qa_check.py](../scripts/qa_check.py)** | Kiểm định 2 giai đoạn (`design` và `delivery`): JSON Schema 1.1.0, trùng bảng/cột, PK bắt buộc & không nullable, tính hợp lệ của FK (trỏ đúng candidate key & tương thích kiểu kể cả `UNSIGNED`), khóa cứng dữ liệu gốc trên Sheet (`QA-INPUT-BOUND-FABRICATED` / `QA-INPUT-ADJUSTMENT`), cảnh báo nếu AI tự suy luận trigger (`QA-TRIGGER-INFERRED`), kiểm tra bắt buộc renderer `diagram-design` và tính hợp lệ của ảnh PNG + file `.drawio` xuất kèm. | `qa_check.py --ir <ir.json> --stage design --json`<br>`qa_check.py --ir <ir.json> --stage delivery --check-erd-artifacts --workspace-root <work> --json` |
| **[scripts/diff_ir.py](../scripts/diff_ir.py)** | So sánh cấu trúc giữa `previous_ir` và `current_ir` (bất biến theo thứ tự danh sách, nhạy thứ tự với composite PK/FK/Index/Partition), áp dụng luật bảo vệ `input_scope`, nhận đổi tên tường minh qua `--renames` (tự remap FK phụ thuộc), phát hiện thay đổi phá hủy (như thu hẹp `DECIMAL(10,2)` → `(10,4)`, `NVARCHAR(MAX)` → `NVARCHAR(50)`, bỏ `UNSIGNED`). | `diff_ir.py --previous <old.json> --current <new.json> --scope partial --output <diff.json>` |
| **[scripts/export_drawio.py](../scripts/export_drawio.py)** | Chuyển đổi tất định Design IR → file `.drawio` (`<mxfile>`) đặt cạnh DOCX để người dùng mở kéo thả chỉnh sửa độc lập trên draw.io / diagrams.net (hoặc import lại vào `diagram-design`). Ảnh PNG nhúng DOCX vẫn do skill `diagram-design` dựng. | `export_drawio.py --ir <ir.json> --inspection <inspect.json> --output <out_erd.drawio> --json` |
| **[scripts/ir_utils.py](../scripts/ir_utils.py)** | Tiện ích dùng chung & CLI: tính SHA-256 JSON chuẩn hóa (`hash`), tính ERD fingerprint (`fingerprints`), lập kế hoạch tái sử dụng hay vẽ lại ERD (`plan-erd`), tạo dòng lịch sử thay đổi chuẩn (`revision`), định dạng kiểu SQL (`format_data_type`), và khóa an toàn đường dẫn trong `--workspace-root` (`is_safe_workspace_path`). | `ir_utils.py hash --input <ir.json>`<br>`ir_utils.py fingerprints --ir <ir.json>`<br>`ir_utils.py plan-erd --ir <ir.json> --workspace-root <work>`<br>`ir_utils.py revision --mode create --operation-date YYYY-MM-DD` |
| **[scripts/build_docx.py](../scripts/build_docx.py)** | 3 lệnh con: `inspect` (soi cấu trúc, style, màu `visual_style`, bookmark, header/footer, tính năng không hỗ trợ), `build` (sao chép template & điền theo `document_mapping.json` với ghi file atomic), và `verify` (đối chiếu ngược độc lập IR ↔ DOCX, hash template, ảnh ERD và 7 cổng bàn giao). | `build_docx.py inspect --template <tpl.docx> --output <inspect.json>`<br>`build_docx.py build --template <tpl.docx> --ir <ir.json> --mapping <map.json> --workspace-root <work> --output <out.docx>`<br>`build_docx.py verify ... --docx <out.docx> --json` |

---

## 3. Năm cơ chế bảo vệ cốt lõi (Guardrails)

### 3.1. Phân tách dữ liệu gốc BA vs Đề xuất kỹ thuật của AI

Mỗi cột trong Design IR lưu tách biệt dữ liệu gốc từ Excel (`input_data_type`, `input_nullable`, `input_required`, `input_filter` kèm tọa độ `sources`) và thiết kế vật lý cuối cùng (`data_type`, `length`/`precision`/`scale`, `nullable`, `status`, `design_rationale`):

```mermaid
flowchart LR
    A["So sánh input_data_type / input_nullable<br/>với cột thiết kế trong IR"] --> B{"Có thay đổi<br/>input_nullable?"}
    B -- "Có (chưa duyệt)" --> ERR1["Lỗi chặn: QA-INPUT-ADJUSTMENT"]
    B -- "Không" --> C{"Có khác biệt<br/>kiểu / bound?"}
    C -- "Không đổi" --> OK["Hợp lệ (PASS)"]
    C -- "Có (đã có approval)" --> OK
    C -- "Chưa có approval" --> D{"Tự ý thêm bound thiếu<br/>(vd VARCHAR → VARCHAR(50))?"}
    D -- "Đúng" --> ERR_FAB["Lỗi chặn: QA-INPUT-BOUND-FABRICATED<br/>(giữ nguyên VARCHAR theo Sheet)"]
    D -- "Sai (đổi kiểu gốc / sửa bound đã có)" --> ERR2["Lỗi chặn: QA-INPUT-ADJUSTMENT"]
```

- **Tách `nullable` vật lý và cột `Nullable` trên Word:** Khi BA để trống ô bắt buộc của cột `id` (PK), IR giữ `nullable: false` (vật lý NOT NULL để qua kiểm tra PK) nhưng giữ `input_required: false`, nên cột `Nullable` trên Word chỉ in `N` khi BA ghi rõ bắt buộc (`input_required: true`), còn lại để trống — không bao giờ in `Y`.
- **Trường `status` vs `confirmation_status`:** Trong [assets/ir.schema.json](../assets/ir.schema.json), mọi thực thể thiết kế (table, column, constraint, index, partition, trigger, finding) đều bắt buộc dùng trường `status` (chỉ nhận `confirmed`, `inferred`, `proposed`, `pending_confirmation`) và **cấm** dùng key `confirmation_status` (key này chỉ dùng riêng trong `ir.diff.changes`).

### 3.2. Update Mode an toàn & xác nhận gắn mã băm SHA-256

1. **Dựng Baseline độc lập:** Khi không có IR cũ, Agent dùng `build_docx.py inspect` trên file `.docx` cũ để dựng `Previous IR`. Nếu phát hiện Tracked Changes, Comments, OLE objects hoặc vùng không đọc trọn vẹn → đánh `baseline_complete: false` và khóa ở `draft`.
2. **Không bao giờ tự xóa trên `partial` / `unknown`:** `diff_ir.py` giữ nguyên toàn bộ bảng/cột vắng mặt khi scope là `partial` hoặc `unknown`; ngay cả ở `full`, mục vắng mặt chỉ là `*_removed_candidate` (`pending_confirmation`).
3. **Xác nhận gắn SHA-256:** Trước mọi bản cập nhật, Agent phải trình bày bảng thay đổi cụ thể để người dùng xác nhận. Bản ghi `update_context.confirmation` lưu đồng thời:
   - `previous_docx_sha256` (hash file Word cũ)
   - `proposed_ir_sha256` (hash nội dung toàn bộ Proposed IR)
   - `approved_by` / `approval_reference` (bằng chứng xác nhận thực)
   Bất kỳ sửa đổi nào sau khi xác nhận đều làm sai lệch hash và vô hiệu hóa xác nhận cũ.
4. **Thay đổi phá hủy (Destructive):** Cần bằng chứng phê duyệt riêng trên từng mục thay đổi, không chấp nhận cờ AI tự bật.
5. **Bảo toàn tài liệu cũ:** Dùng chính bản sao của `.docx` cũ làm nền (`--template` = `--previous-docx`), xóa thông tin ký duyệt phiên bản trước (`previous_approvals_cleared`), nối thêm dòng mới vào bảng lịch sử thay đổi (`preserve_existing_rows: true`), và `verify_docx` tự động kiểm tra mọi đoạn văn/ô/bảng nằm ngoài vùng map không bị biến mất.

### 3.3. Cơ chế 1 ERD tổng thể, Fingerprint tái sử dụng & An toàn đường dẫn

- **1 sơ đồ duy nhất (`level: 1`, `diagram_type: "db-schema"`):** Chỉ dùng skill `diagram-design` có sẵn (bỏ qua giới hạn 5 bảng/8 cột ở mức task-local, tuyệt đối không sửa file global của `diagram-design`, không dùng renderer tự chế). Không cắt bớt cột, không chia nhỏ thành nhiều sơ đồ, không đổi khổ giấy Word. Song song đó, `scripts/export_drawio.py` xuất thêm 1 file `.drawio` đi kèm để chỉnh sửa độc lập về sau.
- **Đồng bộ màu từ template:** `build_docx.py inspect` trích `visual_style` (màu chữ, màu nền, theme colors, font) và `template_content_sha256`. ERD ghi các giá trị này vào `ir.brand_profile` để tái sử dụng đúng nhận diện của template.
- **ERD Fingerprint:** `ir_utils.compute_erd_fingerprint` băm toàn bộ bảng, cột, kiểu dữ liệu, PK/FK, quan hệ, `brand_profile`, `layout_config` và `renderer_version`. Chỉ tái sử dụng file PNG cũ khi fingerprint khớp 100%, file còn tồn tại trong `--workspace-root` và PNG nguyên vẹn.
- **Chống thoát thư mục & bom ảnh:** Mọi đường dẫn tương đối trong IR được chuẩn hóa theo `--workspace-root` và kiểm tra bằng `Path.resolve().relative_to(...)` (chặn `../`, đường dẫn tuyệt đối ngoài workspace, symlink/junction escape). Ảnh PNG bị giới hạn tối đa **64 triệu pixel** để chống `DecompressionBombError`.

### 3.4. Điền Word không đụng template gốc & giữ chuẩn OOXML

- **Copy-only & Atomic Save:** `build_docx.py` từ chối mọi `--output` trùng đường dẫn với template gốc hoặc file `.docx` cũ; kiểm tra `template_content_sha256` trước khi chạy; lưu file qua file tạm cùng thư mục rồi thay thế nguyên tử (atomic replace).
- **Bảo toàn định dạng OOXML:**
  - Giữ style đoạn (`<w:pPr>`), run (`<w:rPr>`), page break, tab, soft break, content control (`<w:sdt>`), độ rộng cột (`<w:tblGrid>`), viền/nền ô, header/footer (`stories`).
  - Tự động gỡ auto-numbering `<w:numPr>` và đặt lại thụt dòng khi ghi STT vào ô bảng (tránh lỗi đánh số kép `1. 1`).
  - Cấp ID duy nhất cho `wp:docPr` và `paraId` khi nhân bản block (`repeat_block`), tránh lỗi Word báo file hỏng.
  - Bật `<w:updateFields w:val="true"/>` để Word nhắc cập nhật Mục lục khi mở.
- **Kiểm chứng độc lập (`verify`):** Không dựa vào niềm tin vào file mapping mà đọc ngược file `.docx` đầu ra để kiểm tra: toàn bộ bảng/cột/kiểu/PK/FK/index có mặt đúng vùng bảng, không sót placeholder `{{...}}` ở body/header/footer, đúng SHA-256 ảnh ERD trong `<w:drawing>` và giữ nguyên logo trang bìa.

### 3.5. Bảy cổng kiểm định trạng thái `ready_for_review`

`build_docx.py verify` chỉ trả về `document_status = "ready_for_review"` khi **cả 7 điều kiện** sau cùng thỏa mãn (thiếu bất kỳ điều kiện nào sẽ tự động ở **`draft`**):

1. `qa_check.py` (delivery + ERD artifacts) và `build_docx.py verify` có **0 lỗi**.
2. `target_dbms` đã được xác định (khác `null` và `"unknown"`).
3. Không còn `unresolved_mappings` bắt buộc (`required: true`) và không còn `ir.findings` mức `error`.
4. Có đủ ảnh ERD hợp lệ đã nhúng đúng SHA-256 **và** `erd_policy.semantic_review_completed: true`.
5. Có `mapping.design_review` với `completed: true` và `reviewed_ir_sha256` khớp đúng hash IR hiện tại.
6. Có `mapping.document_review` với `completed: true`, tên renderer thực (Word/LibreOffice), `rendered_docx_sha256` khớp đúng file `.docx` đầu ra và `reviewed_pages` phủ đủ `1..page_count`.
7. *(Update Mode)* `baseline_complete != false`, không còn thay đổi chưa giải quyết hoặc thay đổi phá hủy chưa duyệt, không có tính năng Word không hỗ trợ, và `previous_approvals_cleared: true`.

---

## 4. Cấu trúc đóng gói & cơ chế cài đặt sạch (`install_skill.py`)

Repository áp dụng mô hình **Portable Skill Directory** (không cài vào `site-packages` bằng `pip install .`):

- **Bản phân phối runtime (Allowlist 23 file trong `SKILL_FILES`):** `SKILL.md`, `README.md`, `requirements.txt`, `install_skill.py`, 3 file trong `assets/`, 7 file trong `references/`, và 9 file trong `scripts/` (gồm `ensure_runtime.py`, `fetch_sheet.py`, `export_drawio.py`).
- **Cài 1 lệnh qua `npx skills`:** Hỗ trợ cài trực tiếp từ GitHub cho từng Agent (`-a codex`, `-a claude-code`, `-a antigravity`, `-a antigravity-cli`, `-a gemini-cli`, `-a cursor`, `-a github-copilot`, `-a '*'`...).
- **Cài offline qua `install_skill.py`:** Dùng cho máy không có Node.js; marker `.agents/skills/.database-design-install.json` lưu SHA-256 của cả 21 file và chế độ Claude (`link` hoặc `copy`), từ chối ghi đè chỉnh sửa cục bộ hoặc link thoát ngoài dự án.

---

## 5. Giới hạn & Khuyết điểm hiện tại (Internal Pilot)

Các điểm hạn chế đã được xác định qua quá trình kiểm thử và rà soát kỹ thuật (audit), để đội ngũ Dev/SA và người bảo trì nắm rõ phạm vi thực tế của bản `v1.0.0-rc.1`:

### 5.1. Phụ thuộc công cụ ngoài cho ERD và soi trực quan DOCX
- **Chưa có renderer ERD tất định đóng gói sẵn:** Skill ưu tiên `diagram-design` (+ Playwright/Chromium) và cho phép fallback sang renderer local, nhưng chưa tích hợp sẵn script sinh SVG/PNG trực tiếp từ Design IR. Trên máy không cài `diagram-design`, Agent phải tự dựng mã vẽ hoặc để `[ERD pending]` (trạng thái `draft`).
- **Chưa có helper render `.docx` → PNG đa nền tảng:** Để vượt qua cổng `document_review` (lên `ready_for_review`), máy vẫn cần Microsoft Word hoặc LibreOffice kèm công cụ chuyển PDF sang ảnh; `python-docx` không tự tính lại số trang/TOC.
- **Auto-bootstrap lần đầu cần mạng:** `scripts/ensure_runtime.py` tự tải 4 thư viện từ PyPI khi chưa có sẵn. Trong môi trường hoàn toàn offline hoặc Agent sandbox chặn mạng, cần cài thủ công từ mirror nội bộ; ngoài ra chưa có cơ chế file-lock khi nhiều tiến trình chạy bootstrap song song vào cùng thư mục cache venv.

### 5.2. Hạn chế trong Update Mode & xử lý OOXML
- **Thiếu thao tác thêm/xóa cả khối bảng trên DOCX nhiều bảng:** Update Mode bắt buộc điền trên bản sao của file `.docx` cũ (`--template` = `--previous-docx`) để bảo toàn nội dung viết tay. Tuy nhiên `build_docx.py` mới có `remove_paragraph`, `remove_table_row`, `populate_table_rows` và `repeat_block` (luôn xóa prototype), **chưa có `remove_table` / `remove_block` hay chế độ nối thêm block bảng mới** — nên phù hợp nhất khi sửa cột/nội dung bảng đã có, chưa thuận tiện khi thêm hoặc xóa hẳn bảng trên tài liệu v1 nhiều bảng.
- **Không vừa Update vừa đổi template mới:** Do ràng buộc cùng file nền để bảo vệ nội dung thủ công, việc chuyển tài liệu cũ sang một biểu mẫu Word mới hoàn toàn hiện cần chạy lại theo Create Mode.
- **Cấu trúc OOXML chưa hỗ trợ:** Dòng dữ liệu lặp có gộp ô dọc (`vMerge`), bảng lồng bảng (nested table), SmartArt, Textbox/Shape, Tracked Changes, Word Comments và đối tượng OLE.

### 5.3. Hạn chế về kiểm định tự động & backlog kỹ thuật sau Audit
- **Phạm vi kiểm tra của Python:** `qa_check.py` chỉ kiểm tra tính nhất quán cấu trúc (không chứng minh được 3NF hay tối ưu hiệu năng thực tế). Các trường rà soát/xác nhận trong JSON (`design_review`, `document_review`, `semantic_review_completed`, `update_context.confirmation`) là cơ chế kỷ luật quy trình gắn với SHA-256 do Agent ghi nhận, không thay thế rà soát trực tiếp của Dev/SA.
- **Giới hạn chiết xuất Excel (`parse_input.py`):** Không đánh giá công thức hay chạy macro; công thức trả chuỗi rỗng `""` (như `=IF(C10="","",ROW()-...)` trên dòng trống mẫu) bị báo thành thiếu cached value gây nhiễu cảnh báo; chưa trích xuất `defined_names` và Excel `tables`.
- **Các điểm kỹ thuật cần hoàn thiện ở bản tiếp theo:**
  - `verify_docx` đang khớp chuỗi chính xác cho tiêu đề cột `Nullable` (`"nullable"`), nên có thể bỏ qua kiểm tra cờ trên template có tiêu đề nhiều dòng (vd. `"Nullable\nN: Not Null"`).
  - Ràng buộc `UNIQUE` ghép chưa có trường `description` riêng trong `ir.schema.json`, dễ xung đột giữa quy ước viết mô tả nghiệp vụ và kiểm tra `Duy nhất: ...` trong `verify_docx`.
  - Kiểu `ENUM` chưa được kiểm tra thiếu tập giá trị trong `format_data_type` như `VARCHAR`/`DECIMAL`; `ir.schema.json` chưa khóa `additionalProperties` để bắt lỗi gõ sai tên key; và `diff_ir.py` đang mặc định gán `confirmation_status: "confirmed"` cho các thay đổi không phải xóa trước khi người dùng duyệt.

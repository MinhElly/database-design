# Hướng dẫn sử dụng Skill Database Design (TKCSDL)

Tài liệu này hướng dẫn chi tiết cho **người dùng cuối, Dev, SA và Tester** từ lúc cài đặt đến khi chạy thực tế hai chế độ **Tạo mới (Create Mode)** và **Cập nhật (Update Mode)**, đồng thời giải đáp các lỗi thường gặp.

![Quy trình 6 bước tạo mới và cập nhật TKCSDL](images/workflow-6-steps.png)

---

## 1. Chuẩn bị trước khi chạy

### 1.1. Môi trường máy tính

| Thành phần | Bắt buộc? | Mục đích |
| :--- | :---: | :--- |
| **Python 3.10+** | Bắt buộc | Chạy 8 script chuẩn bị runtime, tải/đối chiếu Sheet, trích xuất Excel, kiểm tra QA, diff, xuất `.drawio` và sinh file `.docx`. |
| **Agent Host** (Codex, Claude Code, Gemini CLI hoặc Antigravity) | Bắt buộc | Chạy AI Agent để phân tích nghiệp vụ và điều phối quy trình. |
| **Skill `diagram-design` + Playwright/Chromium** | Bắt buộc cho ảnh ERD | Vẽ sơ đồ ERD cấp cột và xuất ảnh PNG nhúng vào Word (không dùng renderer tự chế). File `.drawio` chỉnh sửa độc lập luôn được xuất kèm. |
| **Microsoft Word hoặc LibreOffice (`soffice`)** | Khuyến nghị | Render toàn bộ trang `.docx` sang PDF/ảnh để Agent kiểm tra trực quan bố cục trước khi nâng trạng thái lên `ready_for_review`. |

### 1.2. Các file đầu vào cần chuẩn bị

Đặt các file nội bộ vào thư mục `local/` (hoặc thư mục bất kỳ **đã được Git bỏ qua** — tuyệt đối không commit template hay file nghiệp vụ thật lên Git):

1. **Input CSDL (File Excel `.xlsx`/`.xlsm` hoặc link Google Sheets) — Bắt buộc:**
   - Chứa danh mục bảng, mối quan hệ và chi tiết cột (một sheet/bảng hoặc nhiều bảng trên một sheet đều được hỗ trợ).
   - **Với link Google Sheets (quyền Viewer):** Skill tải bản sao `.xlsx`, đọc tab Lịch sử thay đổi trong Sheet (nếu có) và đối chiếu 3 chiều với Bảng Ghi Nhận Thay Đổi của DOCX cũ + `diff_ir`. Lưu ý: ở quyền Viewer, Google chặn API đọc Version History ẩn của Drive nên mọi thay đổi phiên bản sẽ đối chiếu dựa trên tab lịch sử trong Sheet + snapshot hash + diff thực tế.
   - **Mẹo quan trọng:** Nếu file Excel có công thức động (`COUNTA`, `INDIRECT`, `VLOOKUP`...) dùng cho dữ liệu quan trọng, hãy **mở file bằng Excel rồi nhấn Save (Ctrl+S)** một lần để Excel lưu sẵn giá trị cache (vì script không tự chạy công thức/macro).
2. **Template Word nội bộ chuẩn (`.docx`) — Bắt buộc:**
   - Cung cấp đúng file biểu mẫu TKCSDL chuẩn của tổ chức.
   - Không cần sửa lại template hay tự thêm placeholder. Skill sẽ tự `inspect` cấu trúc, giữ nguyên bản gốc và chỉ điền vào **một bản sao mới**.
3. **File tùy chọn:**
   - **TKCSDL `.docx` bản cũ** *(bắt buộc cho Update Mode)*.
   - **Mockup giao diện** (ảnh chụp màn hình, wireframe) để AI đối chiếu chéo trường hiển thị.
   - **Thông tin kỹ thuật bổ sung:** DBMS mục tiêu & phiên bản (vd. `PostgreSQL 16`, `MySQL 8.0`, `Oracle 19c`, `SQL Server 2022`), ước lượng tải dữ liệu, chính sách lưu trữ (retention), quy ước đặt tên.

---

## 2. Cài đặt Skill (1 lệnh duy nhất cho từng Agent)

Skill hỗ trợ chuẩn [Agent Skills (`npx skills`)](https://skills.sh/) nên chỉ cần **1 lệnh duy nhất** — **không cần tự tạo `.venv` hay gõ `pip install`**. Lần chạy đầu tiên, Agent sẽ tự chạy `scripts/ensure_runtime.py` để tạo môi trường Python cách ly trong cache hệ thống (ngoài Git) và cài sẵn 4 thư viện runtime (`jsonschema`, `openpyxl`, `python-docx`, `Pillow`).

### 2.1. Chọn đúng lệnh cho Agent bạn đang dùng

- **Cài cho tất cả Agent trên máy (dùng chung mọi dự án):**
  ```sh
  npx skills add MinhElly/database-design --all -g
  ```
- **Codex:**
  ```sh
  npx skills add MinhElly/database-design -a codex -y
  ```
- **Claude Code:**
  ```sh
  npx skills add MinhElly/database-design -a claude-code -y
  ```
- **Antigravity (IDE):**
  ```sh
  npx skills add MinhElly/database-design -a antigravity -y
  ```
- **Antigravity CLI:**
  ```sh
  npx skills add MinhElly/database-design -a antigravity-cli -y
  ```
- **Gemini CLI:**
  ```sh
  npx skills add MinhElly/database-design -a gemini-cli -y
  ```
- **Cursor / GitHub Copilot / Windsurf / Cline / OpenCode / Agent bất kỳ:**
  ```sh
  npx skills add MinhElly/database-design -a cursor -y
  npx skills add MinhElly/database-design -a github-copilot -y
  npx skills add MinhElly/database-design -a windsurf -y
  npx skills add MinhElly/database-design -a cline -y
  npx skills add MinhElly/database-design -a opencode -y
  # Hoặc chọn nhiều agent cùng lúc:
  npx skills add MinhElly/database-design -a codex claude-code antigravity-cli -g -y
  ```

> **Các cờ hữu ích:**
> - `-g` (`--global`): cài toàn máy thay vì chỉ dự án hiện tại.
> - `--copy`: sao chép thẳng thay vì symlink (dùng khi Windows bị khóa quyền symlink).
> - Cập nhật bản mới: `npx skills update database-design` (thêm `-g` nếu cài global).
> - Gỡ bỏ: `npx skills remove database-design -y`.

### 2.2. Cài thủ công (khi máy không có Node.js hoặc môi trường offline)

```sh
git clone https://github.com/MinhElly/database-design.git
python database-design/install_skill.py --project-root <duong-dan-du-an>
# Hoặc toàn máy: python database-design/install_skill.py --scope user
# Quản lý: --check | --refresh | --uninstall | --copy-claude
```

Nếu máy offline không tự tải được thư viện từ PyPI, cài thủ công từ mirror nội bộ:
```sh
pip install -r .agents/skills/database-design/requirements.txt
```

### 2.3. Cách kích hoạt trong phiên chat mới

Luôn **mở phiên (session) mới** sau khi cài đặt:

| Nền tảng | Cách gọi Skill |
| :--- | :--- |
| **Codex** | Gõ `$database-design` kèm yêu cầu |
| **Claude Code** | Gõ `/database-design` kèm yêu cầu |
| **Antigravity (IDE & CLI)** | Nêu rõ yêu cầu dùng skill `database-design` |
| **Gemini CLI** | Chạy `/skills reload` (nếu cần), rồi yêu cầu dùng `database-design` |
| **Cursor / Copilot / Agent khác** | Nêu rõ sử dụng skill `database-design` trong khung chat Agent |

---

## 3. Hướng dẫn chạy Create Mode (Tạo mới TKCSDL)

### 3.1. Mẫu câu lệnh (Prompt) nên dùng

Càng cung cấp rõ đường dẫn file, DBMS mục tiêu và thông tin dự án thì kết quả càng ít phải hỏi lại:

```text
Dùng skill database-design để thiết kế CSDL và tạo tài liệu TKCSDL mới:
- Input Excel: local/Input_CSDL_OMS.xlsx
- Template Word: local/Template_TKCSDL.docx
- File đầu ra: out/TKCSDL_OMS_v1.docx
- DBMS mục tiêu: PostgreSQL 16
- Metadata trang bìa: Tên hệ thống "Hệ thống Quản lý Đơn hàng (OMS)", Mã dự án "PRJ-2026-01", Khách hàng "Phòng Vận hành".
```

*(Nếu bạn chưa có DBMS mục tiêu hoặc chưa có thông tin trang bìa, cứ bỏ qua — Skill vẫn thiết kế bình thường, để `chưa cấp` ở metadata tổ chức chưa biết và báo rõ `draft` chờ chốt DBMS.)*

### 3.2. Điều gì sẽ diễn ra trong quá trình chạy?

1. **Agent trích xuất & phân tích:** Đọc Excel + inspect Template Word, bỏ qua các sheet mẫu trống (có ghi chú rõ sheet nào bị bỏ qua).
2. **Tuân thủ độ dài trường dữ liệu trên Sheet & Trigger = `N/A`:**
   - Nếu trên Sheet chỉ ghi `VARCHAR` hoặc `DECIMAL` (chưa ghi độ dài), AI **giữ nguyên đúng `VARCHAR` / `DECIMAL`** và **tuyệt đối không tự đoán mò độ dài** (vì Sheet có thể được cập nhật bổ sung độ dài về sau).
   - Nếu AI thấy thực sự cần sửa một kiểu dữ liệu hoặc cờ `nullable` từ Sheet (vd. lệch kiểu FK/PK hoặc cột PK đang `nullable=true`), AI sẽ **dừng lại hỏi bạn xác nhận** trước khi áp dụng.
   - AI không suy luận trigger; mục Trigger trong tài liệu luôn ghi `N/A`.
3. **Vẽ ERD bằng `diagram-design` & xuất kèm `.drawio`:** Dùng duy nhất skill `diagram-design` vẽ 1 sơ đồ ERD tổng thể theo màu template để nhúng ảnh PNG vào Phần 2, đồng thời xuất thêm 1 file `.drawio` riêng cùng thư mục để bạn chỉnh sửa độc lập về sau. Nếu upload được lên link chia sẻ thì điền vào ô `Link ERD`, không thì giữ `N/A`. Phần 3–7 đặt về `N/A`, xóa các dòng mẫu thừa.
4. **Kiểm tra trang & bàn giao:** Nếu máy có Word/LibreOffice, Agent xuất PDF/ảnh để soi từng trang, sau đó bàn giao **file `.docx` + file ERD `.drawio`** kèm tóm tắt giả định và kết quả đối chiếu phiên bản trong chat.

---

## 4. Hướng dẫn chạy Update Mode (Cập nhật TKCSDL hiện có)

Update Mode được thiết kế cực kỳ chặt chẽ để **không bao giờ vô tình xóa mất bảng cũ hoặc làm mất nội dung viết tay** trong tài liệu cũ.

### 4.1. Luôn nêu rõ phạm vi đầu vào (`input_scope`)

| Phạm vi | Khi nào chọn | Cách Skill xử lý bảng/cột vắng mặt trong Excel mới |
| :--- | :--- | :--- |
| **`partial`** | File Excel mới chỉ chứa các bảng/phân hệ vừa thêm hoặc sửa. | **Giữ nguyên 100%** các bảng/cột không có trong file mới. Tuyệt đối không xóa. |
| **`full`** | File Excel mới là toàn bộ thiết kế mục tiêu mới nhất. | Bảng/cột vắng mặt chỉ được gắn nhãn **ứng viên xóa** và hỏi bạn duyệt tường minh trước khi xóa. |
| **`unknown`** | Chưa rõ file mới là một phần hay toàn bộ. | Giữ nguyên không xóa và hỏi bạn xác nhận phạm vi. |

### 4.2. Mẫu câu lệnh Update Mode

```text
Dùng skill database-design để cập nhật tài liệu TKCSDL:
- Tài liệu TKCSDL cũ: local/TKCSDL_OMS_v1.docx
- Template Word chuẩn: local/Template_TKCSDL.docx
- Input Excel cập nhật: local/Input_CSDL_OMS_delta.xlsx
- Phạm vi cập nhật: partial (chỉ cập nhật bảng order_info và thêm bảng payment_tx)
- File đầu ra: out/TKCSDL_OMS_v2.docx
- Phiên bản tài liệu mới: 1.1 (nếu chưa chốt thì để N/A)
```

### 4.3. Quy trình xác nhận bắt buộc trong Update Mode

1. Agent tái dựng trạng thái cũ (**Baseline IR**) từ file `.docx` cũ và chạy so sánh cấu trúc (`diff_ir.py`).
2. Trước khi tạo file `.docx` mới, Agent **bắt buộc hiển thị danh sách thay đổi cụ thể** (thêm bảng/cột, đổi kiểu, đổi tên, thay đổi phá hủy có thể ảnh hưởng dữ liệu cũ...) và **xin bạn xác nhận**.
3. Chỉ sau khi bạn đồng ý, Agent mới điền vào **bản sao của file `.docx` cũ**, xóa chữ ký/ngày duyệt cũ (tránh nhận nhầm chữ ký phiên bản cũ cho bản mới), nối thêm 1 dòng vào bảng Lịch sử thay đổi (`Chỉnh sửa`, loại `M`, liệt kê từng bullet thay đổi) và giữ nguyên mọi đoạn văn giải thích viết tay bên ngoài vùng cập nhật.

---

## 5. Hiểu đúng trạng thái bàn giao (`draft` vs `ready_for_review`)

Trạng thái này chỉ xuất hiện trong **báo cáo QA / tin nhắn chat** (không bao giờ đóng dấu `DRAFT` lên trang bìa Word):

- **`draft`:** File `.docx` vẫn đầy đủ nội dung để đọc và góp ý, nhưng còn ít nhất 1 yếu tố chưa hoàn tất, ví dụ:
  - Chưa chốt `target_dbms` (hệ quản trị CSDL).
  - Máy chưa có Word/LibreOffice để render và soi từng trang.
  - Chưa có công cụ vẽ ảnh ERD.
  - Còn thay đổi phá hủy chưa được duyệt hoặc tài liệu cũ có Tracked Changes / Comments / OLE object.
- **`ready_for_review`:** Đạt toàn bộ 7 cổng kiểm tra tự động + trực quan (0 lỗi QA, đã chốt DBMS, đã nhúng & soi ảnh ERD, đã render & soi từng trang DOCX, đã rà soát ngữ nghĩa thiết kế). **Đây là trạng thái sẵn sàng đưa Dev/SA duyệt — không thay thế chữ ký phê duyệt cuối cùng.**

---

## 6. Hạn chế & Điểm cần lưu ý khi sử dụng

Để tránh bất ngờ khi áp dụng thử nghiệm trong dự án thực tế, người dùng nên nắm rõ các giới hạn hiện tại của Skill:

| Nhóm hạn chế | Chi tiết thực tế | Cách ứng xử khuyến nghị |
| :--- | :--- | :--- |
| **Vẽ sơ đồ ERD** | Chưa tích hợp sẵn script vẽ ERD tất định; ưu tiên `diagram-design` (+ Playwright). Máy không có vẫn không bị lỗi nhưng phụ thuộc renderer local hoặc để `[ERD pending]` ở trạng thái `draft`. | Cài thêm `diagram-design` (hoặc đảm bảo máy có Edge/Chrome/Graphviz) nếu muốn ra ảnh ERD đẹp và ổn định. |
| **Soi trang & Mục lục Word** | `python-docx` không tự tính lại số trang/TOC; cần Microsoft Word hoặc LibreOffice để soi trực quan đạt `ready_for_review`. | Mở file `.docx` đầu ra bằng Word và chọn **Yes** khi hỏi *Update fields* (hoặc `Ctrl+A` → `F9`). |
| **Update Mode thêm/xóa bảng** | Rất mạnh khi sửa cột/mô tả/index trên các bảng đã có, nhưng `build_docx.py` chưa có thao tác thêm mới hoặc xóa hẳn cả khối bảng trên tài liệu v1 nhiều bảng, và chưa hỗ trợ vừa Update vừa đổi sang template khác. | Khi cần đổi biểu mẫu hoàn toàn hoặc thay đổi lớn số lượng bảng, chạy lại ở **Create Mode** rồi đối chiếu giữ lại ghi chú thủ công. |
| **Tính năng Word đặc biệt** | Không tự động xử lý được dòng lặp có gộp ô dọc (`vMerge`), bảng lồng bảng, SmartArt, Textbox, Tracked Changes, Word Comments hoặc đối tượng OLE. | Accept/gỡ Tracked Changes và Comments trước khi chạy Update Mode nếu muốn đạt `ready_for_review`. |
| **Công thức Excel & Quy ước 7 Phần** | Script không tự tính công thức Excel (dòng công thức trống `=IF(...,"",...)` cũng có thể tạo cảnh báo cache). Quy ước mặc định thiết kế theo khung 7 Phần nội bộ (chỉ viết Phần 2, Phần 3–7 thành `N/A`). | Mở Excel bấm **Save** trước khi chạy nếu có công thức quan trọng. Nếu dùng template khác khung 7 Phần hoặc template tiếng Anh, nêu rõ phạm vi mục cần điền trong prompt. |
| **Môi trường offline & Vai trò Dev/SA** | Lần chạy đầu tự tải 4 thư viện Python từ PyPI (cần mạng). Kiểm tra tự động chỉ xác nhận nhất quán cấu trúc, không thay thế rà soát nghiệp vụ 3NF/hiệu năng. | Máy offline cài trước `requirements.txt` từ mirror nội bộ; luôn coi Dev/SA là bước duyệt kỹ thuật cuối cùng. |

---

## 7. Xử lý sự cố thường gặp (FAQ)

| Hiện tượng / Thông báo | Nguyên nhân | Cách khắc phục |
| :--- | :--- | :--- |
| `Warning: N formula cell(s) have no cached value` | File Excel được tạo bằng tool hoặc chưa bấm Save trong Excel nên thiếu giá trị tính sẵn của công thức. | Nếu chỉ là công thức đánh STT ở dòng trống thì bỏ qua bình thường. Nếu là dữ liệu quan trọng, mở file bằng Excel → nhấn **Save** → chạy lại. |
| `Source changed; use --refresh to update the managed snapshot` | Source repo vừa cập nhật mới hơn bản cài trong `.agents/skills/`. | Chạy `python install_skill.py --project-root <du-an> --refresh`. |
| `Installed file was edited; preserving it` | Có người sửa tay file bên trong `.agents/skills/database-design/`. | Installer cố tình không ghi đè để tránh mất sửa tay. Hãy chuyển thay đổi đó ra source repo gốc hoặc gỡ/cài lại sau khi sao lưu. |
| Lỗi quyền tạo symlink/junction trên Windows | Máy doanh nghiệp khóa Developer Mode / hạn chế quyền tạo reparse point. | Chạy `python install_skill.py --project-root <du-an> --copy-claude` (hoặc để installer tự fallback sang copy). |
| Mục lục (TOC) trong Word chưa tự cập nhật số trang mới | `python-docx` không thể tự tính lại số trang Word. | Mở file `.docx` bằng Microsoft Word → chọn **Yes** khi Word hỏi *"Update fields"*, hoặc nhấn `Ctrl+A` rồi `F9`. |
| Không có `diagram-design` hoặc Playwright trên máy | Chưa cài skill vẽ sơ đồ phụ trợ. | Yêu cầu Agent dùng fallback renderer local (Graphviz / Mermaid / HTML+SVG) hoặc cài Playwright + Chromium theo [README.md](../README.md). |

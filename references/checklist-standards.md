# Checklist Thiết Kế CSDL Chuẩn (`RCHK-*`)

Tài liệu này quy định **Checklist thiết kế CSDL chuẩn nội bộ** (38 tiêu chí thiết kế + bảng chọn 23 kiểu dữ liệu) áp dụng khi thiết kế bảng, cột, khóa, index, partition, bảo mật và ánh xạ kiểu dữ liệu trong skill `database-design`.

> **Nguyên tắc phối hợp với Input Sheet của BA (Áp dụng thẳng không cần hỏi lại):**
> - **Mặc định áp dụng trực tiếp chuẩn Checklist (`standards_profile: "checklist"`, `logical_fk_only: true`) mà không cần dừng lại hỏi xác nhận người dùng** — bao gồm cả chuẩn hóa tên bảng/cột, PK `id UUID` (`pk_<table>_<col>`), đổi kiểu dữ liệu/độ dài theo bảng chuẩn (vd: `SMALLINT` cho năm, `DECIMAL(19,4)` cho tiền tệ, bổ sung độ dài hợp lý cho `CHAR`/`VARCHAR`), chuyển `is_deleted`/`deleted` sang `status`, bổ sung 4 cột audit, thiết kế quan hệ logic không tạo FK constraint vật lý (`logical_only: true`) kèm index `idx_<col>`, không suy diễn trigger (`N/A`), đánh partition theo năm/tháng cho bảng log/lịch sử và đánh dấu mã hóa trường nhạy cảm.
> - Vẫn giữ nguyên giá trị gốc từ Sheet BA vào `input_data_type`, `input_nullable`, `input_filter` trong Design IR để truy vết, và **tóm tắt rõ các điểm đã chuẩn hóa theo Checklist trong tin nhắn bàn giao cuối cùng** để Dev/SA rà soát. Chỉ dừng lại hỏi người dùng khi có mâu thuẫn nghiệp vụ, phạm vi cập nhật không rõ (`partial`/`unknown`), thay đổi cấu trúc/khổ giấy template Word, hoặc quyết định vật lý phụ thuộc DBMS chưa xác định.

---

## 1. Nguyên tắc chung & Đặt tên chuẩn (Checklist #1–9, #22–27)

| STT | Hạng mục | Yêu cầu chuẩn | Ví dụ đúng / Quy ước |
| :--- | :--- | :--- | :--- |
| 1 | Ngôn ngữ & định dạng | Dùng tiếng Anh, chữ thường (`snake_case`), dùng `_` ngăn cách, không khoảng trắng (`^[a-z][a-z0-9_]*$`). | `user_account`, `order_item` |
| 2 | Tên có ý nghĩa | Mô tả đúng mục đích; **loại bỏ từ chung chung** (`data`, `info`, `temp`, …). | `reward` (không dùng `reward_data`), `directive_document` (không dùng `directive_info`) |
| 3 | Tránh viết tắt khó hiểu | Dùng từ đầy đủ dễ hiểu. | `customer` (không dùng `cust`), `personal_characteristic` (không dùng `personal_charact`) |
| 4 | Nhất quán toàn DB | Cùng một khái niệm nghiệp vụ dùng thống nhất một tên xuyên suốt mọi bảng. | `citizen_id`, `created_by` |
| 5 | Không dùng từ khóa SQL | Tuyệt đối không đặt tên bảng/cột trùng từ khóa SQL (`ORDER`, `GROUP`, `SELECT`, `FROM`, `WHERE`, `JOIN`, `INDEX`, `KEY`, `TABLE`, `DATABASE`, `USER`, `ROLE`, `GRANT`, `EXPLAIN`, `DESCRIBE`). | `customer_order` (thay cho `order`), `user_account` (thay cho `user`) |
| 6 | Không bắt đầu bằng số | Ký tự đầu phải là chữ cái thường `a-z`. | `quarter_1` (không dùng `1st_quarter`) |
| 7 | Giới hạn độ dài | Tên bảng, cột, ràng buộc, index **không vượt quá 30 ký tự**. | `citizen_group_representative` (28 ký tự ≤ 30) |
| 8 | Không ký tự đặc biệt | Không chứa `#`, `@`, `%`, `&`, dấu cách, dấu `-`. | Chỉ dùng `[a-z0-9_]` |
| 9 | Tên bảng & Tên khóa | Tên bảng dùng **danh từ số ít** (`user_account`). Khóa chính: `pk_[tên bảng]_[tên trường]`. Khóa ngoại (nếu ghi nhận logic): `fk_[tên bảng]_[tên trường]`. | Bảng `user_account`; PK `pk_user_id`; FK `fk_order_id` |
| 22 | Tên trường Primary Key | Luôn đặt là `id`. | `id` |
| 23 | Tên trường Foreign Key | Theo mẫu `[bảng tham chiếu]_id`. | `organization_id` (tham chiếu bảng `organization`) |
| 24 | Tên trường Boolean | Dùng tính từ, động từ phân từ 2 hoặc danh từ; **bỏ tiền tố `is_`, `can_`, `has_`**. | Đúng: `runnable`, `subscribed`, `union_member`. Chưa đúng: `can_run`, `is_deleted`, `has_subscription`, `is_union_member` |
| 25 | Tên trường Date/Time | `[mô tả]_date` cho kiểu `DATE`; `[mô tả]_at` cho kiểu `DATETIME` (ngoại lệ Audit mục #37 dùng `created_date`, `last_modified_date`). | `effective_date` (`DATE`), `expired_at` (`DATETIME`) |
| 26 | Tên trường lưu trạng thái | `[entity]_status` hoặc `status` (nếu bảng chỉ có 1 trường trạng thái). | `status`, `payment_status`, `order_status` |
| 27 | Tên trường lượng/tiền & Tối giản | Tiền/lượng dùng `[description]_amount`. Thuộc tính riêng của entity **không lặp tiền tố tên bảng**. | `tax_amount`, `discount_amount`; trong bảng `document` dùng `name` (không dùng `document_name`) |

---

## 2. Thiết kế bảng, 3NF, Soft Delete, Index & Partition (Checklist #10–21)

| STT | Hạng mục | Yêu cầu chuẩn |
| :--- | :--- | :--- |
| 10 | Cấu trúc bảng | Mỗi bảng đại diện cho **1 thực thể nghiệp vụ cụ thể**; tránh gộp nhiều loại dữ liệu không cùng bản chất hoặc không rõ vai trò vào cùng một bảng. |
| 11 | Chuẩn hóa 3NF | Tuân thủ chuẩn hóa **3NF**: mọi thuộc tính không khóa phụ thuộc hoàn toàn vào khóa chính, tránh dư thừa/trùng lặp dữ liệu. Mọi ngoại lệ phi chuẩn hóa để tăng hiệu năng phải chốt với SA và ghi vào `denormalization_exception`. |
| 12 | Index | Đánh index cho các cột hay dùng filter và cột khóa ngoại:<br>• Tên index: `idx_[tên trường]`<br>• **Không dùng composite index** (mỗi index chỉ gồm 1 cột)<br>• Tránh index trùng lặp hoặc dư thừa<br>• **Không đánh index** trên cột có tập giá trị ít (`BOOLEAN`, `ENUM`, `TINYINT`, `status`, cờ phân loại ít giá trị). |
| 13 | Mối quan hệ giữa các bảng | Ghi rõ loại quan hệ (`1-1`, `1-n`, `n-n`) và mô tả nghiệp vụ đầy đủ trong tài liệu TKCSDL và trên sơ đồ ERD. |
| 14 | Bảng trung gian (`N-N`) & Trường `status` bắt buộc | • Bảng trung gian chứa 2 khóa ngoại tham chiếu và đặt tên theo format `[Bảng 1]_[Bảng 2]` theo **thứ tự bảng chữ cái** (vd: `category_question_project`).<br>• **BẮT BUỘC mọi bảng đều có trường `status`** (`ENUM('ACTIVE', 'DELETED', ...)` hoặc tương đương) mặc định `'ACTIVE'` để lưu trạng thái tồn tại của bản ghi; có thể bổ sung các giá trị enum kỹ thuật không liên quan nghiệp vụ khi cần. |
| 15 | Cơ chế xóa dữ liệu | **Xóa mềm** bằng cách đánh dấu `status = 'DELETED'` (không xóa vật lý; thay thế các cột cờ `is_deleted` / `deleted` rời rạc). |
| 16 | Lưu vết thay đổi | Với dữ liệu nghiệp vụ quan trọng, tạo bảng `[tên bảng]_history` để lưu lịch sử thay đổi. |
| 17 | Dữ liệu tăng trưởng mạnh theo thời gian | Đánh **partition theo năm hoặc theo tháng** (vd: `RANGE` partition theo `created_date`) cho các bảng log truy cập, log lịch sử thay đổi (`*_history`, `*_log`). |
| 18 | Ghi chú bảng | Mỗi bảng phải có mô tả/comment nêu rõ mục đích nghiệp vụ và phạm vi sử dụng. |
| 19 | Đối chiếu tài liệu & DB | Đối chiếu 1-1 danh sách trường giữa tài liệu TKCSDL và thiết kế DB, không thừa, không thiếu. |
| 20 | Không dùng FK constraint vật lý | **Các bảng KHÔNG dùng khóa ngoại vật lý (`FOREIGN KEY constraint`); CHỈ đánh index (`idx_[tên cột]`) cho các cột khóa ngoại tham chiếu.** Trong Design IR vẫn ghi nhận quan hệ ở `constraints.foreign_keys` / `fk_ref` kèm `"logical_only": true` (và `"cardinality"`) để hiển thị đầy đủ trên ERD/tài liệu mà không sinh DDL FK constraint. |
| 21 | Không dùng Trigger | Không suy luận hay sử dụng trigger (logic ẩn, khó debug/test, ảnh hưởng hiệu năng); xử lý ở tầng ứng dụng. Tài liệu luôn xuất `N/A`. |

---

## 3. Thiết kế trường, Bảo mật, Audit & Bảng chọn kiểu dữ liệu (Checklist #28–38)

| STT | Hạng mục | Yêu cầu chuẩn |
| :--- | :--- | :--- |
| 28–29 | Kiểu dữ liệu & Độ dài | Chọn đúng kiểu theo bảng bên dưới; xác định rõ độ dài hợp lý cho từng trường `CHAR`/`VARCHAR`, tránh `VARCHAR` quá lớn. *(Áp dụng trực tiếp theo Checklist khi `standards_profile: "checklist"`, vẫn lưu nguyên gốc `input_data_type` để truy vết và báo tóm tắt cho Dev/SA).* |
| 30 | Nullable | Ghi rõ trường bắt buộc (`NOT NULL`) và trường cho phép `NULL`. |
| 31 | Đồng nhất kiểu dữ liệu | Các trường cùng mục đích giữa các bảng phải cùng kiểu dữ liệu (vd: `from_date`, `to_date` thống nhất `DATE` hoặc `DATETIME`, không trộn lẫn). |
| 32 | Mã hóa dữ liệu nhạy cảm | Đánh dấu (`encrypted: true`, `encryption_note`) cho các trường nhạy cảm (mật khẩu, token, CCCD/CMND, hộ chiếu, bí mật cá nhân) — không lưu plaintext. |
| 33 | Giá trị mặc định | Định nghĩa rõ `default` khi có logic mặc định (vd: `status` default `'ACTIVE'`). |
| 34 | Tập giá trị cố định | Ánh xạ các trường có tập giá trị cố định sang `ENUM` hoặc bảng danh mục. |
| 35 | Ràng buộc khóa chính | PK duy nhất, tên cột `id`, kiểu dữ liệu **`UUID`**. |
| 36 | Unique constraint | Các trường cần tính duy nhất (`email`, `code`, …) phải khai báo `UNIQUE` constraint. |
| 37 | Audit columns bắt buộc | Mọi bảng phải có đủ 4 cột:<br>• `created_date DATETIME`<br>• `last_modified_date DATETIME`<br>• `created_by VARCHAR(50)`<br>• `last_modified_by VARCHAR(50)` |
| 38 | Ghi chú trường | Mỗi trường phải có mô tả ý nghĩa nghiệp vụ rõ ràng (từ BA hoặc comment DB). |

### Bảng chọn kiểu dữ liệu chuẩn

| STT | Mô tả dữ liệu | Loại dữ liệu phù hợp |
| :---: | :--- | :--- |
| 1 | Text độ dài cố định | `CHAR` |
| 2 | Text độ dài thay đổi | `VARCHAR` |
| 3 | Mô tả ngắn (khoảng 16K ký tự) | `TEXT` |
| 4 | Mô tả trung bình (khoảng 4 triệu ký tự) | `MEDIUMTEXT` |
| 5 | Mô tả dài (khoảng 1 tỉ ký tự) | `LONGTEXT` |
| 6 | Thuộc danh sách giá trị cố định | `ENUM` |
| 7 | Ngày tháng | `DATE` |
| 8 | Ngày tháng giờ phút giây | `DATETIME` |
| 9 | `true`/`false`, `disable`/`enable`, `active`/`deactive` | `BOOLEAN` |
| 11 | Năm sinh (hoặc năm) | `SMALLINT` |
| 12 | Tiền tệ, lương | `DECIMAL(19,4)` |
| 14 | Số nguyên `-128 → 127` | `TINYINT` |
| 15 | Số nguyên `0 → 255` | `TINYINT UNSIGNED` |
| 16 | Số nguyên `-32,768 → 32,767` | `SMALLINT` |
| 17 | Số nguyên `0 → 65,535` | `SMALLINT UNSIGNED` |
| 18 | Số nguyên `-8,388,608 → 8,388,607` | `MEDIUMINT` |
| 19 | Số nguyên `0 → 16,777,215` | `MEDIUMINT UNSIGNED` |
| 20 | Số nguyên `-2,147,483,648 → 2,147,483,647` | `INT` / `INTEGER` |
| 21 | Số nguyên `0 → 4,294,967,295` | `INT UNSIGNED` / `INTEGER UNSIGNED` |
| 22 | Số nguyên `±9.22×10¹⁸` | `BIGINT` |
| 23 | Số nguyên `0 → 1.84×10¹⁹` | `BIGINT UNSIGNED` |

---

## 4. Kiểm tra tự động bằng CLI (`qa_check.py --checklist`)

Khi thiết kế theo Checklist chuẩn này, đặt `"standards_profile": "checklist"` và `"logical_fk_only": true` trong `ir.design_context`, sau đó chạy:

```bash
<python-interpreter> "<skill-root>/scripts/qa_check.py" --ir <design_ir.json> --stage design --checklist --json
```

Lệnh này thực thi đầy đủ kiểm tra cấu trúc chuẩn kết hợp các quy tắc tất định `RCHK-*` (định dạng & độ dài `≤ 30` ký tự, từ khóa SQL, từ chung chung `data`/`info`/`temp`, tiền tố boolean `is_`/`can_`/`has_`, quy tắc `*_date`/`*_at`, PK `id UUID` & `pk_<table>_<col>`, cột `status` bắt buộc, 4 cột audit chuẩn, chỉ mục đơn `idx_<col>` không composite và không đánh lên cột ít giá trị, yêu cầu đánh index cho FK không tạo FK vật lý, partition bảng lịch sử/log, kiểu dữ liệu `SMALLINT`/`DECIMAL(19,4)` và độ dài `CHAR`/`VARCHAR`).

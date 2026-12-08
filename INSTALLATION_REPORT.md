# Báo cáo bổ sung — Cài đặt project và Agent discovery

Ngày kiểm chứng: 2026-12-07 (Asia/Bangkok). Tiếp nối Phase 2 theo yêu cầu triển khai cài đặt thực tế; không thay đổi nghiệp vụ TKCSDL hoặc version.

## 1. Kết quả triển khai

Đã cài Skill ngay trong `C:\Code\database-design`:

```text
C:\Code\database-design\
├── SKILL.md                              # Source duy nhất để chỉnh sửa
├── scripts/, references/, assets/        # Source dùng chung
├── install_skill.py                      # Installer chỉ dùng Python standard library
├── .agents/skills/database-design/       # Snapshot sạch, 18 file, Codex + Gemini
├── .agents/skills/.database-design-install.json # Ownership + SHA-256
└── .claude/skills/database-design        # NTFS junction tới snapshot trên
```

`.claude` và `.agents` sử dụng cùng file runtime. Không liên kết tới toàn bộ repository vì repository có workbook local không thuộc phạm vi phân phối. Gemini dùng alias `.agents/skills/` theo tài liệu chính thức, không cần thêm bản sao `.gemini/skills/`.

Các thư mục cài đặt được tạo thật trên máy, nhưng được Git ignore để không duy trì các bản source trùng lặp. Khi clone source sang máy khác, chạy installer để tạo discovery paths tương ứng. Không cài global hoặc chỉnh cấu hình global của Agent.

## 2. Câu lệnh thực tế

CWD: `C:\Code\database-design`.

```powershell
.\.venv\Scripts\python.exe install_skill.py --project-root C:\Code\database-design
.\.venv\Scripts\python.exe install_skill.py --project-root C:\Code\database-design --check
```

Cả hai lệnh exit 0. Khi source thay đổi, cập nhật bản cài bằng:

```powershell
.\.venv\Scripts\python.exe install_skill.py --project-root C:\Code\database-design --refresh
```

Hành vi refresh được kiểm chứng trong automated tests. Installer từ chối ghi đè file runtime đã bị chỉnh tay hoặc bản cài không do installer quản lý. Muốn cài vào project khác, truyền đường dẫn project đang tồn tại vào `--project-root`; installer có thể được gọi bằng absolute path từ CWD bất kỳ.

Không chỉnh trực tiếp SKILL.md hoặc Python trong `.agents`/`.claude`. Chỉnh source ở root rồi refresh. `--check` chỉ đọc và so sánh nội dung/hash, không tạo hoặc sửa thư mục.

## 3. Native Agent discovery

| Nền tảng | Bằng chứng từ runtime thật | Trạng thái |
| --- | --- | --- |
| Codex CLI 0.166.0 | App-server `skills/list`, `forceReload: true`, CWD repository; trả `database-design`, path `.agents/skills/database-design/SKILL.md`, scope `repo`, `enabled: true`, không có lỗi của Skill | **DISCOVERY VERIFIED** |
| Claude Code 2.1.160 | Streaming control `initialize` trả command `database-design` với mô tả gắn `(project)`; đọc qua `.claude` junction | **DISCOVERY VERIFIED** |
| Gemini CLI | Không tìm thấy executable trên PATH; không tự cài thêm CLI | **NATIVE DISCOVERY NOT VERIFIED**; discovery path đã chuẩn bị theo tài liệu |

Kiểm tra Codex dùng app-server local, không gọi `thread/start` hoặc `turn/start`. Kiểm tra Claude chỉ gửi control initialize, không gửi user message, tắt tools và MCP bổ sung, không lưu session. Không có model turn hoặc upload workbook/template để lấy kết quả discovery.

Tài liệu đã đối chiếu: [Codex Skills](https://learn.chatgpt.com/docs/build-skills), [Claude Code Skills](https://code.claude.com/docs/en/skills), [Gemini CLI Skills](https://geminicli.com/docs/cli/skills/). Claude hỗ trợ skill directory link; Gemini hỗ trợ `.agents/skills` alias. Handshake kiểm chứng Claude dựa trên [control protocol trong SDK chính thức](https://github.com/anthropics/claude-agent-sdk-python/blob/main/src/claude_agent_sdk/_internal/query.py), không thêm SDK hoặc adapter vào core Skill.

Đã thử thêm `codex debug prompt-input` với chuỗi `$database-design`: lệnh local exit 0 nhưng không xác nhận được toàn bộ body trong output. Không dùng chẩn đoán này làm bằng chứng explicit activation. Native discovery không đồng nghĩa với Agent đã hoàn thành end-to-end nghiệp vụ.

Để sử dụng, mở phiên Agent tại repository này và gọi `$database-design` trong Codex hoặc `/database-design` trong Claude Code. Với Gemini khi CLI đã có sẵn: `/skills reload`, `/skills list`, sau đó yêu cầu dùng `database-design` và chấp thuận activation. Runtime internal DOCX template vẫn phải được người dùng cung cấp khi thực hiện nghiệp vụ thật.

## 4. Kiểm thử chức năng và regression

| Kiểm tra | Kết quả |
| --- | --- |
| Pytest toàn bộ | **78 passed, 0 failed, 0 skipped**, 62.81s |
| Baseline | 47 test cũ giữ nguyên và pass |
| Portability Phase 2 | 20 test tiếp tục pass |
| Installer mới | 11 test pass |
| Ruff | `All checks passed!`, exit 0 |
| `git diff --check` | Exit 0 |
| `install_skill.py --check` tại repository thật | Exit 0, 18 file khớp source, Claude link đúng |
| CLI qua `.agents` thật | 11/11 lệnh exit 0 |
| CLI qua `.claude` thật | 11/11 lệnh exit 0 |
| Schema/version | Không thay đổi; SKILL.md giữ 84 dòng |
| Linux/macOS | NOT VERIFIED |

22 lệnh CLI sử dụng interpreter của virtual environment runtime-only đã tạo sạch trong Phase 2, chạy từ các CWD synthetic ngoài repository. Mỗi đường dẫn cài đặt chạy đủ 4 `--help`, Parse Input, design QA, delivery QA, structural diff, DOCX inspect/build/verify. IR dùng image/spec tương đối và workspace root khác CWD. Template và dữ liệu đều synthetic.

11 installer tests kiểm tra cài sạch, shared link thực, cài lại không thay đổi file, check chỉ đọc, CLI từ CWD khác với path Unicode/khoảng trắng, bảo toàn hai loại foreign installation, refresh source qua cả hai discovery paths, từ chối local edits, chặn discovery link escape, báo file private không thuộc allowlist và marker hỏng mà không ghi đè.

## 5. Security và quản lý source

- Snapshot chỉ có 18 file trong allowlist; dùng chung constant `SKILL_FILES` giữa installer và portability tests.
- Không sao chép template nội bộ, workbook local, previous DOCX, .git, .venv hoặc artifacts từ repository.
- Marker hash nằm ngoài thư mục Skill; không đưa machine-specific source path vào core Skill.
- Kiểm tra boundary trước khi ghi vào discovery paths; từ chối linked source, discovery parent link và canonical snapshot link.
- Từ chối unowned installation, marker không hợp lệ, local edits và unlisted files; không xóa dữ liệu để ép cài thành công.
- Windows dùng junction khi không có quyền tạo symlink. Các path truyền vào PowerShell qua environment values, không ghép vào shell code.
- Không tự cài Agent CLI, đăng nhập, thay đổi Agent config global, commit, push, merge hoặc publish.

## 6. File bổ sung/thay đổi trong phần tiếp nối

| File | Mục đích |
| --- | --- |
| `install_skill.py` (mới) | Cài/check/refresh snapshot sạch và directory link project-local |
| `tests/test_install_skill.py` (mới) | Kiểm chứng installer và bảo toàn dữ liệu |
| `tests/test_portability.py` | Dùng allowlist chung từ installer, giữ nguyên chức năng tests |
| `.gitignore` | Bỏ qua đúng generated snapshot, marker và Claude link |
| `README.md` | Lệnh cài thực tế, layout shared, refresh/check và cách gọi Agent |
| `INSTALLATION_REPORT.md` (mới) | Báo cáo phần tiếp nối này |

Các chỉnh sửa Phase 2 có sẵn vẫn được giữ trên `feature/multi-agent-compatibility`. HEAD và `refactor/ai-first` vẫn là `71bd6f67af52cde2e8b8eeddd9a806497c8debea`. Chưa commit/push. [PHASE2_REPORT.md](./PHASE2_REPORT.md) ghi lại kết quả lịch sử của lần nghiệm thu Phase 2 trước phần cài đặt bổ sung này.

## 7. Bằng chứng và giới hạn còn lại

Evidence nằm tại:

`C:\Users\admin\.codex\visualizations\2026\12\07\01a250aa-610e-7f92-8b51-c8b17b39b866\discovery`

- [Codex discovery](C:/Users/admin/.codex/visualizations/2026/12/07/01a250aa-610e-7f92-8b51-c8b17b39b866/discovery/codex-discovery.json).
- [Claude discovery](C:/Users/admin/.codex/visualizations/2026/12/07/01a250aa-610e-7f92-8b51-c8b17b39b866/discovery/claude-discovery.json).
- [22 lệnh installed CLI, CWD, exit code và output](C:/Users/admin/.codex/visualizations/2026/12/07/01a250aa-610e-7f92-8b51-c8b17b39b866/discovery/installed-cli-commands.json).
- [JUnit 78 tests](C:/Users/admin/.codex/visualizations/2026/12/07/01a250aa-610e-7f92-8b51-c8b17b39b866/discovery/pytest-results.xml).
- [Chẩn đoán Codex prompt rendering](C:/Users/admin/.codex/visualizations/2026/12/07/01a250aa-610e-7f92-8b51-c8b17b39b866/discovery/codex-skill-expansion.json).

Phần cài đặt project và discovery thật trên Codex/Claude đã hoàn thành. Chưa xác minh Gemini native, explicit activation/full model execution, Business UAT hoặc end-to-end với template nội bộ. Không nâng trạng thái các phần đó thành PASS dựa trên Python CLI hoặc metadata discovery.

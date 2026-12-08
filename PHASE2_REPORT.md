# Báo cáo Phase 2 — Portability Fix & Multi-Agent Compatibility

Ngày kiểm chứng: 2026-12-07 (Asia/Bangkok).

## I. Tóm tắt kết quả triển khai

**PHASE 2 PASSED — READY FOR PHASE 3.**

PORT-01, PORT-02 và PORT-03 đã được khắc phục và kiểm chứng trên Windows 11, Python 3.13.0. Kết quả cuối: **67 passed, 0 failed, 0 skipped**, gồm **47 test baseline nguyên vẹn + 20 test portability mới**. Ruff và `git diff --check` trả exit code 0.

Bản Skill sạch gồm 18 file đã được xuất bằng đúng đoạn PowerShell trong README, cài runtime dependencies trong virtual environment mới ngoài repository, và chạy thành công 17 lệnh kiểm chứng. Design IR Schema giữ nguyên byte, SKILL.md giữ 84 dòng và workflow 6 bước. Không nâng version, commit, push, merge, tag hay publish. Dừng tại Phase 2.

**PORTABILITY VERIFIED** trong môi trường đã chạy. **MULTI-AGENT RUNTIME NOT VERIFIED**: chưa chạy end-to-end trên Claude Code, Codex hoặc Gemini CLI. Business UAT vẫn chưa hoàn thành.

## II. Baseline trước khi thay đổi

| Hạng mục | Kết quả xác minh |
| --- | --- |
| Repository | `C:\Code\database-design` |
| Branch khi bắt đầu | `feature/multi-agent-compatibility` đã tồn tại, được sử dụng lại |
| HEAD | `71bd6f67af52cde2e8b8eeddd9a806497c8debea` |
| `refactor/ai-first` | Cùng commit baseline; không thay đổi branch này |
| Working tree ban đầu | 13 file tracked đã sửa; 2 file untracked: `requirements-dev.txt`, `tests/test_portability.py` |
| Skill / Python metadata / IR | `1.0.0-rc.1` / `1.0.0rc1` / `1.1.0`, giữ nguyên |
| Baseline độc lập | Xuất `git archive --format=zip` từ đúng commit sang thư mục evidence ngoài repository |
| Pytest baseline độc lập | `47 passed in 7.89s`, exit 0 |
| Ruff baseline độc lập | `All checks passed!`, exit 0 |

Căn cứ Phase 1 là nội dung audit được cung cấp trong yêu cầu; repository không có báo cáo Phase 1 độc lập trong danh sách file tracked. Các kết luận P0 đã được tái hiện trực tiếp trên source baseline.

Lệnh chạy baseline (CWD là thư mục `phase2\baseline` trong evidence):

```powershell
C:\Code\database-design\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp C:\Users\admin\.codex\visualizations\2026\12\07\01a250aa-610e-7f92-8b51-c8b17b39b866\phase2\baseline-tests --tb=short
```

Các chỉnh sửa có sẵn được giữ lại và rà soát. Trước phần bổ sung trong phiên này, working tree đạt 57 passed và 2 failed; hai lỗi là UnicodeEncodeError khi CLI ghi đường dẫn tiếng Việt ra pipe Windows dùng cp1252. Không sửa hoặc hạ tiêu chuẩn 47 test baseline.

Lần pytest đầu trong sandbox gặp PermissionError ở thư mục tạm Windows, chưa phản ánh kết quả chức năng. Baseline và các lần kiểm chứng cuối chạy ngoài sandbox, dùng thư mục tạm riêng. Đây là giới hạn của môi trường thực thi; không thêm workaround làm yếu test vào source.

## III. Kết quả xử lý PORT-01

**Nguyên nhân:** khi gọi file trực tiếp, Python đặt `scripts/` lên import path nhưng không có Skill root; `from scripts.*` thất bại khi CWD ngoài Skill. Cả 4 CLI baseline chạy `--help` từ external project đều exit 1 với `ModuleNotFoundError: No module named 'scripts'`.

**Phương án:** bootstrap có điều kiện khi `__package__` rỗng, lấy Skill root bằng `Path(__file__).resolve().parent.parent`, đặt root ở đầu `sys.path`. Không đổi module, Python API, cấu trúc scripts, CWD hoặc yêu cầu PYTHONPATH. Import từ Skill root được ưu tiên hơn package `scripts/` của project người dùng.

Bổ sung cấu hình stdout/stderr UTF-8 tại entry point `__main__` để CLI không lỗi khi in đường dẫn Unicode ra pipe trên Windows. Test chức năng ép `PYTHONIOENCODING=cp1252`, đọc kết quả UTF-8 để kiểm chứng trực tiếp lỗi đã phát hiện. Python API khi import không bị cấu hình lại output stream.

**File thay đổi:** `scripts/parse_input.py`, `scripts/qa_check.py`, `scripts/diff_ir.py`, `scripts/build_docx.py`; cách gọi trong SKILL.md, README.md và bốn references liên quan.

**Bằng chứng:**

- 4 CLI `--help` từ repository root và external CWD: exit 0.
- `python -m scripts.<module> --help` cho cả 4 module từ repository root: exit 0.
- Test chức năng cho cả 4 CLI qua bản Skill tại đường dẫn có khoảng trắng hoặc tiếng Việt, gọi từ repository root và external project: pass.
- Project có package `scripts/` chứa module cố tình raise RuntimeError, đồng thời PYTHONPATH trỏ tới project: CLI vẫn sử dụng đúng module của Skill.
- Luồng thực tế synthetic gồm Parse Input, delivery QA, structural diff, DOCX inspect/build/verify; không chỉ kiểm tra help.

## IV. Kết quả xử lý PORT-02

**Nguyên nhân:** các call site tạo `Path(image_path)` / `Path(spec_path)` theo CWD. Khi CWD khác workspace, baseline trả `image_path_outside_workspace` cho image tương đối; khi image là absolute hợp lệ và spec tương đối, trả `spec_path_outside_workspace`.

**Phương án:** helper chung `resolve_workspace_path(raw_path, workspace_root)` trong `ir_utils.py`. Relative path được ghép với workspace root đã resolve thành absolute, tránh nối workspace hai lần khi chính workspace root cũng tương đối. Absolute/drive/root-anchored path không bị ghép lại. Khi thiếu workspace root, giữ cách hiểu path theo CWD trước đây.

Path được kiểm tra bằng `is_safe_workspace_path` trước thao tác với artifact. Boundary dùng `Path.resolve().relative_to(...)`, tiếp tục chặn traversal và link escape. Không ghi absolute path trở lại Design IR. Không sửa schema hoặc payload tính fingerprint.

**Call site đã rà soát:**

| Thành phần | Xử lý |
| --- | --- |
| `can_reuse_erd_artifact` | Resolve image/spec, kiểm tra boundary trước kiểm tra tồn tại hoặc mở PNG |
| `evaluate_erd_artifacts` | Resolve image/spec trước boundary, existence, size và PNG validation |
| DOCX `insert_erd_image` | Resolve image trước boundary và embedding |
| `verify_docx` | Resolve image trước boundary và kiểm tra media trong DOCX |
| `plan_selective_erd_updates` | Dùng helper reuse đã sửa, truyền tiếp workspace root |
| `compute_erd_fingerprint` / `project_erd_scope` | Rà soát: chỉ xử lý dữ liệu IR, không đọc artifact path; không cần sửa |

**File thay đổi:** `scripts/ir_utils.py`, `scripts/qa_check.py`, `scripts/build_docx.py`; regression trong `tests/test_portability.py`.

**Bằng chứng path safety:** relative image/spec, absolute path trong workspace, CWD khác workspace, root tương đối, khoảng trắng/Unicode đều pass; traversal `../`, absolute ngoài workspace và symlink hoặc junction escape đều bị từ chối. Test link escape chạy thật, không skipped; kiểm tra riêng spec escape với image hợp lệ. Artifact thiếu, PNG hỏng và fingerprint stale vẫn bị phát hiện. Khi không truyền workspace root, hành vi fallback cũ được giữ nguyên.

**Bằng chứng ERD/DOCX:** reuse đúng fingerprint, selective regeneration, Update Mode với artifact tương đối, bảo toàn manual snippet/revision history, hash previous DOCX không đổi. DOCX build và verify độc lập chạy khi CWD khác workspace. Cài đặt sạch còn kiểm chứng CLI với `--workspace-root "work space"` là path tương đối. IR lưu trên đĩa vẫn giữ relative image/spec.

## V. Kết quả xử lý PORT-03

**Phương án:** Portable Skill Directory + Python Runtime Dependencies. SKILL.md, scripts/, references/, assets/ và requirements.txt nằm chung trong một Skill directory. Không cài package `scripts` vào site-packages.

**Lý do:** phù hợp cấu trúc hiện có, schema tiếp tục được tìm dựa trên `__file__`, không cần đổi layout hoặc xây Python wheel cho các reference/asset của Agent Skill. Baseline `pip wheel --no-deps` đã kiểm chứng thất bại, exit 1: `Multiple top-level packages discovered in a flat-layout: ['assets', 'references']`.

`pyproject.toml` giữ metadata/version, dependency declarations và config pytest/Ruff; không còn khai báo wheel build backend được hỗ trợ. Không công bố `pip install .` là phương thức cài Skill. Việc bỏ build-system không có nghĩa pip mất mọi fallback build; phương thức được hỗ trợ và đã test là cài `requirements.txt` rồi gọi script bằng đường dẫn.

- Runtime: jsonschema, openpyxl, python-docx, Pillow; không thêm thư viện runtime mới.
- Development: requirements-dev.txt bao gồm runtime + pytest + Ruff.
- Playwright/Chromium là prerequisite bên ngoài, chỉ cho diagram-design export; không cài vào runtime kiểm chứng này.

**Fresh environment:**

- Project: `C:\Users\admin\.codex\visualizations\2026\12\07\01a250aa-610e-7f92-8b51-c8b17b39b866\phase2\Dự án sạch ngoài repository 2`.
- Skill: `.agents\skills\database-design` bên trong project trên; bản sao allowlist từ working tree hiện tại, không dùng HEAD cũ để phân phối bản sửa chưa commit.
- Tạo `.venv` mới bằng `python -m venv`; xác minh `sys.prefix != sys.base_prefix`.
- `python -m pip install -r <đường dẫn thực tế tới requirements.txt>`: exit 0; `pip check`: exit 0.
- Xác minh môi trường này không import được pytest/Ruff; toàn bộ CLI vẫn chạy được.
- Phiên bản runtime cài thật: jsonschema 4.26.0, openpyxl 3.1.5, python-docx 1.2.0, Pillow 13.0.0. Danh sách dependency bắc cầu nằm trong log pip list.
- 4 help + 7 lệnh chức năng CLI đều exit 0; design QA xác minh schema từ assets/ của Skill đã cài. DOCX verify báo `ready_for_review`; hash template synthetic giữ nguyên.

Lần đầu harness ghi log gặp encoding lỗi ở chính harness sau khi tạo venv; chưa đến bước cài dependencies. Đã lưu log lần thử đó, sửa encoding harness và dùng project/venv mới khác cho lần kiểm chứng hoàn chỉnh. Đây không phải kết quả cài đặt thành công được tính vào nghiệm thu.

## VI. Kết quả Multi-Agent Installation

Đã đối chiếu tài liệu chính thức ngày 2026-12-07; chỉ cập nhật README, không cài Agent CLI, đăng nhập, sửa global config hoặc upload dữ liệu.

| Nền tảng | Project scope | User scope | Discovery / invocation |
| --- | --- | --- | --- |
| Claude Code | `.claude/skills/database-design/` | `~/.claude/skills/database-design/` | Metadata discovery; tự chọn theo task hoặc `/database-design` |
| Codex | `.agents/skills/database-design/` | `~/.agents/skills/database-design/` | Scan từ CWD tới repo root; tự chọn hoặc `$database-design` |
| Gemini CLI | `.gemini/skills/database-design/` hoặc `.agents/skills/database-design/` | `~/.gemini/skills/database-design/` hoặc `~/.agents/skills/database-design/` | Metadata discovery, `activate_skill` và consent; `/skills list`, `/skills reload` |

Các path/invocation trên dựa trên [Claude Code skills](https://code.claude.com/docs/en/skills), [Codex skills](https://developers.openai.com/codex/skills/) (hiện redirect tới [Build skills](https://learn.chatgpt.com/docs/build-skills)) và [Gemini CLI skills](https://geminicli.com/docs/cli/skills/). Cấu trúc chung giữ theo [Agent Skills specification](https://agentskills.io/specification). README sửa hướng dẫn Codex user scope có sẵn để dùng path hiện được tài liệu chính thức công bố, không coi `$CODEX_HOME/skills` là tương đương trên mọi phiên bản.

Mỗi nền tảng dùng cùng requirements.txt và Python interpreter đã cài dependencies; shell permissions vẫn áp dụng riêng. Gemini consent kích hoạt Skill không thay thế quyền thực thi shell.

**Clean distribution:** xuất đúng 18 file tracked trong allowlist. Không sao chép nguyên scripts/, references/ hoặc working directory. Đối chiếu SHA-256 từng file bản phân phối với source cuối: khớp. Không có template/workbook/mockup/previous DOCX, artifact, .git, .venv, cache hoặc local config. Source allowlist không chứa symlink/junction; các mẫu credential phổ biến được rà soát không có kết quả khớp. Kiểm tra mẫu credential là kiểm tra bổ trợ, không phải chứng nhận tuyệt đối về mọi loại secret.

Test thêm file sentinel không được phép ngay bên trong scripts/, references/, assets/ và `.env`: bản xuất vẫn chỉ có đúng manifest. Template nội bộ tiếp tục do người dùng cung cấp tại runtime; template synthetic chỉ tồn tại trong dữ liệu kiểm thử, không thuộc bản phân phối.

## VII. Danh sách file thay đổi

Danh sách là tổng thay đổi so với baseline, gồm phần đã có khi bắt đầu và phần được bổ sung trong phiên này.

| File | Mục đích và ảnh hưởng |
| --- | --- |
| `scripts/parse_input.py` | Bootstrap direct CLI và output UTF-8; giữ Raw Input contract |
| `scripts/qa_check.py` | Bootstrap, UTF-8, resolve artifact theo workspace; giữ QA nghiệp vụ |
| `scripts/diff_ir.py` | Bootstrap và UTF-8; không đổi structural diff hoặc input_scope |
| `scripts/build_docx.py` | Bootstrap, UTF-8, workspace-relative ERD trong build/verify; giữ copy-only |
| `scripts/ir_utils.py` | Helper resolve path, boundary checking và reuse image/spec |
| `requirements.txt` | Chỉ runtime dependencies |
| `requirements-dev.txt` (mới) | Runtime + pytest/Ruff cho development |
| `pyproject.toml` | Làm rõ mô hình directory; bỏ khai báo build backend, giữ metadata/config/version |
| `SKILL.md` | Cách gọi CLI portable; giữ 84 dòng và workflow/nghiệp vụ |
| `README.md` | Cài runtime, ba nền tảng, discovery/consent, allowlist export, vai trò packaging |
| `references/input-schema.md` | Ví dụ Parse Input portable |
| `references/doc-structure.md` | Ví dụ DOCX inspect/build/verify portable và workspace root |
| `references/rules-erd-partition.md` | Ví dụ QA portable |
| `references/update-mode.md` | Ví dụ inspect/QA/diff portable |
| `tests/test_portability.py` (mới) | 20 test cases sau parametrization, subprocess/safety/Create/Update/distribution |
| `PHASE2_REPORT.md` (mới) | Báo cáo nghiệm thu này; không đưa vào Skill distribution |

Không sửa assets/ir.schema.json, năm module test baseline, fixtures baseline hoặc các rule nghiệp vụ 3NF/performance.

## VIII. Kết quả kiểm thử

| Nhóm kiểm tra | Kết quả |
| --- | --- |
| Baseline độc lập trước bổ sung | 47 passed, exit 0 |
| Baseline sau triển khai | 47 passed; file test giữ nguyên |
| Portability mới | 20 passed |
| Tổng pytest cuối | **67 passed, 0 failed, 0 skipped**, 22.17s, exit 0 |
| Ruff cuối | `All checks passed!`, exit 0 |
| `git diff --check` | exit 0 |
| Schema validation | Pass qua QA, cả source và Skill cài sạch |
| CLI direct/module/help | Pass; có functional subprocess tests và namespace collision |
| Fresh installation | 17/17 lệnh exit 0; venv mới, runtime-only |
| Path security | Traversal, absolute outside, link escape, thiếu/hỏng artifact, stale fingerprint: pass |
| Clean distribution | 18 file đúng allowlist và khớp hash source cuối |
| Linux / macOS | **NOT VERIFIED** — chỉ có môi trường Windows trong phiên này |
| Python 3.10–3.12 và phiên bản khác | **NOT VERIFIED** — chỉ thực chạy Python 3.13.0 |
| Claude Code / Codex / Gemini end-to-end | **NOT VERIFIED** |
| Business UAT; visual DOCX pagination/TOC; renderer diagram-design thật | **NOT VERIFIED trong Phase 2 này** |

Bằng chứng lưu ngoài repository tại thư mục sau:

`C:\Users\admin\.codex\visualizations\2026\12\07\01a250aa-610e-7f92-8b51-c8b17b39b866\phase2`

- [Lệnh và output fresh installation](C:/Users/admin/.codex/visualizations/2026/12/07/01a250aa-610e-7f92-8b51-c8b17b39b866/phase2/installation-commands.json): arguments thực tế, CWD, exit code, stdout/stderr của cả 17 lệnh.
- [Các lệnh installation dạng PowerShell](C:/Users/admin/.codex/visualizations/2026/12/07/01a250aa-610e-7f92-8b51-c8b17b39b866/phase2/verified-installation-commands.ps1).
- [Log pytest/Ruff/Git cuối](C:/Users/admin/.codex/visualizations/2026/12/07/01a250aa-610e-7f92-8b51-c8b17b39b866/phase2/regression-commands.json) và [JUnit](C:/Users/admin/.codex/visualizations/2026/12/07/01a250aa-610e-7f92-8b51-c8b17b39b866/phase2/pytest-results.xml).
- [Tái hiện baseline PORT-01/02](C:/Users/admin/.codex/visualizations/2026/12/07/01a250aa-610e-7f92-8b51-c8b17b39b866/phase2/baseline-reproduction.json). Lần pip trong log này bị sandbox chặn; lỗi discovery PORT-03 được xác minh bằng lần chạy ngoài sandbox riêng đã nêu ở mục V.
- [Manifest SHA-256](C:/Users/admin/.codex/visualizations/2026/12/07/01a250aa-610e-7f92-8b51-c8b17b39b866/phase2/distribution-manifest.json) và [kiểm tra distribution cuối](C:/Users/admin/.codex/visualizations/2026/12/07/01a250aa-610e-7f92-8b51-c8b17b39b866/phase2/distribution-check.json).
- [Harness installation](C:/Users/admin/.codex/visualizations/2026/12/07/01a250aa-610e-7f92-8b51-c8b17b39b866/phase2/verify_installation.py) và [harness regression](C:/Users/admin/.codex/visualizations/2026/12/07/01a250aa-610e-7f92-8b51-c8b17b39b866/phase2/verify_regression.py).

## IX. Kiểm tra regression

| Chức năng/bất biến | Bằng chứng |
| --- | --- |
| Parse Input, Unicode, merged/formula/hidden sheets | Test baseline + direct CLI synthetic pass |
| Design QA, Delivery QA, Schema 1.1.0 | Baseline và portable/fresh CLI pass |
| PK/FK/constraints/index/partition/3NF rules | Không đổi rule hoặc logic nghiệp vụ; baseline pass |
| Structural diff, input_scope full/partial/unknown | Baseline pass; chỉ bootstrap/output thay đổi trong diff CLI |
| ERD fingerprinting/partitioning/reuse/selective regeneration | Payload/hash logic không đổi; baseline và relative-path tests pass |
| Update Mode và manual preservation | Baseline + portable test pass; hash previous DOCX không đổi |
| DOCX inspect/build/independent verify | Baseline + external CWD + clean runtime pass |
| Không ghi đè template/previous DOCX | Baseline pass; fresh template hash giữ nguyên |
| draft / ready_for_review / Human Technical Review | Gates giữ nguyên; baseline và portable tests pass |
| diagram-design integration | Hợp đồng giữ nguyên; không tuyên bố renderer đã chạy lại |

SHA-256 schema baseline và hiện tại cùng là:

`ea670f9f3dd4e2829c207547ab5117e90fbe93386b98ee564abd959244a7b15f`

Đối chiếu bytes trực tiếp trả `True`. Không tự chuyển path trong Design IR sang absolute.

## X. Trạng thái các vấn đề P0/P1/P2

| Vấn đề | Trạng thái sau Phase 2 |
| --- | --- |
| P0 PORT-01 | Đã xử lý, kiểm thử pass |
| P0 PORT-02 | Đã xử lý, kiểm thử pass; boundary không bị nới lỏng |
| P0 PORT-03 | Đã xử lý bằng directory + runtime requirements; fresh install pass |
| PORT-08, phần clean installation/distribution | Hoàn thành phần được giao; runtime end-to-end từng Agent chưa xác minh |
| PORT-04 — CLI fingerprint/selective planning | Ngoài phạm vi, không triển khai |
| PORT-05 — interpreter nâng cao | Ngoài phạm vi; chỉ cập nhật hướng dẫn cài dependencies cần thiết |
| PORT-06 — error handling refactor | Ngoài phạm vi; UTF-8 entry point chỉ sửa lỗi portability tái hiện thật |
| PORT-07 — workspace isolation mở rộng | Ngoài phạm vi |
| PORT-09 — font fallback | Ngoài phạm vi |
| PORT-10 — agents/openai.yaml | Ngoài phạm vi |

Không tự gán lại mức P1/P2 cho các mã vì không có bảng phân hạng đầy đủ của báo cáo Phase 1. Không phát hiện lỗ hổng bảo mật nghiêm trọng mới trong phạm vi đã rà soát. Không thêm MCP/A2A/orchestration/adapter hoặc sửa nghiệp vụ TKCSDL.

## XI. Hướng dẫn sử dụng Skill sau Phase 2

README có hướng dẫn cài theo project/user scope cho cả ba Agent. End user tiếp tục yêu cầu bằng ngôn ngữ tự nhiên; Agent tự resolve Skill root và Python interpreter đã cài dependencies, rồi gọi script bằng đường dẫn thực tế. Giữ project làm CWD và truyền workspace root khi artifact ở workspace riêng.

Các path dưới đây là môi trường thực đã kiểm chứng, không phải placeholder. Dùng để kiểm tra kỹ thuật với synthetic fixtures còn được giữ trong evidence:

```powershell
$projectRoot = 'C:\Users\admin\.codex\visualizations\2026\12\07\01a250aa-610e-7f92-8b51-c8b17b39b866\phase2\Dự án sạch ngoài repository 2'
$pythonInterpreter = Join-Path $projectRoot '.venv\Scripts\python.exe'
$skillRoot = Join-Path $projectRoot '.agents\skills\database-design'
$workRoot = Join-Path $projectRoot 'work space'
Set-Location -LiteralPath $projectRoot

& $pythonInterpreter -m pip install -r "$skillRoot\requirements.txt"
& $pythonInterpreter -m pip check
& $pythonInterpreter "$skillRoot\scripts\parse_input.py" --input "$workRoot\input.xlsx" --output "$workRoot\raw_input.json"
& $pythonInterpreter "$skillRoot\scripts\qa_check.py" --ir "$workRoot\design_ir.json" --stage design --json
& $pythonInterpreter "$skillRoot\scripts\qa_check.py" --ir "$workRoot\design_ir.json" --stage delivery --check-erd-artifacts --workspace-root 'work space' --json
& $pythonInterpreter "$skillRoot\scripts\diff_ir.py" --previous "$workRoot\design_ir.json" --current "$workRoot\design_ir.json" --scope partial --output "$workRoot\diff_report.json"
& $pythonInterpreter "$skillRoot\scripts\build_docx.py" inspect --template "$workRoot\synthetic_template.docx" --output "$workRoot\structure.json"
& $pythonInterpreter "$skillRoot\scripts\build_docx.py" build --template "$workRoot\synthetic_template.docx" --ir "$workRoot\design_ir.json" --mapping "$workRoot\mapping.json" --workspace-root 'work space' --output "$workRoot\output.docx"
& $pythonInterpreter "$skillRoot\scripts\build_docx.py" verify --template "$workRoot\synthetic_template.docx" --ir "$workRoot\design_ir.json" --mapping "$workRoot\mapping.json" --workspace-root 'work space' --docx "$workRoot\output.docx" --json
```

Tất cả lệnh tương ứng trong installation log trả exit 0. File log lưu arguments tuyệt đối đầy đủ; đoạn PowerShell trên gộp các path đó vào biến để dễ đọc. Template synthetic này phục vụ kiểm thử; không thay thế template nội bộ bắt buộc khi sử dụng thật.

## XII. Git status và git diff summary

Branch cuối: `feature/multi-agent-compatibility`; HEAD và branch baseline vẫn là `71bd6f67af52cde2e8b8eeddd9a806497c8debea`.

Diff tracked: **13 files changed, 229 insertions(+), 65 deletions(-)**. Ba file mới chưa tracked: requirements-dev.txt, tests/test_portability.py, PHASE2_REPORT.md. `git diff --stat` không tính file untracked.

```text
 M README.md
 M SKILL.md
 M pyproject.toml
 M references/doc-structure.md
 M references/input-schema.md
 M references/rules-erd-partition.md
 M references/update-mode.md
 M requirements.txt
 M scripts/build_docx.py
 M scripts/diff_ir.py
 M scripts/ir_utils.py
 M scripts/parse_input.py
 M scripts/qa_check.py
?? PHASE2_REPORT.md
?? requirements-dev.txt
?? tests/test_portability.py
```

Artifact do test tạo đã để ngoài repository; thư mục test tạm đầu tiên trong repository được chuyển sang evidence, không xóa thay đổi của người dùng. Git có cảnh báo chuyển LF/CRLF theo cấu hình hiện tại; `git diff --check` vẫn pass. Không commit/push/merge/tag/publish.

## XIII. Kết luận

**PHASE 2 PASSED — READY FOR PHASE 3.**

Ba lỗi P0 đã được tái hiện trên baseline và khắc phục bằng thay đổi có phạm vi rõ ràng; 47 test cũ và 20 test mới pass, Ruff sạch, schema/version/nghiệp vụ giữ nguyên. Bản phân phối sạch và luồng CLI synthetic được kiểm chứng bằng venv mới ngoài repository.

Kết luận giới hạn ở portability đã thực chạy trên Windows/Python 3.13.0. Không đồng nhất với multi-agent runtime verification, Business UAT, human technical approval hoặc visual DOCX sign-off. Chưa bắt đầu Phase 3.

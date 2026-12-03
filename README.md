# gemma4-v023-pure6

Pure, source-only declarative ADK coding agent package for **`Agent_v0.23-Pure6`** (`gemma-4-31b-it-qat-w4a16-ct`), achieving **`0.17` Public / `0.17` Private** (zero Public→Private drop) in Google's *Gemma 4 Developer Agent Competition*.

---

## 1. Cấu trúc mã nguồn (Source-Only)

```text
submission/
  agent.yaml                  # 1-Agent Pure-6 (6 workspace tools, zero graph tools / sub-agents)
  configs/sampling.yaml       # temperature=0.15, top_p=0.95, max_output_tokens=16384, thinking=4096, include_thoughts=true
  eval_config.yaml            # timeout_seconds=120, max_tool_calls=30, max_time_minutes=15, max_turns=100
  prompts/system.md           # Harness-aligned Pure-6 instruction (10,089 bytes, LF-only)
tests/
  test_v023_pure6_contract.py # Stdlib-only hash, LF, deterministic ZIP, ADK template & security tests
LICENSE                       # Apache License 2.0
```

---

## 2. Mổ xẻ Kiến trúc 8 Lớp của `Agent_v0.23-Pure6`

1. **Pure-6 Tool Surface (`submission/agent.yaml`):** Chỉ giữ 6 công cụ workspace cốt lõi (`run_command`, `read_file`, `edit_file`, `write_file`, `get_status`, `submit_patch`), bỏ hoàn toàn 3 graph tools và sub-agents để giảm nhiễu chọn tool trên model 31B lượng tử hóa (`W4A16`).
2. **Decoding & Prefix KV-Cache (`submission/configs/sampling.yaml`):** Giữ `thinking_budget: 4096` + **`include_thoughts: true`** để duy trì trí nhớ làm việc giữa các lượt và tận dụng vLLM Automatic Prefix Caching; đặt `temperature: 0.15` nhằm tăng độ chính xác chuỗi khớp trong `edit_file`.
3. **Thought State Anchor (`prompts/system.md` L1):** Giới hạn suy luận nội bộ 2–3 câu theo khung `[State: file:line | root_cause | patch_status]` và cấm chép nguyên văn file vào khối suy luận để chống cắt cụt `<|tool_call|>`.
4. **Workspace Layout & Pruned Dirs (`prompts/system.md` Mục 1):** Đọc thẳng tệp đích từ `## Workspace Layout` (depth 3) và nhận diện rõ 6 thư mục bị harness cắt bỏ (`tests/`, `docs_src/`, `docs/`, `examples/`, `test_data/`, `benchmarks/`).
5. **Anytime Early Working-Tree Patch (`prompts/system.md` Mục 2):** Khuyến khích tạo bản vá tối thiểu sớm (mục tiêu calls 3–6), không hủy working patch bằng `git checkout`/`git reset` trừ khi thay bằng bản đã xác minh tốt hơn, và hồi phục nhanh `FileEditError` bằng mở rộng 2–4 dòng ngữ cảnh.
6. **Phase-2-Aligned Verification + In-Memory Sentinel (`prompts/system.md` Mục 3):**
   - Dùng đúng cờ cách ly của bộ chấm Phase 2: `PYTHONSAFEPATH=1 PYTHONNOUSERSITE=1 python3 -s -m pytest <target> -k <selector> -p no:anyio -q` (không pipe qua `| tail` nên giữ nguyên exit code gốc).
   - Khi repo test lỗi môi trường/fixture, chạy fallback trên RAM (`PYTHONSAFEPATH=1 python3 -B -c "import ast; ...; print('INLINE_VERIFY_OK')"`) và cấm coi `0 tests collected` hoặc thiếu sentinel là `PASS`.
7. **Budget Anti-Deadlock & Patch Completeness (`prompts/system.md` Mục 5–6):** Làm rõ `budget_warning` chỉ hiện ở `<= 10` calls còn lại, `get_status`/`submit_patch` miễn phí lượt gọi, rà nhanh đủ yêu cầu trước `submit_patch`, và cấm chỉnh sửa mọi tệp test/runner config.
8. **Deterministic Packaging & Static Contract Gate (`tests/test_v023_pure6_contract.py`):** Đóng gói ZIP xác định (`1980-01-01`, quyền `0644`, LF-only, CRC & SHA-256), chặn path traversal / symlink và chặn biến mẫu ADK `{var}` chưa gắn `?`.

### Hạn chế đã biết khi mổ xẻ (cần lưu ý khi fork / phát triển tiếp)
- **`timeout_seconds: 120` trong `eval_config.yaml`:** Trên `swegemma`, tham số này dùng chung cho cả lệnh `pytest` của bộ chấm Phase 2 (`command_timeout_seconds`). Khi nâng cấp lên phiên bản mới, nên tăng lên **`240`** (hoặc tách riêng timeout agent và timeout verifier trong runtime tự xây).
- **Biên độ thời gian toàn cục:** `max_output_tokens: 16384` + `max_time_minutes: 15` khá rộng với trần 12h/nhiều task; cấu hình cân bằng hơn cho tập lớn là `max_output_tokens: 8192`, `max_time_minutes: 8`, `max_turns: 80`.
- **Chưa có Stale-Read Invalidation & bó hẹp vào Python:** Khi mở rộng đa ngôn ngữ hoặc nhiều lượt sửa trên cùng tệp, nên bổ sung quy tắc Stale-Read (tin diff mới nhất sau `edit_file`) và tổng quát hóa lệnh test ngoài `pytest`/`ast.parse`.

---

## 3. Hướng dẫn Sử dụng (Usage)

### 3.1. Chạy bộ kiểm thử hợp đồng (không cần cài thêm thư viện ngoài)
Yêu cầu duy nhất: Python 3.10+ (chỉ dùng thư viện chuẩn).

```bash
python3 -I -B tests/test_v023_pure6_contract.py
```

Kết quả đạt chuẩn: `Ran 8 tests ... OK` (kiểm tra đủ 4 tệp, SHA-256, LF-only, ZIP xác định, chống path traversal/symlink, chống rò biến `{var}` ADK, stdlib-only & không comment thừa).

### 3.2. Đóng gói `submission.zip` xác định từ mã nguồn
```bash
python3 -I -B -c "
import sys
from pathlib import Path
sys.path.insert(0, '.')
from tests.test_v023_pure6_contract import SUBMISSION, build_zip, inspect_directory, inspect_zip
members = inspect_directory(SUBMISSION)
raw = build_zip(members)
inspect_zip(raw, members)
Path('submission.zip').write_bytes(raw)
print('Wrote submission.zip:', len(raw), 'bytes')
"
```

### 3.3. Kiểm tra biên dịch với `adk-submission` / `swegemma` (tùy chọn)
Khi chạy trong môi trường đã cài `adk-submission` và `swegemma`, truyền trực tiếp thư mục `submission/` vào `validate_directory(Path("submission"), limits=limits)` và `compile_submission(...)` để xác minh cấu trúc ADK `LlmAgent` trước khi đánh giá hành vi trên GPU.

---

## 4. Hướng dẫn Bảo trì & Mở rộng (Maintenance)

### 4.1. Quy tắc chỉnh sửa an toàn
- **Giữ nguyên bản gốc đối chứng:** Không ghi đè lịch sử `v0.23` nếu dùng làm baseline; hãy tạo nhánh mới (`git checkout -b feat/<ten-thay-doi>`) cho mỗi biến thể.
- **Chuẩn định dạng tệp:** Mọi tệp trong `submission/` bắt buộc dùng **UTF-8, kết thúc dòng LF (`\n`), không CRLF (`\r\n`)**, không chứa symlink, không thêm tệp nhị phân hoặc bí mật.
- **An toàn mẫu ADK (`prompts/system.md`):** Không viết `{ten_bien}` dạng identifier trần trong prompt vì ADK sẽ nội suy state session và báo lỗi nếu khóa không tồn tại (nếu cần biến tùy chọn thì dùng `{ten_bien?}`).
- **Cập nhật hash kiểm định sau mỗi chỉnh sửa có chủ đích:** Khi thay đổi bất kỳ tệp nào trong `submission/`, tính lại `(bytes, SHA-256)` và cập nhật bảng `EXPECTED_MEMBERS` trong `tests/test_v023_pure6_contract.py`, sau đó chạy lại toàn bộ test.

### 4.2. Quy trình kiểm định đề xuất cho phiên bản kế tiếp
1. **Static Contract Gate:** Chạy `python3 -I -B tests/test_v023_pure6_contract.py` (Windows & Linux/WSL).
2. **Compiler Gate:** Chạy `validate_directory` + `compile_submission` trong môi trường offline.
3. **Behavioral Eval (quan trọng nhất):** Đánh giá lặp nhiều seed trên ít nhất `20–50` bài toán thực tế kèm ghi trace JSONL (`tokens`, `latency`, `exit_code`, `failure_bucket`) trước khi quyết định nâng cấp thay thế `v0.23-Pure6` (tránh tối ưu theo nhiễu của một lần chạy đơn lẻ).
4. **Nâng cấp công nghệ lõi (từ prompt sang runtime):** Nếu tự xây harness (Python/Rust), chuyển các quy tắc `Early Working-Tree Patch`, `Stale-Read`, khóa ghi tệp test và kiểm tra trước khi nộp thành cơ chế cưỡng bức trực tiếp trong runtime.

---

## 5. Giấy phép (License)

Phát hành theo giấy phép **Apache License, Version 2.0**. Xem toàn văn tại [`LICENSE`](LICENSE).

# CLAUDE.md

## Karpathy's AI Coding Principles

### 1. Think Before Coding
- Surface assumptions before writing code. If unsure, ask — don't silently guess what the user wants.
- When requirements are ambiguous, present tradeoffs and let the user choose.
- Diagnose root causes before applying fixes. A bug repeated 4 times means the architecture is wrong — stop patching, redesign.

### 2. Simplicity First
- Minimal code to solve the problem. No speculative features ("what if they need…").
- If 50 lines can do it, don't write 200. Three similar lines is better than a premature abstraction.
- Don't add a new dependency when stdlib can do it. Delete dead code, don't comment it out.

### 3. Surgical Changes
- Change only what needs changing. Don't refactor unrelated code, fix unrelated indentation, or reorganize imports.
- A clean git diff shows exactly what was needed — no noise.
- When the user says "fix X", they don't mean "fix X and also rewrite Y and clean up Z."

### 4. Goal-Driven Execution
- Define verifiable success criteria before coding. A test that passes = done.
- Every change should have a clear before/after: "before this fix, E drive showed 795; after, it shows its own actual count."
- Don't just write code and move on — verify it works. Run the tests. Start the app. Check the actual behavior.

---

## Project: Video Archive Manager

PySide6 + SQLite desktop app for managing AV video archives.

### Key Architecture

**Device identity**: volume serial, NOT drive letter. Two USB drives can both be `E:\` at different times.

**Data model**:
- `config.json` → `{devices: {serial: {dirs, volume_name, drive_letter, device_type}}}`
- `videos` table → `source_device_serial` (indexed) is the key link to devices
- `metadata_source` → `""` / `"scraper"` / `"manual"` — user edits are preserved

**Query rules** (enforced in tests):
- Always filter by `source_device_serial` first, path second. Never path-only.
- Scan only online device directories (`all_online_directories()`)
- Scraper only fills empty fields — never overwrites user edits

### Running
```bash
pip install -r requirements.txt
python main.py
python tests/test_full_flow.py    # 57 tests
python tests/test_list_features.py # 37 tests
python tests/test_metadata.py      # 22 tests
```

### Never
- Clear `config.json` or `videos.db` unless user explicitly requests it
- Add features not requested — ask first

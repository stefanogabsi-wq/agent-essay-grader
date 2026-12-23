# Packaging (for maintainers)

Teachers install with the text in the main README, which runs `packaging/launcher.py`. The launcher:

- stores the teacher's work in `~/Documents/Agent Essay Grader` (Windows: the real Documents folder, OneDrive-aware) and sets `ESSAY_DATA_DIR`;
- keeps the settings file with the AI key outside Documents and sets `ESSAY_ENV_FILE`:
  macOS `~/Library/Application Support/Agent Essay Grader/.env`, Windows `%APPDATA%\Agent Essay Grader\.env`;
- reuses a running copy of the app (checks `/api/info` on ports 8000-8019) instead of starting a second one;
- opens the browser on `/settings` when the chosen AI provider has no key yet (`needs_setup` in `/api/info`), otherwise on `/`.

## The double-click apps

Not offered for download: they are not signed, so computers warn about them. To offer them again, sign them first.
Run **Build apps** by hand from the Actions tab to build and test them. The zips are kept there for 14 days; nothing is released.

## Build and test locally (macOS)

```bash
uv sync
uv run --with "pyinstaller>=6.10" pyinstaller --noconfirm --clean packaging/essay-grader.spec
SMOKE_PORT=8765 uv run python packaging/smoke_test.py macOS     # or: source
```

The apps are unsigned. The icons are `packaging/icon.icns` (Mac) and `packaging/icon.ico` (Windows).

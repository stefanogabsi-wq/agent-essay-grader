# Packaging (for maintainers)

Two install routes for teachers, both double-click. Teacher guides: `docs/install-mac.md`, `docs/install-windows.md`.

| Route | What the teacher gets | Built by |
|---|---|---|
| A. Ready-made app | `Agent-Essay-Grader-macOS.zip` (an `.app` for Apple chips), `Agent-Essay-Grader-macOS-Intel.zip` and `Agent-Essay-Grader-Windows.zip` (a folder with `Agent Essay Grader.exe`) on the GitHub Release | `.github/workflows/build-apps.yml` with PyInstaller (`packaging/essay-grader.spec`) |
| B. Start file | `Start Essay Grader.command` (Mac) / `Start Essay Grader.bat` (Windows) in the source zip. Installs uv if missing, then `uv run python packaging/launcher.py` | nothing to build |

Both routes run `packaging/launcher.py`, which:

- stores the teacher's work in `~/Documents/Agent Essay Grader` (Windows: the real Documents folder, OneDrive-aware) and sets `ESSAY_DATA_DIR`;
- keeps the settings file with the AI key outside Documents and sets `ESSAY_ENV_FILE`:
  macOS `~/Library/Application Support/Agent Essay Grader/.env`, Windows `%APPDATA%\Agent Essay Grader\.env`;
- reuses a running copy of the app (checks `/api/info` on ports 8000-8019) instead of starting a second one;
- opens the browser on `/settings` when the chosen AI provider has no key yet (`needs_setup` in `/api/info`), otherwise on `/`.

## Make a release

```bash
git tag v1.1.0
git push origin v1.1.0
```

The workflow builds on `macos-latest`, `macos-15-intel` and `windows-latest`, runs `packaging/smoke_test.py` (demo mode, grades the
sample essay, no AI calls), zips the result and attaches the three zips to the release `v1.1.0`. It never runs on ordinary
pushes. You can also start it by hand from the Actions tab: then the zips are kept as build artifacts only.

## Build and test locally (macOS)

```bash
uv sync
uv run --with "pyinstaller>=6.10" pyinstaller --noconfirm --clean packaging/essay-grader.spec
SMOKE_PORT=8765 uv run python packaging/smoke_test.py macOS     # or: source
```

The apps are unsigned. The icons are `packaging/icon.icns` (Mac) and `packaging/icon.ico` (Windows).

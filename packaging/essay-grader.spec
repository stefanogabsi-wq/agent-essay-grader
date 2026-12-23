# PyInstaller spec for Agent Essay Grader (one-folder build).
#
# Build from the repository root:
#   uv sync --frozen
#   uv run --with pyinstaller pyinstaller --noconfirm --clean packaging/essay-grader.spec
#
# Output:
#   macOS   : dist/Agent Essay Grader.app        (double-click; stop it with Settings > Quit the app)
#   Windows : dist/Agent Essay Grader/Agent Essay Grader.exe   (a small window stays open; close it to stop)
#
# The app never stores data inside itself: see packaging/launcher.py for the user folders.
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).parent  # noqa: F821  (SPECPATH is set by PyInstaller)
NAME = "Agent Essay Grader"

# Pages and the marking key are read from disk next to the modules (Path(__file__).parent).
datas = [(str(ROOT / f), ".") for f in ("index.html", "office.html", "view.html", "settings.html", "key.html",
                                        "rubric.json", "LICENSE")]
# Translations, ready marking keys, sample essay. Not optional: a missing folder must stop the build.
for folder in ("static", "keys", "samples"):
    if not (ROOT / folder).is_dir():
        raise SystemExit(f"{folder}/ is missing: the app would not work without it")
    datas.append((str(ROOT / folder), folder))

binaries = []
hiddenimports = ["office_server", "llm", "graph", "rubric", "documents", "providers", "settings_store",
                 "api_settings", "api_key", "exams"]
# Packages with plugins, data files or lazy imports PyInstaller cannot see on its own.
for pkg in ("uvicorn", "langgraph", "langchain_core", "anthropic", "openai", "docx", "openpyxl",
            "aiosqlite", "multipart", "python_multipart", "websockets", "httptools", "uvloop", "watchfiles"):
    try:
        d, b, h = collect_all(pkg)
    except Exception:
        continue
    datas += d
    binaries += b
    hiddenimports += h
hiddenimports += collect_submodules("langgraph.checkpoint")

a = Analysis(  # noqa: F821
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "IPython", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821

IS_MAC = sys.platform == "darwin"
ICON = ROOT / "packaging" / ("icon.icns" if IS_MAC else "icon.ico")

exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=NAME,
    debug=False,
    strip=False,
    upx=False,
    # Windows: keep a console window. It tells the teacher where the work is saved
    # and closing it stops the app. macOS: no Terminal window, the app lives in the Dock.
    console=not IS_MAC,
    argv_emulation=False,
    icon=str(ICON) if ICON.exists() else None,
)
coll = COLLECT(  # noqa: F821
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name=NAME,
)
if IS_MAC:
    app = BUNDLE(  # noqa: F821
        coll,
        name=f"{NAME}.app",
        icon=str(ICON) if ICON.exists() else None,
        bundle_identifier="io.github.stefanogabsi-wq.agent-essay-grader",
        info_plist={
            "CFBundleDisplayName": NAME,
            "CFBundleShortVersionString": os.environ.get("APP_VERSION", "1.0.0").lstrip("v"),
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
        },
    )

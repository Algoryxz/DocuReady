# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for DocuReady standalone desktop sidecar."""
import os
import shutil
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None
# The sidecar entry point lives in /sidecar, while the canonical Python
# package lives in the repository-root /src directory.
sidecar_dir = Path(SPECPATH).resolve()
repo_root = sidecar_dir.parent
src_dir = str(repo_root / "src")

# Ensure src is on sys.path during analysis
if src_dir not in sys.path:
    sys.path.insert(0, src_dir)

hidden_imports = [
    "docuready",
    "docuready.domain.models",
    "docuready.domain.enums",
    "docuready.pipeline",
    "docuready.report.redact",
    "docuready.report.exporter",
    "docuready.ingest.extractor",
    "docuready.ingest.slot_classifier",
    "docuready.ingest.pdf_backend",
    "docuready.ingest.pdf_backend.base",
    "docuready.ingest.pdf_backend.pymupdf_backend",
    "docuready.normalize.normalizer",
    "docuready.evidence.calibrator",
    "docuready.rules.engine",
    "docuready.rules.matrix",
    "pymupdf",
    "fitz",
    "PIL",
    "PIL.Image",
    "numpy",
    "pydantic",
    "pytesseract",
] + collect_submodules("docuready")

datas = collect_data_files("pymupdf")
for notice_name in ("LICENSE", "NOTICE", "THIRD_PARTY_LICENSES.md"):
    notice_path = repo_root / notice_name
    if notice_path.is_file():
        datas.append((str(notice_path), "."))
binaries = []


def _resolve_tesseract_source() -> Path:
    """Locate the authoritative local Tesseract runtime directory."""
    env_dir = os.environ.get("DOCUREADY_TESSERACT_DIR")
    if env_dir and Path(env_dir).is_dir():
        return Path(env_dir).resolve()

    which_bin = shutil.which("tesseract")
    if which_bin:
        return Path(which_bin).resolve().parent

    if sys.platform == "win32":
        for candidate in (
            Path(r"C:\Program Files\Tesseract-OCR"),
            Path(r"C:\Program Files (x86)\Tesseract-OCR"),
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Tesseract-OCR",
        ):
            if (candidate / "tesseract.exe").is_file():
                return candidate

    raise RuntimeError(
        "Unable to locate authoritative Tesseract runtime for sidecar bundling. "
        "Install Tesseract-OCR or set DOCUREADY_TESSERACT_DIR."
    )


tesseract_src = _resolve_tesseract_source()
tess_exe_name = "tesseract.exe" if sys.platform == "win32" else "tesseract"
tesseract_exe = tesseract_src / tess_exe_name
if not tesseract_exe.is_file():
    raise RuntimeError(f"Tesseract executable not found at {tesseract_exe}")

# Bundle tesseract executable and runtime DLLs via PyInstaller binaries
binaries.append((str(tesseract_exe), "tesseract"))
for dll_path in sorted(tesseract_src.glob("*.dll")):
    binaries.append((str(dll_path), "tesseract"))

# Bundle licensing notices and provenance
doc_dir = tesseract_src / "doc"
if doc_dir.is_dir():
    for doc_file in sorted(doc_dir.iterdir()):
        if doc_file.is_file():
            datas.append((str(doc_file), "tesseract/doc"))

# Bundle tessdata language models and configs (eng, osd, plus extra hin/ori)
tessdata_src = tesseract_src / "tessdata"
if tessdata_src.is_dir():
    for root, _dirs, files in os.walk(tessdata_src):
        rel = Path(root).relative_to(tessdata_src)
        dest_dir = "tesseract/tessdata" if str(rel) == "." else f"tesseract/tessdata/{rel.as_posix()}"
        for fname in files:
            if fname.endswith(".jar"):
                continue
            datas.append((str(Path(root) / fname), dest_dir))

extra_tessdata = sidecar_dir / "tessdata_extra"
if extra_tessdata.is_dir():
    for trained in sorted(extra_tessdata.glob("*.traineddata")):
        datas.append((str(trained), "tesseract/tessdata"))

# Bundle scheme packs (generic.demo, odisha.subhadra, etc.) for frozen PackExecutionEngine
packs_src = repo_root / "packs"
if packs_src.is_dir():
    for root, _dirs, files in os.walk(packs_src):
        rel = Path(root).relative_to(packs_src)
        dest_dir = "packs" if str(rel) == "." else f"packs/{rel.as_posix()}"
        for fname in files:
            datas.append((str(Path(root) / fname), dest_dir))

a = Analysis(
    [os.path.join(SPECPATH, "docuready_sidecar.py")],
    pathex=[src_dir, SPECPATH],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "streamlit", "reportlab"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="docuready_sidecar",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="docuready_sidecar",
)

# PyInstaller 6 places datas/binaries inside _internal/. Mirror tesseract/ to the
# top-level dist/docuready_sidecar/tesseract/ directory so both sys._MEIPASS and
# Electron's SidecarManager resource layout find it without manual post-build steps.
dist_root = Path(DISTPATH) / "docuready_sidecar"
for folder_name in ("tesseract", "packs"):
    internal_dir = dist_root / "_internal" / folder_name
    top_dir = dist_root / folder_name
    if internal_dir.is_dir():
        if top_dir.exists():
            shutil.rmtree(top_dir)
        shutil.copytree(internal_dir, top_dir)

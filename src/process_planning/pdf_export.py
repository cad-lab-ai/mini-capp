"""PDF export of the built-in technical forms using a local Chromium browser."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory, mkdtemp

from .planning import render_operation, render_route


def browser_executable():
    candidates = []
    if sys.platform == "win32":
        for key in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
            if base := os.environ.get(key):
                candidates.extend(Path(base) / part for part in
                                  ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"))
    elif sys.platform == "darwin":
        candidates.extend(Path(path) for path in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                                                  "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"))
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    for name in ("msedge", "google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
        if executable := shutil.which(name):
            return executable
    raise ValueError("pdf_browser_missing: install Edge, Chrome or Chromium on the execution host")


def export_pdf(store, path, operation_id=None, revision=None):
    if operation_id is None:
        document = render_route(store, path, revision, standard_form=True)
        filename = "MK.pdf"
    else:
        document = render_operation(store, path, operation_id, revision)
        filename = "OK.pdf"
    browser = browser_executable()
    with TemporaryDirectory(prefix="mini-capp-print-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        source = work / "form.html"
        source.write_text(document["html"], encoding="utf-8")
        pdf = work / filename
        args = [browser, "--headless", "--disable-gpu", "--no-first-run", "--disable-background-networking",
                "--no-pdf-header-footer", f"--user-data-dir={work / 'profile'}",
                f"--print-to-pdf={pdf}", source.as_uri()]
        try:
            result = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    timeout=90, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired as exc:
            raise ValueError("pdf_print_timeout: browser exceeded 90 seconds") from exc
        if result.returncode or not pdf.is_file() or pdf.stat().st_size < 8:
            raise ValueError("pdf_print_failed: check local browser headless printing permissions")
        with pdf.open("rb") as stream:
            if stream.read(5) != b"%PDF-":
                raise ValueError("pdf_print_failed: invalid browser output")
        # Publish only complete files. The service's Git workspace remains clean.
        folder = Path(mkdtemp(prefix="mini-capp-export-"))
        target = folder / filename
        try:
            pdf.replace(target)
        except OSError:
            folder.rmdir()
            raise
    return {"path": str(target), "media_type": "application/pdf", "bytes": target.stat().st_size,
            "pages": document["pages"], "operation_id": operation_id, "validation": document["validation"]}

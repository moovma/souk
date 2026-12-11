"""Print the order lists to PDF with the browser already on the computer (Edge or Chrome)."""

import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor


def browser():
    """Edge or Chrome, or '' when neither is found."""
    if sys.platform == "win32":
        roots = [os.environ.get(name, "") for name in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        candidates = [os.path.join(root, *tail) for root in roots if root for tail in (
            ("Microsoft", "Edge", "Application", "msedge.exe"),
            ("Google", "Chrome", "Application", "chrome.exe"),
        )]
    elif sys.platform == "darwin":
        candidates = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                      "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                      "/Applications/Chromium.app/Contents/MacOS/Chromium"]
    else:
        candidates = [shutil.which(name) or "" for name in
                      ("google-chrome", "chromium", "chromium-browser", "microsoft-edge")]
    return next((path for path in candidates if path and os.path.exists(path)), "")


def _print(program, page, out):
    profile = tempfile.mkdtemp(prefix="souk-pdf-")
    try:
        if os.path.exists(out):
            os.remove(out)
        subprocess.run(
            [program, "--headless", "--disable-gpu", "--no-first-run", "--no-pdf-header-footer",
             "--user-data-dir=" + profile, "--virtual-time-budget=10000", "--print-to-pdf=" + out,
             "file:///" + os.path.abspath(page).replace("\\", "/").lstrip("/")],
            timeout=90, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        # the browser can hand the printing to a helper process and return first: wait for the file
        size, steady = -1, 0
        for _ in range(160):  # up to 40 s
            now = os.path.getsize(out) if os.path.exists(out) else -1
            steady = steady + 1 if now > 0 and now == size else 0
            if steady >= 2:
                return out
            size = now
            time.sleep(0.25)
        return ""
    except (OSError, subprocess.SubprocessError):
        return ""
    finally:
        shutil.rmtree(profile, ignore_errors=True)


def make(pages):
    """{page.html: out.pdf} -> the PDFs that were written."""
    program = browser()
    if not program or not pages:
        return []
    with ThreadPoolExecutor(max_workers=2) as pool:
        done = pool.map(lambda item: _print(program, *item), pages.items())
        return [path for path in done if path]

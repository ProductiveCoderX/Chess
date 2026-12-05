r"""
Download latest Stockfish (stable) by parsing stockfishchess.org/download HTML
with requests + BeautifulSoup.

Library only - no CLI. Import it from engine.py.

    from src.download import ensure_stockfish
    ensure_stockfish()  # blocking, returns Path to stockfish.exe

    # Non-blocking (game window stays responsive):
    from src.download import ensure_stockfish_async
    thread = ensure_stockfish_async()
    thread.join()  # join only when you actually need the engine

Behaviour:
- Keeps ONLY metadata in applications/stockfish_meta.json
- Before downloading, checks saved version == latest -> SKIP
- After download, keeps ONLY the engine binary, deletes archive + all other files
- Renames engine to `stockfish` (stockfish.exe on Windows) -> applications/

Final layout:
    applications/
        stockfish.exe         (Windows)  OR  stockfish (macOS / Linux)
        stockfish_meta.json

Requires: pip install requests beautifulsoup4
"""
from __future__ import annotations

import json
import platform
import re
import shutil
import tarfile
import tempfile
import threading
import zipfile
from pathlib import Path
from typing import Callable

import requests
from bs4 import BeautifulSoup

DOWNLOAD_PAGE = "https://stockfishchess.org/download/"
LATEST_RELEASE_URL = "https://github.com/official-stockfish/Stockfish/releases/latest"
ENGINE_NAME = "Stockfish"
META_FILENAME = "stockfish_meta.json"

FILES = {
    "stockfish-windows-x86-64-universal.zip": "Windows x86-64",
    "stockfish-windows-arm64-universal.zip": "Windows ARM64",
    "stockfish-macos-universal.tar.gz": "macOS (Intel + Apple Silicon)",
    "stockfish-linux-x86-64-universal.tar.gz": "Linux x86-64",
    "stockfish-linux-arm64-universal.tar.gz": "Linux ARM64",
    "stockfish-linux-riscv64-universal.tar.gz": "Linux RISC-V",
    "stockfish-android-arm64-universal.tar.gz": "Android ARM64",
    "stockfish-android-armv7-neon.tar.gz": "Android ARMv7",
}


def detect_os() -> str:
    s = platform.system().lower()
    if s == "darwin":
        return "macos"
    if s == "windows":
        return "windows"
    return "linux"


def resolve_app_dir(app_dir=None) -> Path:
    if app_dir is not None:
        return Path(app_dir)
    here = Path(__file__).resolve().parent
    root = here.parent if here.name == "src" else here
    return root / "applications"


def default_file_for(os_name: str, machine: str) -> str:
    machine = machine.lower()
    if os_name == "windows":
        return "stockfish-windows-arm64-universal.zip" if "arm" in machine else "stockfish-windows-x86-64-universal.zip"
    if os_name == "macos":
        return "stockfish-macos-universal.tar.gz"
    if "aarch64" in machine or "arm64" in machine:
        return "stockfish-linux-arm64-universal.tar.gz"
    if "riscv" in machine:
        return "stockfish-linux-riscv64-universal.tar.gz"
    return "stockfish-linux-x86-64-universal.tar.gz"


def get_links_from_html(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    links = {}
    for a in soup.find_all("a", href=True):
        href = a["href"]
        m = re.search(r"(stockfish-[a-z0-9\-]+\.(?:zip|tar\.gz))$", href)
        if m and "releases" in href:
            links[m.group(1)] = href
    return links


def get_latest_version(html: str) -> str:
    """Version like '19'. Tries HTML first, then GitHub redirect."""
    m = re.search(r"/tags/sf_([0-9]+(?:\.[0-9]+)?)", html)
    if m:
        return m.group(1)
    m = re.search(r"sf_([0-9]+(?:\.[0-9]+)?)", html)
    if m:
        return m.group(1)
    try:
        r = requests.get(LATEST_RELEASE_URL, timeout=30, allow_redirects=True)
        m = re.search(r"/tag/sf_([0-9]+(?:\.[0-9]+)?)", r.url)
        if m:
            return m.group(1)
    except Exception as e:
        print(f"  Could not resolve latest version from GitHub: {e}")
    return "unknown"


def load_meta(app_dir: Path) -> dict | None:
    meta_path = app_dir / META_FILENAME
    if not meta_path.exists():
        return None
    try:
        return json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        return None


def save_meta(app_dir: Path, meta: dict):
    app_dir.mkdir(parents=True, exist_ok=True)
    (app_dir / META_FILENAME).write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"Saved metadata: {app_dir / META_FILENAME}")


def engine_target_name(os_name: str) -> str:
    return "stockfish.exe" if os_name == "windows" else "stockfish"


def download(url: str, dest: Path, on_progress: Callable[[float, float], None] | None = None):
    print(f"Downloading:\n  {url}\n  -> {dest}")
    with requests.get(url, stream=True, timeout=60) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0))
        done = 0
        with open(dest, "wb") as f:
            for chunk in r.iter_content(chunk_size=1024 * 1024):
                if not chunk:
                    continue
                f.write(chunk)
                done += len(chunk)
                if on_progress:
                    on_progress(done, total)
                elif total:
                    print(f"\r  {done/1024/1024:.1f} / {total/1024/1024:.1f} MB", end="", flush=True)
    print("\nDone.")


def install_engine_only(archive: Path, app_dir: Path, os_name: str) -> Path:
    """Extract to temp, keep ONLY the engine binary, delete everything else."""
    app_dir.mkdir(parents=True, exist_ok=True)
    target = app_dir / engine_target_name(os_name)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        print(f"Extracting to temp {tmp} ...")
        if archive.suffix == ".zip":
            with zipfile.ZipFile(archive) as z:
                z.extractall(tmp)
        else:
            with tarfile.open(archive) as t:
                t.extractall(tmp)
        candidates = [p for p in tmp.rglob("*") if p.is_file() and "universal" in p.name]
        if not candidates:
            candidates = [p for p in tmp.rglob("*") if p.is_file() and p.suffix not in {".txt", ".md", ".json"}]
        if not candidates:
            raise RuntimeError("No engine binary found in archive")
        src = max(candidates, key=lambda p: p.stat().st_size)
        print(f"Found engine: {src} ({src.stat().st_size/1024/1024:.1f} MB)")
        print("Keeping ONLY this file, deleting all other extracted files...")
        if target.exists():
            target.unlink()
        shutil.move(str(src), str(target))
    if os_name != "windows":
        target.chmod(0o755)
    if archive.exists():
        archive.unlink()
        print(f"Deleted archive: {archive}")
    print(f"Installed: {target}")
    return target


def clean_app_dir(app_dir: Path, keep: set[str]):
    """Delete everything in applications/ except keep set (engine + meta)."""
    if not app_dir.exists():
        return
    for p in app_dir.iterdir():
        if p.name in keep:
            continue
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
        else:
            p.unlink(missing_ok=True)
        print(f"Deleted extra file: {p}")


def ensure_stockfish(
    app_dir=None,
    force: bool = False,
    os_name: str | None = None,
    filename: str | None = None,
    html_path: str | Path | None = None,
    on_progress: Callable[[float, float], None] | None = None,
) -> Path:
    """Ensure latest stable Stockfish is installed. Returns Path to the engine.

    Args:
        app_dir: folder to install into, default <project>/applications
        force: re-download even if saved version matches
        os_name: 'windows' / 'macos' / 'linux', default auto-detect
        filename: force exact file, e.g. 'stockfish-windows-x86-64-universal.zip'
        html_path: use a saved index.html instead of fetching the live page
        on_progress: optional callback(downloaded_bytes, total_bytes) for a progress bar
    """
    os_name = os_name or detect_os()
    machine = platform.machine()
    print(f"Detected OS: {os_name} ({platform.system()} {machine})")

    app_dir = resolve_app_dir(app_dir)
    app_dir.mkdir(parents=True, exist_ok=True)
    target = app_dir / engine_target_name(os_name)

    if html_path:
        html = Path(html_path).read_text(encoding="utf-8", errors="ignore")
        print(f"Parsed local file: {html_path}")
    else:
        print(f"Fetching {DOWNLOAD_PAGE} ...")
        html = requests.get(DOWNLOAD_PAGE, timeout=30).text

    links = get_links_from_html(html)
    if not links:
        raise RuntimeError("No stockfish links found in HTML!")

    latest_version = get_latest_version(html)
    print(f"Latest version found: {ENGINE_NAME} {latest_version}")

    # --- VERSION CHECK BEFORE DOWNLOADING ---
    saved = load_meta(app_dir)
    if saved:
        print(f"Saved metadata: {saved}")
    if not force and saved and saved.get("version") == latest_version and saved.get("engine") == ENGINE_NAME and target.exists():
        print(f"\nSKIP: You already have {ENGINE_NAME} {latest_version} at {target}")
        clean_app_dir(app_dir, keep={target.name, META_FILENAME})
        return target

    if saved and saved.get("version") != latest_version:
        print(f"UPDATE: saved={saved.get('version')} -> latest={latest_version}, downloading...")
    elif not target.exists():
        print("No engine found, downloading...")
    elif force:
        print("Force re-download...")

    wanted = filename or default_file_for(os_name, machine)
    if wanted not in links:
        print(f"{wanted} not in page, falling back")
        wanted = next(iter(links))
    url = links[wanted]
    print(f"Selected for this PC: {wanted}\nURL: {url}")

    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / wanted
        download(url, archive, on_progress=on_progress)
        install_engine_only(archive, app_dir, os_name)

    meta = {
        "engine": ENGINE_NAME,
        "version": latest_version,
        "os": os_name,
        "arch": machine,
        "filename": wanted,
        "url": url,
        "binary": target.name,
    }
    save_meta(app_dir, meta)
    clean_app_dir(app_dir, keep={target.name, META_FILENAME})

    print("\nFinal applications/ contents:")
    for p in sorted(app_dir.iterdir()):
        print(f"  {p.name}  ({p.stat().st_size} bytes)")
    return target


def ensure_stockfish_async(
    app_dir=None,
    force: bool = False,
    os_name: str | None = None,
    filename: str | None = None,
    html_path: str | Path | None = None,
    on_progress: Callable[[float, float], None] | None = None,
    on_done: Callable[[Path], None] | None = None,
    on_error: Callable[[Exception], None] | None = None,
) -> threading.Thread:
    """Same as ensure_stockfish(), but runs in a daemon background thread.

    Returns the Thread. Join it when you actually need the engine:

        thread = ensure_stockfish_async()
        # ... keep drawing the menu / board ...
        thread.join()
        # engine is now ready

    If the engine is already up to date, the thread returns almost instantly.
    """
    def _run():
        try:
            result = ensure_stockfish(
                app_dir=app_dir, force=force, os_name=os_name,
                filename=filename, html_path=html_path, on_progress=on_progress,
            )
            if on_done:
                on_done(result)
        except Exception as e:
            if on_error:
                on_error(e)
            else:
                print(f"Stockfish download failed in background thread: {e}")

    thread = threading.Thread(target=_run, daemon=True, name="stockfish-download")
    thread.start()
    return thread


if __name__ == "__main__":
    # Direct run for manual testing only - normal use is import from engine.py
    ensure_stockfish()
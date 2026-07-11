#!/usr/bin/env python3
"""
One-time download of the Whisper model for bundling into the sandbox image.

Fetches the CTranslate2 conversion of Whisper large-v3-turbo (~1.6GB) into
sandbox/whisper/large-v3-turbo/, which the sandbox Dockerfile COPYs into
the image. Run this once before your first `docker-compose build`; rebuilds
never re-download.

Transfers are done with curl (bundled with Windows 10+, macOS, and Linux):
it detects stalled connections (<10KB/s for 30s), resumes partial files,
and retries automatically. The download is staged in the system temp
directory (outside OneDrive, whose sync driver interferes with large
in-progress files) and moved into the project only when complete.

Usage:
    python scripts/download-whisper-model.py [--token hf_...]

A Hugging Face token is optional for this public model but raises rate
limits. Provide it via --token, the HF_TOKEN environment variable, or an
HF_TOKEN=... line in the project's .env file.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

MODEL_NAME = "large-v3-turbo"
FALLBACK_REPO = "mobiuslabsgmbh/faster-whisper-large-v3-turbo"
FALLBACK_FILES = [
    "model.bin",
    "config.json",
    "preprocessor_config.json",
    "tokenizer.json",
    "vocabulary.json",
]
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEST = PROJECT_ROOT / "sandbox" / "whisper" / MODEL_NAME
STAGING = Path(tempfile.gettempdir()) / f"whisper-{MODEL_NAME}-download"

MAX_ATTEMPTS = 10


def resolve_repo() -> str:
    """Ask faster-whisper for the model's HF repo if it's installed."""
    try:
        from faster_whisper.utils import _MODELS
        return _MODELS[MODEL_NAME]
    except Exception:
        return FALLBACK_REPO


def token_from_env_file() -> str:
    """Pick up HF_TOKEN from the project's .env, if present."""
    env_file = PROJECT_ROOT / ".env"
    if not env_file.is_file():
        return ""
    for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if line.startswith("HF_TOKEN=") and not line.startswith("#"):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def list_repo_files(repo: str, token: str) -> list[tuple[str, int]]:
    """[(filename, size_bytes)] from the HF API; falls back to a known list."""
    url = f"https://huggingface.co/api/models/{repo}?blobs=true"
    request = urllib.request.Request(url)
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            info = json.load(response)
        files = [
            (s["rfilename"], int(s.get("size") or 0))
            for s in info.get("siblings", [])
            if not s["rfilename"].startswith(".")
        ]
        if files:
            return files
    except Exception as e:
        print(f"Could not query the HF API ({e}); using the known file list.")
    return [(name, 0) for name in FALLBACK_FILES]


def dir_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def migrate_old_partials() -> None:
    """Keep bytes from earlier runs: a partial in the project directory is
    moved to staging, and a huggingface_hub '.incomplete' blob is turned
    into a curl-resumable model.bin.part."""
    if DEST.exists() and dir_bytes(DEST) > dir_bytes(STAGING) and not (
        DEST / "model.bin"
    ).is_file():
        print(f"Moving partial download ({dir_bytes(DEST) / 1e6:.0f} MB) to staging...")
        shutil.rmtree(STAGING, ignore_errors=True)
        STAGING.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(DEST), str(STAGING))

    cache = STAGING / ".cache"
    if cache.exists():
        part = STAGING / "model.bin.part"
        incompletes = sorted(
            cache.rglob("*.incomplete"), key=lambda f: f.stat().st_size, reverse=True
        )
        if incompletes and (
            not part.exists() or part.stat().st_size < incompletes[0].stat().st_size
        ):
            print(
                f"Recovering {incompletes[0].stat().st_size / 1e6:.0f} MB "
                "from the previous download..."
            )
            part.unlink(missing_ok=True)
            shutil.move(str(incompletes[0]), str(part))
        shutil.rmtree(cache, ignore_errors=True)


class ProgressReporter(threading.Thread):
    """Prints downloaded MB / percent / speed every few seconds, based on
    bytes on disk — robust regardless of terminal or output redirection."""

    INTERVAL = 5

    def __init__(self, watch_dir: Path, total_bytes: int):
        super().__init__(daemon=True)
        self.watch_dir = watch_dir
        self.total = total_bytes
        self.stopped = threading.Event()

    def run(self):
        last = dir_bytes(self.watch_dir)
        while not self.stopped.wait(self.INTERVAL):
            now = dir_bytes(self.watch_dir)
            speed = (now - last) / self.INTERVAL / 1e6
            last = now
            if self.total:
                pct = min(100.0, now / self.total * 100)
                print(
                    f"  {now / 1e6:7.0f} / {self.total / 1e6:.0f} MB"
                    f"  ({pct:5.1f}%)  {speed:6.1f} MB/s",
                    flush=True,
                )
            else:
                print(f"  {now / 1e6:7.0f} MB  {speed:6.1f} MB/s", flush=True)


def curl_download(url: str, dest: Path, token: str, resume: bool) -> None:
    """Download with curl: fail on stall (<10KB/s for 30s), resume partial
    output, retry up to MAX_ATTEMPTS."""
    cmd = [
        "curl", "-sS", "-L", "--fail",
        "--connect-timeout", "15",
        "--speed-limit", "10240",  # abort if slower than 10KB/s...
        "--speed-time", "30",      # ...for 30 seconds (stall detection)
        "-o", str(dest),
        url,
    ]
    if resume:
        cmd[1:1] = ["-C", "-"]
    if token:
        cmd[1:1] = ["-H", f"Authorization: Bearer {token}"]

    for attempt in range(1, MAX_ATTEMPTS + 1):
        result = subprocess.call(cmd)
        if result == 0:
            return
        if attempt == MAX_ATTEMPTS:
            sys.exit(f"Giving up after {MAX_ATTEMPTS} attempts (curl exit {result}).")
        print(
            f"  connection stalled/dropped (curl exit {result}) — "
            f"retrying ({attempt}/{MAX_ATTEMPTS}), progress is kept...",
            flush=True,
        )
        time.sleep(3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--token",
        default="",
        help="Hugging Face token (falls back to HF_TOKEN env var, then .env)",
    )
    args = parser.parse_args()

    if (DEST / "model.bin").is_file():
        print(f"Model already present at {DEST} — nothing to do.")
        return

    if not shutil.which("curl"):
        sys.exit(
            "curl not found — it ships with Windows 10+, macOS, and Linux.\n"
            "Install curl or run this on a machine that has it."
        )

    token = args.token or os.environ.get("HF_TOKEN", "") or token_from_env_file()
    if token:
        print("Using Hugging Face token.")

    repo = resolve_repo()
    files = list_repo_files(repo, token)
    total_bytes = sum(size for _, size in files)

    STAGING.mkdir(parents=True, exist_ok=True)
    migrate_old_partials()

    already = dir_bytes(STAGING)
    if already:
        print(f"Resuming — {already / 1e6:.0f} MB already downloaded.")
    print(f"Downloading {repo}")
    print(f"  staging: {STAGING}")
    print(f"  final:   {DEST}")

    reporter = ProgressReporter(STAGING, total_bytes)
    reporter.start()
    started = time.time()
    try:
        for filename, size in files:
            target = STAGING / filename
            if target.is_file() and size and target.stat().st_size == size:
                continue  # already complete
            url = f"https://huggingface.co/{repo}/resolve/main/{filename}"
            big = size > 10 * 1024 * 1024
            part = STAGING / (filename + ".part") if big else target
            target.parent.mkdir(parents=True, exist_ok=True)
            curl_download(url, part, token, resume=big)
            if big:
                if size and part.stat().st_size != size:
                    sys.exit(
                        f"{filename}: got {part.stat().st_size} bytes, expected "
                        f"{size}. Delete {part} and re-run."
                    )
                target.unlink(missing_ok=True)
                part.rename(target)
    finally:
        reporter.stopped.set()

    if not (STAGING / "model.bin").is_file():
        sys.exit("Download finished but model.bin is missing — check the output above.")

    print("Moving model into the project...")
    DEST.parent.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(DEST, ignore_errors=True)
    shutil.move(str(STAGING), str(DEST))

    total_mb = dir_bytes(DEST) / 1e6
    print(f"\nDone in {time.time() - started:.0f}s: {DEST} ({total_mb:.0f} MB)")
    print("The sandbox image will bundle it on the next `docker-compose build`.")


if __name__ == "__main__":
    main()

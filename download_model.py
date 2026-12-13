"""DM-Font 한국어 손글씨 모델을 내려받고 MODEL_SHA256.txt 값과 대조합니다.

이미 올바른 파일이 있으면 아무것도 하지 않습니다.
사용법: python download_model.py [저장 경로]
"""
from __future__ import annotations

import hashlib
import os
import sys
import time
import urllib.request
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent
MODEL_NAME = "korean-handwriting.pth"
NAME = MODEL_NAME
URL = f"https://github.com/clovaai/dmfont/releases/download/v1.0.0/{MODEL_NAME}"
ATTEMPTS = 4
APP_DATA_DIR_NAME = "AI손글씨제작"


def resource_root() -> Path:
    return Path(getattr(sys, "_MEIPASS", ROOT))


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return ROOT


def user_cache_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / APP_DATA_DIR_NAME
    return Path.home() / f".{APP_DATA_DIR_NAME}"


def _is_dir_writable(directory: Path) -> bool:
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / f".write_test_{os.getpid()}"
        probe.write_bytes(b"")
        probe.unlink()
        return True
    except OSError:
        return False


def default_model_path() -> Path:
    preferred = app_dir()
    if _is_dir_writable(preferred):
        return preferred / MODEL_NAME
    cache = user_cache_dir()
    cache.mkdir(parents=True, exist_ok=True)
    return cache / MODEL_NAME


def expected_sha256() -> str:
    for candidate in (resource_root() / "MODEL_SHA256.txt", app_dir() / "MODEL_SHA256.txt", ROOT / "MODEL_SHA256.txt"):
        if candidate.is_file():
            return candidate.read_text(encoding="utf-8").split()[0].lower()
    raise FileNotFoundError("MODEL_SHA256.txt 파일을 찾을 수 없습니다.")


def find_existing_model() -> Path | None:
    candidates = [
        resource_root() / MODEL_NAME,
        app_dir() / MODEL_NAME,
        user_cache_dir() / MODEL_NAME,
    ]
    seen: set[Path] = set()
    for path in candidates:
        resolved = path.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        if path.is_file() and path.stat().st_size > 0:
            return path
    return None


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(dest: Path, on_progress: Callable[[int, int], None] | None = None) -> None:
    request = urllib.request.Request(URL, headers={"User-Agent": "ai-handwriting-font"})
    with urllib.request.urlopen(request, timeout=60) as response, open(dest, "wb") as out:
        total = int(response.headers.get("Content-Length", 0))
        done = 0
        shown = -1
        while chunk := response.read(1 << 20):
            out.write(chunk)
            done += len(chunk)
            if on_progress is not None:
                on_progress(done, total)
            else:
                percent = done * 100 // total if total else 0
                if percent != shown and percent % 10 == 0:
                    shown = percent
                    print(f"  {percent}%", flush=True)


def ensure_model(
    target: Path | None = None,
    progress: Callable[[int, str], None] | None = None,
    verify_existing: bool = False,
) -> Path:
    """Ensure the model checkpoint exists locally; download and verify if missing."""
    expected = expected_sha256()
    existing = target if (target is not None and target.is_file()) else (None if target is not None else find_existing_model())
    if existing is not None:
        if not verify_existing or sha256(existing) == expected:
            return existing

    dest = target if target is not None else default_model_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.with_name(dest.name + ".part")

    if progress:
        progress(0, "AI 모델 다운로드 준비 중 (약 192MB, 최초 1회)…")
    else:
        print("AI 모델을 내려받습니다 (약 192MB).")

    last_error: Exception | None = None
    try:
        for attempt in range(1, ATTEMPTS + 1):
            try:
                def _on_chunk(done: int, total: int) -> None:
                    if progress:
                        pct = min(100, done * 100 // total) if total else 0
                        mb_done = done / (1024 * 1024)
                        mb_total = total / (1024 * 1024) if total else 192.0
                        progress(pct, f"AI 모델 다운로드 중 {mb_done:.0f}/{mb_total:.0f} MB ({pct}%)")

                fetch(partial, _on_chunk if progress else None)
                if progress:
                    progress(99, "AI 모델 무결성(SHA-256) 확인 중…")
                if sha256(partial) != expected:
                    raise ValueError("파일 해시가 MODEL_SHA256.txt와 다릅니다.")
                partial.replace(dest)
                if progress:
                    progress(100, "AI 모델 준비 완료")
                else:
                    print("AI 모델 준비 완료")
                return dest
            except (OSError, ValueError) as e:
                last_error = e
                if progress:
                    progress(0, f"모델 다운로드 재시도 중 ({attempt}/{ATTEMPTS})…")
                else:
                    print(f"다운로드 실패 ({attempt}/{ATTEMPTS}): {e}")
                if attempt < ATTEMPTS:
                    time.sleep(attempt * 3)
    finally:
        partial.unlink(missing_ok=True)

    raise RuntimeError(
        f"AI 모델을 내려받지 못했습니다. 인터넷 연결을 확인하거나 아래 주소에서 직접 받아 "
        f"{dest.parent} 폴더에 넣어 주세요.\n{URL}\n\n원인: {last_error}"
    )


def main() -> int:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / MODEL_NAME
    try:
        expected = expected_sha256()
        if target.is_file() and sha256(target) == expected:
            print("AI 모델 확인 완료")
            return 0
        ensure_model(target=target, verify_existing=True)
        return 0
    except Exception as e:
        print(e)
        return 1


if __name__ == "__main__":
    sys.exit(main())

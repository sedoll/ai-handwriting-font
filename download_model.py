"""DM-Font 한국어 손글씨 모델을 내려받고 MODEL_SHA256.txt 값과 대조합니다.

이미 올바른 파일이 있으면 아무것도 하지 않습니다.
사용법: python download_model.py [저장 경로]
"""
from __future__ import annotations

import hashlib
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NAME = "korean-handwriting.pth"
URL = f"https://github.com/clovaai/dmfont/releases/download/v1.0.0/{NAME}"
ATTEMPTS = 4


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(dest: Path) -> None:
    request = urllib.request.Request(URL, headers={"User-Agent": "ai-handwriting-font"})
    with urllib.request.urlopen(request, timeout=60) as response, open(dest, "wb") as out:
        total, done, shown = int(response.headers.get("Content-Length", 0)), 0, -1
        while chunk := response.read(1 << 20):
            out.write(chunk)
            done += len(chunk)
            percent = done * 100 // total if total else 0
            if percent != shown and percent % 10 == 0:
                shown = percent
                print(f"  {percent}%", flush=True)


def main() -> int:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / NAME
    expected = (ROOT / "MODEL_SHA256.txt").read_text(encoding="utf-8").split()[0].lower()
    if target.is_file() and sha256(target) == expected:
        print("AI 모델 확인 완료")
        return 0

    print("AI 모델을 내려받습니다 (약 192MB).")
    partial = target.with_name(target.name + ".part")
    for attempt in range(1, ATTEMPTS + 1):
        try:
            fetch(partial)
            if sha256(partial) != expected:
                raise ValueError("파일 해시가 MODEL_SHA256.txt와 다릅니다.")
            partial.replace(target)
            print("AI 모델 준비 완료")
            return 0
        except (OSError, ValueError) as e:
            print(f"다운로드 실패 ({attempt}/{ATTEMPTS}): {e}")
            if attempt < ATTEMPTS:
                time.sleep(attempt * 5)
    partial.unlink(missing_ok=True)
    print(f"모델을 받지 못했습니다. 아래 주소에서 직접 받아 {target.parent} 폴더에 넣어 주세요.\n{URL}")
    return 1


if __name__ == "__main__":
    sys.exit(main())

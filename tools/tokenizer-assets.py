"""Download the tiktoken encodings the service needs, so it never fetches them at runtime."""
import argparse
import hashlib
import os
import urllib.request
from pathlib import Path

ASSETS = {
    "cl100k_base": "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7",
    "o200k_base": "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d",
}


def main():
    argparse.ArgumentParser(description="Download tiktoken encodings into TIKTOKEN_CACHE_DIR and verify SHA256").parse_args()
    cache = Path(os.environ["TIKTOKEN_CACHE_DIR"])
    cache.mkdir(parents=True, exist_ok=True)
    for name, expected in ASSETS.items():
        url = f"https://openaipublic.blob.core.windows.net/encodings/{name}.tiktoken"
        with urllib.request.urlopen(url, timeout=30) as response:
            data = response.read(4_000_001)
        if len(data) > 4_000_000 or hashlib.sha256(data).hexdigest() != expected:
            raise ValueError("Tokenizer asset failed size or hash check")
        target = cache / hashlib.sha1(url.encode()).hexdigest()
        if target.exists() and target.read_bytes() != data:
            raise ValueError("Cached tokenizer asset differs from the download")
        if not target.exists():
            target.write_bytes(data)
        print(f"{name}: sha256={expected} bytes={len(data)}")


if __name__ == "__main__":
    main()

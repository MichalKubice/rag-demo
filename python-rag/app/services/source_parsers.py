import asyncio
import json
import shutil
import sys
from pathlib import Path

import trafilatura

from app.models.sources import SourceImportError, SourcePassage


async def _watch_memory(process, limit_mb: int):
    if sys.platform != "darwin":
        await process.wait()
        return
    if shutil.which("ps") is None:
        raise SourceImportError("PDF_MEMORY_GUARD", "PDF RSS watchdog is unavailable")
    while process.returncode is None:
        check = await asyncio.create_subprocess_exec("ps", "-o", "rss=", "-p", str(process.pid),
                                                     stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        try:
            result, _ = await check.communicate()
        finally:
            if check.returncode is None:
                check.kill()
                await check.wait()
        if check.returncode != 0 and process.returncode is None:
            raise SourceImportError("PDF_MEMORY_GUARD", "PDF RSS watchdog could not inspect the child")
        if result.strip() and int(result.strip()) > limit_mb * 1024:
            raise SourceImportError("PDF_MEMORY_LIMIT", "PDF exceeded its RSS memory limit")
        await asyncio.sleep(0.02)


async def parse_pdf(content: bytes, *, max_pages: int, max_chars: int, memory_mb: int,
                    timeout_s: float, max_bytes: int) -> tuple[str, list[SourcePassage]]:
    process = await asyncio.create_subprocess_exec(
        sys.executable, str(Path(__file__).with_name("pdf_worker.py")), str(max_pages), str(max_chars), str(memory_mb),
        str(max_bytes), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    communication = asyncio.create_task(process.communicate(content))
    watchdog = asyncio.create_task(_watch_memory(process, memory_mb))
    try:
        async with asyncio.timeout(timeout_s):
            done, _ = await asyncio.wait((communication, watchdog), return_when=asyncio.FIRST_COMPLETED)
            if watchdog in done:
                await watchdog
            stdout, _ = await communication
        if process.returncode != 0:
            raise SourceImportError("PDF_MEMORY_LIMIT", "PDF parser was terminated by its resource guard")
        data = json.loads(stdout)
        if "error" in data:
            raise SourceImportError(data["error"], data["message"])
        return data["title"], [SourcePassage.model_validate(value) for value in data["passages"]]
    except TimeoutError:
        raise SourceImportError("PDF_TIMEOUT", "PDF parser exceeded its deadline") from None
    finally:
        if process.returncode is None:
            process.kill()
        communication.cancel()
        watchdog.cancel()
        await asyncio.gather(communication, watchdog, return_exceptions=True)
        await process.wait()


def decode_text(content: bytes, max_chars: int) -> str:
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        raise SourceImportError("INVALID_UTF8", "Source must contain valid UTF-8") from None
    if not text.strip() or "\x00" in text or "\ufffd" in text:
        raise SourceImportError("EMPTY_SOURCE", "Source is empty or unreadable")
    if len(text) > max_chars:
        raise SourceImportError("EXTRACTED_TEXT_LIMIT", "Source text exceeds the character limit")
    return text


def parse_html(content: bytes, url: str, max_chars: int) -> tuple[str, list[SourcePassage]]:
    result = trafilatura.extract(content, url=url, output_format="json", with_metadata=True,
                                 include_comments=False, include_tables=True)
    if result is None:
        raise SourceImportError("EMPTY_HTML", "HTML contains no extractable main content")
    data = json.loads(result)
    text = data.get("text")
    if not isinstance(text, str) or not text.strip():
        raise SourceImportError("EMPTY_HTML", "HTML contains no extractable main content")
    if len(text) > max_chars:
        raise SourceImportError("EXTRACTED_TEXT_LIMIT", "HTML extracted text exceeds the character limit")
    return (data.get("title") or "")[:300], [SourcePassage(original_text=text)]

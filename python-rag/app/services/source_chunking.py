import asyncio
import hashlib
import json
import re
import sys
from bisect import bisect_right
from pathlib import Path

import tiktoken

from app.models.sources import SourceChunk, SourceDocument, SourceImportError, SourcePassage


class SourceChunker:
    def __init__(self, *, model: str, max_tokens: int, overlap_tokens: int):
        if max_tokens < 1 or overlap_tokens < 0 or overlap_tokens >= max_tokens:
            raise SourceImportError("CHUNK_CONFIG", "Invalid chunk token budget or overlap")
        try:
            self._encoding = tiktoken.encoding_for_model(model)
        except KeyError:
            raise SourceImportError("CHUNK_CONFIG", "Embedding model has no known tokenizer") from None
        self._max_tokens = max_tokens
        self._overlap = overlap_tokens
        self._model = model
        self._window_chars = max_tokens * max(map(len, self._encoding.token_byte_values()))
        parameters = {"version": "source-chunks-v2", "encoding": self._encoding.name,
                      "model": model, "max_tokens": max_tokens, "overlap_tokens": overlap_tokens,
                      "embedding_prefix": "title-section-v1"}
        self.version = hashlib.sha256(json.dumps(parameters, sort_keys=True).encode()).hexdigest()

    def tokens(self, text: str) -> int:
        return len(self._encoding.encode(text, disallowed_special=()))

    def _sections(self, passage: SourcePassage) -> list[SourcePassage]:
        headers = list(re.finditer(r"(?m)^(#{1,6})[ \t]+(.+?)[ \t]*$", passage.original_text))
        if not headers:
            return [passage]
        sections = []
        stack: list[tuple[int, str]] = []
        start = 0
        section = None
        for header in headers:
            if header.start() > start and passage.original_text[start:header.start()].strip():
                sections.append(SourcePassage(original_text=passage.original_text[start:header.start()],
                                              page=passage.page, section_path=section))
            level = len(header.group(1))
            stack = [(depth, title) for depth, title in stack if depth < level] + [(level, header.group(2))]
            section = " > ".join(title for _, title in stack)
            start = header.start()
        sections.append(SourcePassage(original_text=passage.original_text[start:], page=passage.page, section_path=section))
        return sections

    def _split(self, text: str, prefix: str):
        if len(prefix) > self._window_chars or self.tokens(prefix) >= self._max_tokens:
            raise SourceImportError("CHUNK_HEADER_LIMIT", "Source title/section exceeds the token budget")
        start = 0
        covered = 0
        # Paragraph boundaries also keep a fitting contiguous list/table together.
        blocks = [match.end() for match in re.finditer(r"\n[ \t]*\n", text)] + [len(text)]
        while start < len(text):
            next_boundary = blocks[bisect_right(blocks, covered)]
            if (start < covered
                    and next_boundary - start <= self._window_chars
                    and self.tokens(prefix + text[covered:next_boundary]) <= self._max_tokens
                    and self.tokens(prefix + text[start:next_boundary]) > self._max_tokens):
                start = covered
            # Each token has a finite byte length, so no fitting input can exceed this character window.
            low, high = start + 1, min(start + self._window_chars, len(text))
            end = start
            while low <= high:
                candidate = (low + high) // 2
                if self.tokens(prefix + text[start:candidate]) <= self._max_tokens:
                    end, low = candidate, candidate + 1
                else:
                    high = candidate - 1
            if end <= covered and start < covered:
                start = covered
                continue
            if end == start:
                raise SourceImportError("CHUNK_TOKEN_LIMIT", "Source character cannot fit the embedding token budget")
            boundary_index = bisect_right(blocks, end) - 1
            if boundary_index >= 0 and blocks[boundary_index] > covered:
                end = blocks[boundary_index]
            elif end < len(text):
                newline = text.rfind("\n", start + 1, end + 1)
                if newline > max(start, covered):
                    end = newline + 1
            while end > start and self.tokens(prefix + text[start:end]) > self._max_tokens:
                end -= 1
            covered = end
            piece = text[start:end]
            if piece.strip():
                yield piece
            if end == len(text):
                break
            next_start = end
            if self._overlap:
                low, high = start + 1, end
                while low <= high:
                    candidate = (low + high) // 2
                    if self.tokens(text[candidate:end]) <= self._overlap:
                        next_start, high = candidate, candidate - 1
                    else:
                        low = candidate + 1
            start = max(start + 1, next_start)

    def chunk(self, source: SourceDocument, *, max_chunks: int = 10000) -> list[SourceChunk]:
        if max_chunks < 1:
            raise SourceImportError("CHUNK_COUNT_LIMIT", "Import exceeds the chunk count limit")
        chunks = []
        for passage in source.passages:
            sections = self._sections(passage) if source.kind == "markdown" else [passage]
            for section in sections:
                prefix = source.title + "\n" + (section.section_path or "") + "\n\n"
                for text in self._split(section.original_text, prefix):
                    if len(chunks) >= max_chunks:
                        raise SourceImportError("CHUNK_COUNT_LIMIT", "Import exceeds the chunk count limit")
                    identity = f"{source.source_id}:{source.source_version}:{self.version}:{len(chunks)}:{text}"
                    chunks.append(SourceChunk(
                        chunk_id="chunk-" + hashlib.sha256(identity.encode()).hexdigest(),
                        source_id=source.source_id, source_version=source.source_version, source_file=source.source_file,
                        source_address=source.address, source_kind=source.kind, title=source.title,
                        section_path=section.section_path, page=section.page, url=source.url, chunk_index=len(chunks),
                        original_text=text, embedding_text=prefix + text, token_count=self.tokens(prefix + text),
                    ))
        return chunks

    async def chunk_async(self, source: SourceDocument, *, max_chunks: int, timeout_s: float) -> list[SourceChunk]:
        payload = {"source": source.model_dump(), "model": self._model, "max_tokens": self._max_tokens,
                   "overlap_tokens": self._overlap, "max_chunks": max_chunks}
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "app.services.source_chunking", cwd=Path(__file__).resolve().parents[2],
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            async with asyncio.timeout(timeout_s):
                stdout, _ = await process.communicate(json.dumps(payload).encode())
            if process.returncode != 0:
                raise SourceImportError("CHUNK_PROCESSING_ERROR", "Chunk processing child failed")
            data = json.loads(stdout)
            if "error" in data:
                raise SourceImportError(data["error"], data["message"])
            return [SourceChunk.model_validate(value) for value in data["chunks"]]
        except TimeoutError:
            raise SourceImportError("CHUNK_TIMEOUT", "Chunk processing exceeded its deadline") from None
        finally:
            if process.returncode is None:
                process.kill()
            await process.wait()


def main():
    payload = json.load(sys.stdin)
    try:
        chunker = SourceChunker(model=payload["model"], max_tokens=payload["max_tokens"],
                               overlap_tokens=payload["overlap_tokens"])
        chunks = chunker.chunk(SourceDocument.model_validate(payload["source"]), max_chunks=payload["max_chunks"])
        print(json.dumps({"chunks": [chunk.model_dump() for chunk in chunks]}))
    except SourceImportError as error:
        print(json.dumps({"error": error.code, "message": str(error)}))


if __name__ == "__main__":
    main()

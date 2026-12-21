import hashlib
import os
import re
import stat
from pathlib import Path

from pydantic import ValidationError

from app.config import settings
from app.models.sources import PreparedImport, SourceDocument, SourceImportError, SourceManifest, SourcePassage
from app.services.safe_url import fetch_url, validate_url
from app.services.source_chunking import SourceChunker
from app.services.source_parsers import decode_text, parse_html, parse_pdf
from app.validators import load_enabled_tenant

PARSER_VERSION = "source-parsers-v1:pypdf-6.19.0:trafilatura-2.3.0"


def read_file(path: Path, max_bytes: int) -> bytes:
    descriptor = None
    directory = None
    try:
        parts = path.absolute().parts
        directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_NONBLOCK
        directory = os.open(parts[0], directory_flags)
        for part in parts[1:-1]:
            child = os.open(part, directory_flags, dir_fd=directory)
            os.close(directory)
            directory = child
        descriptor = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise SourceImportError("SOURCE_READ_ERROR", "Source must be a regular file")
        if info.st_size > max_bytes:
            raise SourceImportError("FILE_SIZE_LIMIT", "Source file exceeds the byte limit")
        content = bytearray()
        while len(content) <= max_bytes:
            part = os.read(descriptor, min(65536, max_bytes + 1 - len(content)))
            if not part:
                break
            content.extend(part)
    except OSError:
        raise SourceImportError("SOURCE_READ_ERROR", "Source file could not be read") from None
    finally:
        if descriptor is not None:
            os.close(descriptor)
        if directory is not None:
            os.close(directory)
    if len(content) > max_bytes:
        raise SourceImportError("FILE_SIZE_LIMIT", "Source file exceeds the byte limit")
    if not content:
        raise SourceImportError("EMPTY_SOURCE", "Source file is empty")
    return bytes(content)


async def prepare_sources(tenant_id: str, *, source_root: Path, data_dir: Path, chunker: SourceChunker,
                          fetcher=None) -> PreparedImport:
    load_enabled_tenant(tenant_id, str(data_dir))
    tenant_dir = (source_root / tenant_id).resolve()
    try:
        tenant_dir.relative_to(source_root.resolve())
    except ValueError:
        raise SourceImportError("SOURCE_PATH", "Tenant source directory escapes the configured root") from None
    manifest_path = (tenant_dir / "sources.json").resolve()
    try:
        manifest_path.relative_to(tenant_dir)
    except ValueError:
        raise SourceImportError("SOURCE_PATH", "Source manifest escapes the tenant directory") from None
    content = read_file(manifest_path, settings.max_file_bytes)
    try:
        manifest = SourceManifest.model_validate_json(content)
    except (ValidationError, ValueError):
        raise SourceImportError("SOURCE_MANIFEST", "Invalid sources.json manifest") from None
    if not manifest.sources:
        raise SourceImportError("EMPTY_IMPORT", "Source manifest must not be empty")
    if len(manifest.sources) > settings.max_sources:
        raise SourceImportError("SOURCE_COUNT_LIMIT", "Source manifest exceeds the source count limit")
    identities = set()
    sources, chunks = [], []
    fetcher = fetcher or fetch_url
    for spec in manifest.sources:
        if spec.kind == "url":
            identity = validate_url(spec.url)
            address, raw = await fetcher(identity, max_bytes=settings.max_html_bytes, timeout_s=settings.url_timeout_s)
            title, passages = parse_html(raw, address, settings.max_extracted_chars)
            source_file, url = None, address
        else:
            relative = Path(spec.path)
            if relative.is_absolute() or ".." in relative.parts or "\\" in spec.path:
                raise SourceImportError("SOURCE_PATH", "Source path must remain relative to the tenant directory")
            path = (tenant_dir / relative).resolve()
            try:
                path.relative_to(tenant_dir)
            except ValueError:
                raise SourceImportError("SOURCE_PATH", "Source path escapes the tenant directory") from None
            suffix = {"markdown": ".md", "text": ".txt", "pdf": ".pdf"}[spec.kind]
            if path.suffix.lower() != suffix:
                raise SourceImportError("SOURCE_KIND", "Source file suffix does not match its declared kind")
            raw = read_file(path, settings.max_file_bytes)
            identity, address, source_file, url = relative.as_posix(), relative.as_posix(), path.name, None
            if spec.kind == "pdf":
                title, passages = await parse_pdf(raw, max_pages=settings.max_pdf_pages,
                                                  max_chars=settings.max_extracted_chars, memory_mb=settings.pdf_memory_mb,
                                                  timeout_s=settings.pdf_timeout_s, max_bytes=settings.max_file_bytes)
            else:
                text = decode_text(raw, settings.max_extracted_chars)
                passages = [SourcePassage(original_text=text)]
                heading = re.search(r"(?m)^#[ \t]+(.+)$", text) if spec.kind == "markdown" else None
                title = heading.group(1).strip() if heading else path.stem
        key = f"{tenant_id}:{spec.kind}:{identity}"
        if key in identities:
            raise SourceImportError("DUPLICATE_SOURCE", "Manifest contains the same source more than once")
        identities.add(key)
        digest = hashlib.sha256(raw).hexdigest()
        source = SourceDocument(
            source_id="source-" + hashlib.sha256(key.encode()).hexdigest(), source_version=digest,
            content_hash=digest, kind=spec.kind, title=spec.title or title or address,
            address=address, source_file=source_file, url=url, passages=passages,
        )
        pieces = await chunker.chunk_async(source, max_chunks=settings.max_chunks - len(chunks),
                                           timeout_s=settings.query_timeout_s)
        if not pieces:
            raise SourceImportError("EMPTY_IMPORT", "Source produced no usable chunks")
        sources.append(source)
        chunks.extend(pieces)
    return PreparedImport(tenant_id=tenant_id, sources=sources, chunks=chunks,
                          parser_version=PARSER_VERSION, chunking_version=chunker.version)

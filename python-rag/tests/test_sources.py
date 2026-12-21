import asyncio
import gzip
import io
import json
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from pypdf import PdfReader, PdfWriter

from app.config import settings
from app.models.sources import SourceDocument, SourceImportError, SourcePassage
from app.services.ingestion import IngestionService
from app.services.safe_url import fetch_url, validate_url
from app.services.source_chunking import SourceChunker
from app.services.source_import import prepare_sources
from app.services.source_parsers import decode_text, parse_html, parse_pdf

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
PDF = (EXAMPLES / "demo/zaruka.pdf").read_bytes()
HTML = (EXAMPLES / "fixtures/article.html").read_bytes()


def chunker(size=120, overlap=10):
    return SourceChunker(model="text-embedding-3-small", max_tokens=size, overlap_tokens=overlap)


@pytest.mark.asyncio
async def test_two_public_corpora_import_offline_with_stable_full_provenance(isolated_contract):
    (isolated_contract / "atelier.json").write_text('{"id":"atelier","enabled":true}')
    one = await prepare_sources("demo", source_root=EXAMPLES, data_dir=isolated_contract, chunker=chunker())
    again = await prepare_sources("demo", source_root=EXAMPLES, data_dir=isolated_contract, chunker=chunker())
    two = await prepare_sources("atelier", source_root=EXAMPLES, data_dir=isolated_contract, chunker=chunker())
    assert [chunk.chunk_id for chunk in one.chunks] == [chunk.chunk_id for chunk in again.chunks]
    assert not {chunk.source_id for chunk in one.chunks} & {chunk.source_id for chunk in two.chunks}
    assert {chunk.page for chunk in one.chunks if chunk.source_kind == "pdf"} == {1, 2}
    for chunk in one.chunks + two.chunks:
        assert chunker().tokens(chunk.embedding_text) == chunk.token_count <= 120
        source = next(source for source in one.sources + two.sources if source.source_id == chunk.source_id)
        assert chunk.original_text in "\n".join(passage.original_text for passage in source.passages)
        assert chunk.source_version == source.content_hash
        assert chunk.embedding_text != chunk.original_text


def test_markdown_small_lists_tables_and_unicode_original_text_survive():
    table = "| Kurz | Cena |\n| --- | --- |\n| Řetěz | 290 Kč |\n"
    listing = "- Přineste kolo.\n- Zkontrolujte brzdy.\n"
    text = "# Dílna\n\n" + "Úvodní informace. " * 20 + "\n\n" + table + "\n" + listing
    source = SourceDocument(source_id="source", source_version="v1", content_hash="hash", kind="markdown", title="Dílna",
                            address="dilna.md", source_file="dilna.md", url=None,
                            passages=[SourcePassage(original_text=text)])
    splitter = chunker(80, 10)
    chunks = splitter.chunk(source)
    assert any(table.strip() in chunk.original_text for chunk in chunks)
    assert any(listing.strip() in chunk.original_text for chunk in chunks)
    assert all(chunk.original_text in text and "\ufffd" not in chunk.original_text for chunk in chunks)
    assert all(chunk.section_path == "Dílna" and chunk.token_count <= 80 for chunk in chunks)
    changed = source.model_copy(update={"source_version": "v2"})
    assert chunks[0].chunk_id != splitter.chunk(changed)[0].chunk_id
    assert splitter.version != chunker(90, 10).version


@pytest.mark.parametrize("content,code", [(b"", "EMPTY_SOURCE"), (b"\xff", "INVALID_UTF8"),
                                         (b"one\x00two", "EMPTY_SOURCE"), (b"long text", "EXTRACTED_TEXT_LIMIT")])
def test_text_inputs_fail_explicitly(content, code):
    with pytest.raises(SourceImportError) as error:
        decode_text(content, 4)
    assert error.value.code == code


@pytest.mark.asyncio
async def test_pdf_child_guard_parses_pages_and_rejects_input_failures(tmp_path):
    limits = {"max_pages": 100, "max_chars": 20000, "memory_mb": 256, "timeout_s": 5, "max_bytes": 200000}
    title, passages = await parse_pdf(PDF, **limits)
    assert title == "Zaruka a servis" and [passage.page for passage in passages] == [1, 2]
    assert "24 mesicu" in passages[0].original_text
    for content, changes, code in [(b"not a PDF", {}, "PDF_CORRUPT"), (PDF, {"max_pages": 1}, "PDF_PAGE_LIMIT"),
                                   (PDF, {"max_chars": 5}, "EXTRACTED_TEXT_LIMIT"), (PDF, {"timeout_s": 0.001}, "PDF_TIMEOUT")]:
        with pytest.raises(SourceImportError) as error:
            await parse_pdf(content, **{**limits, **changes})
        assert error.value.code == code
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    blank = tmp_path / "blank.pdf"
    writer.write(blank)
    with pytest.raises(SourceImportError) as error:
        await parse_pdf(blank.read_bytes(), **limits)
    assert error.value.code == "PDF_NO_TEXT"
    writer = PdfWriter()
    writer.append(PdfReader(io.BytesIO(PDF)))
    writer.encrypt("operator-password-fixture")
    encrypted = tmp_path / "encrypted.pdf"
    writer.write(encrypted)
    with pytest.raises(SourceImportError) as error:
        await parse_pdf(encrypted.read_bytes(), **limits)
    assert error.value.code == "PDF_ENCRYPTED"


@pytest.mark.asyncio
async def test_pdf_memory_supervisor_terminates_child_without_harming_parent():
    with pytest.raises(SourceImportError) as error:
        await parse_pdf(PDF, max_pages=100, max_chars=20000, memory_mb=1, timeout_s=5, max_bytes=200000)
    assert error.value.code == "PDF_MEMORY_LIMIT"
    _, pages = await parse_pdf(PDF, max_pages=100, max_chars=20000, memory_mb=256, timeout_s=5, max_bytes=200000)
    assert len(pages) == 2


@pytest.mark.asyncio
async def test_invalid_import_has_no_embedding_or_index_side_effects(tmp_path, isolated_contract, monkeypatch):
    root = tmp_path / "sources"
    tenant = root / "demo"
    tenant.mkdir(parents=True)
    (tenant / "sources.json").write_text(json.dumps({"schema_version": 1, "sources": [
        {"kind": "text", "path": "valid.txt"}, {"kind": "text", "path": "invalid.txt"}]}))
    (tenant / "valid.txt").write_text("Platná první pasáž.")
    (tenant / "invalid.txt").write_bytes(b"\xff")
    index = Mock(delete=AsyncMock(), upsert=AsyncMock())
    embeddings = Mock(aembed_documents=AsyncMock())
    service = IngestionService(index, embeddings, str(isolated_contract), 100, 10, str(root))
    with pytest.raises(SourceImportError) as error:
        await service.index("demo")
    assert error.value.code == "INVALID_UTF8"
    index.delete.assert_not_called()
    index.upsert.assert_not_called()
    embeddings.aembed_documents.assert_not_called()
    monkeypatch.setattr(settings, "max_sources", 1)
    with pytest.raises(SourceImportError) as error:
        await service.prepare("demo")
    assert error.value.code == "SOURCE_COUNT_LIMIT"


@pytest.mark.asyncio
async def test_url_manifest_and_ingestion_keep_original_citations_separate(tmp_path, isolated_contract, monkeypatch):
    tenant = tmp_path / "demo"
    tenant.mkdir()
    (tenant / "sources.json").write_text(json.dumps({"schema_version": 1, "sources": [
        {"kind": "url", "url": "https://public.example/article"}]}))
    fetcher = AsyncMock(return_value=("https://final.example/article", HTML))
    prepared = await prepare_sources("demo", source_root=tmp_path, data_dir=isolated_contract,
                                     chunker=chunker(), fetcher=fetcher)
    source = prepared.sources[0]
    assert source.kind == "url" and source.url == source.address == "https://final.example/article"
    assert source.title == "Pravidla výdejního místa" and source.source_file is None
    assert all(chunk.url == source.url and chunk.source_id == source.source_id for chunk in prepared.chunks)
    embeddings = Mock(aembed_documents=AsyncMock(return_value=[[0.1] for _ in prepared.chunks]))
    from generation_fixtures import MemoryIndex
    monkeypatch.setattr(settings, "embedding_dimensions", 1)
    index = MemoryIndex(dimensions=1)
    service = IngestionService(index, embeddings, str(isolated_contract), 120, 10, str(tmp_path))
    service.prepare = AsyncMock(return_value=prepared)
    result = await service.index("demo")
    assert embeddings.aembed_documents.call_args.args[0] == [chunk.embedding_text for chunk in prepared.chunks]
    namespace = service.store.require_active("demo").manifest.namespace
    assert namespace.startswith("rag-demo:demo:") and result["status"] == "READY"
    vectors = list(index.vectors[namespace].values())
    for vector, chunk in zip(vectors, prepared.chunks, strict=True):
        assert vector["id"] == chunk.chunk_id
        assert vector["metadata"]["text"] == vector["metadata"]["snippet"] == chunk.original_text
        assert vector["metadata"]["source_version"] == source.content_hash
        assert "embedding_text" not in vector["metadata"]


@pytest.mark.asyncio
async def test_file_path_size_and_chunk_limits_are_enforced(tmp_path, isolated_contract, monkeypatch):
    root = tmp_path / "corpus"
    tenant = root / "demo"
    tenant.mkdir(parents=True)
    manifest = tenant / "sources.json"
    manifest.write_text('{"schema_version":1,"sources":[{"kind":"text","path":"../outside.txt"}]}')
    service = IngestionService(Mock(), Mock(), str(isolated_contract), 50, 5, str(root))
    with pytest.raises(SourceImportError) as error:
        await service.prepare("demo")
    assert error.value.code == "SOURCE_PATH"
    manifest.write_text('{"schema_version":1,"sources":[{"kind":"text","path":"text.txt"}]}')
    (tenant / "text.txt").write_text("Testovací věta. " * 200)
    monkeypatch.setattr(settings, "max_chunks", 1)
    with pytest.raises(SourceImportError) as error:
        await service.prepare("demo")
    assert error.value.code == "CHUNK_COUNT_LIMIT"
    monkeypatch.setattr(settings, "max_file_bytes", 100)
    with pytest.raises(SourceImportError) as error:
        await service.prepare("demo")
    assert error.value.code == "FILE_SIZE_LIMIT"


@pytest.mark.asyncio
async def test_html_fetch_pins_ip_preserves_tls_hostname_and_validates_redirects():
    seen, resolved = [], []

    async def resolve(host):
        resolved.append(host)
        return ["93.184.216.34"]

    async def transport(request):
        seen.append(request)
        if request.url.path == "/first":
            return httpx.Response(302, headers={"Location": "https://final.example/article"})
        return httpx.Response(200, headers={"Content-Type": "text/html", "Content-Encoding": "gzip"},
                              stream=httpx.ByteStream(gzip.compress(HTML)))

    url, content = await fetch_url("https://initial.example/first", max_bytes=20000, timeout_s=2,
                                   resolver=resolve, transport=httpx.MockTransport(transport))
    assert url == "https://final.example/article" and content == HTML
    assert resolved == ["initial.example", "final.example"]
    assert all(str(request.url.host) == "93.184.216.34" for request in seen)
    assert seen[0].headers["Host"] == seen[0].extensions["sni_hostname"] == "initial.example"
    assert seen[1].headers["Host"] == seen[1].extensions["sni_hostname"] == "final.example"
    title, passages = parse_html(content, url, 20000)
    assert title == "Pravidla výdejního místa" and "sedmi kalendářních dnů" in passages[0].original_text


@pytest.mark.parametrize("url", ["http://example.com", "https://user:pass@example.com", "https://example.com:8443",
                                "https://localhost", "https://127.0.0.1", "https://169.254.169.254/metadata",
                                "https://[::1]", "https://[fe80::1]", "https://[::ffff:127.0.0.1]", "https://10.0.0.1"])
def test_unsafe_url_literals_rejected(url):
    with pytest.raises(SourceImportError):
        validate_url(url)


@pytest.mark.asyncio
async def test_dns_rebinding_private_redirect_and_decompressed_limits_never_reach_private_socket():
    calls = []

    async def mixed_dns(_host):
        return ["93.184.216.34", "127.0.0.1"]

    async def capture(request):
        calls.append(request)
        return httpx.Response(302, headers={"Location": "https://169.254.169.254/latest"})

    async def public_dns(_host):
        return ["93.184.216.34"]

    with pytest.raises(SourceImportError) as error:
        await fetch_url("https://public.example", max_bytes=100, timeout_s=1,
                        resolver=mixed_dns, transport=httpx.MockTransport(capture))
    assert error.value.code == "UNSAFE_URL" and calls == []
    with pytest.raises(SourceImportError) as error:
        await fetch_url("https://public.example", max_bytes=100, timeout_s=1,
                        resolver=public_dns, transport=httpx.MockTransport(capture))
    assert error.value.code == "UNSAFE_URL" and len(calls) == 1
    async def oversized(_request):
        return httpx.Response(200, headers={"Content-Type": "text/html", "Content-Encoding": "gzip"},
                              stream=httpx.ByteStream(gzip.compress(b"x" * 1000000)))
    with pytest.raises(SourceImportError) as error:
        await fetch_url("https://public.example", max_bytes=100, timeout_s=1,
                        resolver=public_dns, transport=httpx.MockTransport(oversized))
    assert error.value.code == "HTML_SIZE_LIMIT"


@pytest.mark.asyncio
async def test_url_whole_body_deadline_cancels_stream():
    closed = asyncio.Event()

    class SlowBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            while True:
                yield b"x"
                await asyncio.sleep(0.005)

        async def aclose(self):
            closed.set()

    async def dns(_host):
        return ["93.184.216.34"]

    async def transport(_request):
        return httpx.Response(200, headers={"Content-Type": "text/html"}, stream=SlowBody())
    with pytest.raises(SourceImportError) as error:
        await fetch_url("https://public.example", max_bytes=100000, timeout_s=0.03,
                        resolver=dns, transport=httpx.MockTransport(transport))
    assert error.value.code == "URL_TIMEOUT" and closed.is_set()

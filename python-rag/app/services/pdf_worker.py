import io
import json
import resource
import sys


def main():
    pages_limit, chars_limit, memory_mb, bytes_limit = map(int, sys.argv[1:])
    if sys.platform.startswith("linux"):
        limit = memory_mb * 1024 * 1024
        try:
            resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        except (ValueError, OSError):
            print(json.dumps({"error": "PDF_MEMORY_GUARD", "message": "PDF hard memory cap is unavailable"}))
            return
    elif sys.platform != "darwin":
        print(json.dumps({"error": "PDF_MEMORY_GUARD", "message": "PDF memory guard is unsupported on this platform"}))
        return
    from pypdf import Configuration, PdfReader, apply_configuration
    from pypdf.errors import LimitReachedError
    apply_configuration(Configuration(
        maximum_declared_stream_length=bytes_limit,
        array_based_stream_maximum_output_length=bytes_limit,
        zlib_maximum_output_length=bytes_limit,
        lzw_maximum_output_length=bytes_limit,
        run_length_maximum_output_length=bytes_limit,
        image_maximum_buffer_size=bytes_limit,
        page_tree_maximum_entries=max(pages_limit * 10, 100),
        jbig2dec_binary=None,
    ))
    try:
        reader = PdfReader(io.BytesIO(sys.stdin.buffer.read(bytes_limit + 1)), strict=True)
        if reader.is_encrypted:
            print(json.dumps({"error": "PDF_ENCRYPTED", "message": "Encrypted PDF is unsupported"}))
            return
        if not reader.pages or len(reader.pages) > pages_limit:
            print(json.dumps({"error": "PDF_PAGE_LIMIT", "message": "PDF exceeds the page limit or has no pages"}))
            return
        passages = []
        count = 0
        for page_number, page in enumerate(reader.pages, 1):
            text = page.extract_text()
            if not text or not text.strip() or not any(char.isalnum() for char in text) or "\ufffd" in text or "\x00" in text:
                print(json.dumps({"error": "PDF_NO_TEXT", "message": "PDF contains a scanned, empty or unreadable page"}))
                return
            count += len(text)
            if count > chars_limit:
                print(json.dumps({"error": "EXTRACTED_TEXT_LIMIT", "message": "PDF extracted text exceeds the limit"}))
                return
            passages.append({"original_text": text, "page": page_number, "section_path": None})
        title = str(reader.metadata.title or "") if reader.metadata else ""
        print(json.dumps({"title": title[:300], "passages": passages}))
    except LimitReachedError:
        print(json.dumps({"error": "PDF_RESOURCE_LIMIT", "message": "PDF content exceeds a parser resource limit"}))
    except MemoryError:
        print(json.dumps({"error": "PDF_MEMORY_LIMIT", "message": "PDF exceeded its memory cap"}))
    except Exception:
        print(json.dumps({"error": "PDF_CORRUPT", "message": "PDF cannot be parsed safely"}))


if __name__ == "__main__":
    main()

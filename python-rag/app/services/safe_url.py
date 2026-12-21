import asyncio
import ipaddress
import json
import sys
import zlib
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

from app.models.sources import SourceImportError


def public_ip(value: str) -> str:
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        raise SourceImportError("UNSAFE_URL", "DNS returned an invalid IP address") from None
    if not address.is_global or address.is_multicast or address.is_reserved or "%" in value:
        raise SourceImportError("UNSAFE_URL", "URL address is not public")
    return str(address)


def validate_url(value: str) -> str:
    try:
        parsed = urlsplit(value)
        port = parsed.port
        host = parsed.hostname
    except ValueError:
        raise SourceImportError("UNSAFE_URL", "Invalid URL") from None
    if parsed.scheme != "https" or not host or port not in (None, 443) or parsed.username or parsed.password:
        raise SourceImportError("UNSAFE_URL", "Only HTTPS URLs on port 443 without credentials are allowed")
    if any(ord(char) < 33 or ord(char) == 127 for char in value) or "\\" in value:
        raise SourceImportError("UNSAFE_URL", "URL contains invalid characters")
    host = host.rstrip(".").lower()
    if host == "localhost" or host.endswith(".localhost") or len(host) > 253:
        raise SourceImportError("UNSAFE_URL", "Local hostnames are forbidden")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        try:
            host = host.encode("idna").decode("ascii")
        except UnicodeError:
            raise SourceImportError("UNSAFE_URL", "Invalid URL hostname") from None
    else:
        host = public_ip(str(literal))
    authority = f"[{host}]" if ":" in host else host
    return urlunsplit(("https", authority, parsed.path or "/", parsed.query, ""))


async def resolve_public(host: str) -> list[str]:
    try:
        return [public_ip(host)]
    except SourceImportError:
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            raise
    # A cancellable child avoids leaving a getaddrinfo executor thread after a DNS deadline.
    code = ("import json,socket,sys; print(json.dumps(list(dict.fromkeys("
            "x[4][0] for x in socket.getaddrinfo(sys.argv[1],443,type=socket.SOCK_STREAM)))))")
    process = await asyncio.create_subprocess_exec(sys.executable, "-c", code,
                                                 host, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        stdout, _ = await process.communicate()
        if process.returncode != 0:
            raise SourceImportError("URL_DNS_ERROR", "URL hostname could not be resolved")
        addresses = json.loads(stdout)
        if not addresses or len(addresses) > 100:
            raise SourceImportError("URL_DNS_ERROR", "Invalid DNS response")
        return [public_ip(value) for value in addresses]
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


async def fetch_url(url: str, *, max_bytes: int, timeout_s: float, resolver=None,
                    transport: httpx.AsyncBaseTransport | None = None) -> tuple[str, bytes]:
    resolver = resolver or resolve_public
    try:
        async with asyncio.timeout(timeout_s):
            async with httpx.AsyncClient(timeout=timeout_s, trust_env=False, follow_redirects=False,
                                         transport=transport) as client:
                for hop in range(6):
                    url = validate_url(url)
                    parsed = urlsplit(url)
                    host = parsed.hostname
                    addresses = await resolver(host)
                    if not addresses:
                        raise SourceImportError("URL_DNS_ERROR", "URL hostname has no addresses")
                    addresses = [public_ip(value) for value in addresses]
                    selected = addresses[0]
                    authority = f"[{selected}]" if ":" in selected else selected
                    pinned = urlunsplit(("https", authority, parsed.path, parsed.query, ""))
                    headers = {"Host": parsed.netloc, "Accept": "text/html", "Accept-Encoding": "gzip, deflate"}
                    async with client.stream("GET", pinned, headers=headers,
                                             extensions={"sni_hostname": host}) as response:
                        if response.status_code in (301, 302, 303, 307, 308):
                            location = response.headers.get("location")
                            if not location or hop == 5:
                                raise SourceImportError("URL_REDIRECT_ERROR", "Invalid or excessive redirects")
                            url = urljoin(url, location)
                            continue
                        response.raise_for_status()
                        content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
                        if content_type not in ("text/html", "application/xhtml+xml"):
                            raise SourceImportError("URL_CONTENT_TYPE", "URL must return HTML")
                        content = await _read_html(response, max_bytes)
                        if not content:
                            raise SourceImportError("EMPTY_SOURCE", "HTML response is empty")
                        return url, bytes(content)
    except (TimeoutError, httpx.TimeoutException):
        raise SourceImportError("URL_TIMEOUT", "URL fetch exceeded its deadline") from None
    except httpx.HTTPError:
        raise SourceImportError("URL_FETCH_ERROR", "URL fetch failed") from None
    raise SourceImportError("URL_REDIRECT_ERROR", "Too many redirects")


async def _read_html(response: httpx.Response, max_bytes: int) -> bytes:
    encoding = response.headers.get("content-encoding", "identity").strip().lower()
    if encoding not in ("identity", "gzip", "deflate"):
        raise SourceImportError("URL_CONTENT_ENCODING", "Unsupported HTML content encoding")
    decoder = zlib.decompressobj(31 if encoding == "gzip" else 15) if encoding != "identity" else None
    content = bytearray()
    wire_bytes = 0
    try:
        async for part in response.aiter_raw(chunk_size=16384):
            wire_bytes += len(part)
            if wire_bytes > max_bytes:
                raise SourceImportError("HTML_SIZE_LIMIT", "Encoded HTML exceeds the byte limit")
            # HTTPX's decoded iterator allocates an entire expanded chunk before yielding it.
            decoded = decoder.decompress(part, max_bytes + 1 - len(content)) if decoder else part
            content.extend(decoded)
            if len(content) > max_bytes or (decoder and decoder.unconsumed_tail):
                raise SourceImportError("HTML_SIZE_LIMIT", "Decompressed HTML exceeds the byte limit")
            if decoder and decoder.unused_data:
                raise SourceImportError("URL_CONTENT_ENCODING", "Trailing compressed HTML data is unsupported")
        if decoder and not decoder.eof:
            raise SourceImportError("URL_CONTENT_ENCODING", "Truncated compressed HTML response")
    except zlib.error:
        raise SourceImportError("URL_CONTENT_ENCODING", "Invalid compressed HTML response") from None
    return bytes(content)

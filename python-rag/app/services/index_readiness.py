import asyncio

from app.models.generations import GenerationConfig, GenerationError, GenerationSnapshot


def response_lsn(headers: dict[str, str], key: str) -> int:
    value = headers.get(key)
    if value is None or not value.isascii() or not value.isdigit():
        raise GenerationError("FRESHNESS_UNSUPPORTED", "Pinecone response lacks a valid namespace freshness LSN")
    return int(value)


async def verify_index(index, config: GenerationConfig) -> str:
    description = await index.describe(config.index_name)
    host = description.get("host", "")
    host = (host if "://" in host else f"https://{host}").rstrip("/")
    if (description.get("name") != config.index_name or description.get("dimension") != config.embedding_dimensions
            or description.get("metric") != config.metric or host != index.host
            or not description.get("status", {}).get("ready") or "serverless" not in description.get("spec", {})):
        raise GenerationError("INDEX_INCOMPATIBLE", "Use a ready, compatible dedicated serverless demo index")
    return host


async def verify_visibility(index, snapshot: GenerationSnapshot, *, timeout_s: float, poll_s: float) -> None:
    manifest = snapshot.manifest
    ids = [chunk.chunk_id for chunk in snapshot.prepared.chunks]

    async def complete() -> bool:
        stats = await index.stats()
        count = stats.get("namespaces", {}).get(manifest.namespace, {}).get("vectorCount", 0)
        if count != len(ids) or stats.get("dimension") != manifest.config.embedding_dimensions:
            return False
        for offset in range(0, len(ids), 100):
            batch = ids[offset:offset + 100]
            fetched = await index.fetch(ids=batch, namespace=manifest.namespace)
            if fetched.get("namespace") != manifest.namespace or set(fetched.get("vectors", {})) != set(batch):
                return False
            query = await index.query_visibility(vector=manifest.probe_vector, ids=batch, namespace=manifest.namespace)
            lsn = response_lsn(query.headers, "x-pinecone-max-indexed-lsn")
            if (lsn < manifest.last_write_lsn or query.body.get("namespace") != manifest.namespace
                    or {match.get("id") for match in query.body.get("matches", [])} != set(batch)):
                return False
        return True

    try:
        async with asyncio.timeout(timeout_s):
            while not await complete():
                await asyncio.sleep(poll_s)
    except TimeoutError:
        raise GenerationError("FRESHNESS_TIMEOUT", "New generation did not become completely queryable before deadline") from None

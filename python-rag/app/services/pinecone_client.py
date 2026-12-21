import asyncio
from dataclasses import dataclass
from urllib.parse import quote

import httpx


@dataclass(frozen=True)
class PineconeResponse:
    body: dict
    headers: dict[str, str]


async def request_response(method: str, url: str, *, api_key: str, timeout_s: float, payload: dict | None = None,
                           params: list[tuple[str, str]] | None = None) -> PineconeResponse:
    # httpx phase timeouts limit inactivity; this deadline also bounds a continually trickling body.
    async with asyncio.timeout(timeout_s):
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            async with client.stream(method, url, json=payload, params=params, headers={
                "Api-Key": api_key,
                "X-Pinecone-API-Version": "2025-10",
                "Content-Type": "application/json",
            }) as response:
                await response.aread()
                response.raise_for_status()
                return PineconeResponse(body=response.json(), headers=dict(response.headers))


async def request_json(method: str, url: str, *, api_key: str, timeout_s: float, payload: dict | None = None) -> dict:
    response = await request_response(method, url, api_key=api_key, timeout_s=timeout_s, payload=payload)
    return response.body


class PineconeIndex:
    def __init__(self, *, host: str, api_key: str, timeout_s: float):
        self._host = (host if "://" in host else f"https://{host}").rstrip("/")
        self._api_key = api_key
        self._timeout_s = timeout_s

    @property
    def host(self) -> str:
        return self._host

    async def query(self, *, vector: list[float], top_k: int, namespace: str, include_metadata: bool) -> dict:
        return await request_json("POST", f"{self._host}/query", api_key=self._api_key, timeout_s=self._timeout_s,
                                  payload={"vector": vector, "topK": top_k, "namespace": namespace,
                                           "includeMetadata": include_metadata})

    async def upsert(self, *, vectors: list[dict], namespace: str) -> PineconeResponse:
        return await request_response("POST", f"{self._host}/vectors/upsert", api_key=self._api_key,
                                      timeout_s=self._timeout_s, payload={"vectors": vectors, "namespace": namespace})

    async def query_visibility(self, *, vector: list[float], ids: list[str], namespace: str) -> PineconeResponse:
        return await request_response("POST", f"{self._host}/query", api_key=self._api_key, timeout_s=self._timeout_s,
                                      payload={"vector": vector, "topK": len(ids), "namespace": namespace,
                                               "includeMetadata": False, "filter": {"chunk_id": {"$in": ids}}})

    async def fetch(self, *, ids: list[str], namespace: str) -> dict:
        response = await request_response("GET", f"{self._host}/vectors/fetch", api_key=self._api_key,
                                          timeout_s=self._timeout_s,
                                          params=[("ids", value) for value in ids] + [("namespace", namespace)])
        return response.body

    async def stats(self) -> dict:
        return await request_json("POST", f"{self._host}/describe_index_stats", api_key=self._api_key,
                                  timeout_s=self._timeout_s, payload={})

    async def describe(self, index_name: str) -> dict:
        return await request_json("GET", f"https://api.pinecone.io/indexes/{quote(index_name, safe='')}",
                                  api_key=self._api_key, timeout_s=self._timeout_s)

    async def delete(self, *, delete_all: bool, namespace: str) -> dict:
        return await request_json("POST", f"{self._host}/vectors/delete", api_key=self._api_key, timeout_s=self._timeout_s,
                                  payload={"deleteAll": delete_all, "namespace": namespace})

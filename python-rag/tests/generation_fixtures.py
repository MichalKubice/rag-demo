from app.services.pinecone_client import PineconeResponse


class MemoryIndex:
    host = "https://offline-index.example"

    def __init__(self, dimensions=2):
        self.dimensions = dimensions
        self.vectors = {}
        self.lsn = 0
        self.visible_lsn = None
        self.missing_id = False
        self.fail_upsert = False
        self.fail_query = False
        self.write_calls = 0
        self.queries = []

    async def describe(self, name):
        return {"name": name, "dimension": self.dimensions, "metric": "cosine", "host": self.host,
                "status": {"ready": True}, "spec": {"serverless": {"cloud": "offline"}}}

    async def upsert(self, *, vectors, namespace):
        self.write_calls += 1
        if self.fail_upsert:
            raise RuntimeError("offline write failure")
        self.lsn += 1
        self.vectors.setdefault(namespace, {}).update({item["id"]: item for item in vectors})
        return PineconeResponse({"upsertedCount": len(vectors)}, {"x-pinecone-request-lsn": str(self.lsn)})

    async def stats(self):
        return {"dimension": self.dimensions,
                "namespaces": {key: {"vectorCount": len(value)} for key, value in self.vectors.items()}}

    async def fetch(self, *, ids, namespace):
        vectors = {key: self.vectors[namespace][key] for key in ids if key in self.vectors.get(namespace, {})}
        if self.missing_id and vectors:
            vectors.pop(next(iter(vectors)))
        return {"namespace": namespace, "vectors": vectors}

    async def query_visibility(self, *, vector, ids, namespace):
        matches = [{"id": key} for key in ids if key in self.vectors.get(namespace, {})]
        if self.fail_query:
            matches = []
        lsn = self.lsn if self.visible_lsn is None else self.visible_lsn
        return PineconeResponse({"namespace": namespace, "matches": matches}, {"x-pinecone-max-indexed-lsn": str(lsn)})

    async def query(self, *, namespace, **kwargs):
        self.queries.append(namespace)
        return {"matches": [{**value, "score": 0.9} for value in self.vectors.get(namespace, {}).values()]}

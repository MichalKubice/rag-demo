import asyncio
import re
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass

from rank_bm25 import BM25Okapi

from app.models.generations import GenerationSnapshot
from app.models.retrieval import RetrievalError


def lexical_tokens(text: str) -> list[str]:
    folded = "".join(char for char in unicodedata.normalize("NFKD", text.casefold())
                     if not unicodedata.combining(char))
    return re.findall(r"\w+(?:[-./]\w+)*", folded, flags=re.UNICODE)


@dataclass
class LexicalIndex:
    ids: list[str]
    terms: list[set[str]]
    scorer: BM25Okapi
    token_count: int
    char_count: int


class LexicalCache:
    def __init__(self, *, entries: int = 4, tokens: int = 200000, chars: int = 2000000):
        self._max_entries, self._max_tokens, self._max_chars = entries, tokens, chars
        self._indexes: OrderedDict[tuple[str, str, str], LexicalIndex] = OrderedDict()

    async def get(self, snapshot: GenerationSnapshot) -> LexicalIndex:
        manifest = snapshot.manifest
        key = (manifest.tenant_id, manifest.generation_id, manifest.snapshot_sha256)
        if key in self._indexes:
            self._indexes.move_to_end(key)
            return self._indexes[key]
        corpus, ids = [], []
        token_count = char_count = 0
        for position, chunk in enumerate(snapshot.prepared.chunks):
            char_count += len(chunk.embedding_text)
            if char_count > self._max_chars:
                raise RetrievalError("Lexical snapshot exceeds configured character budget")
            tokens = lexical_tokens(chunk.embedding_text)
            token_count += len(tokens)
            if token_count > self._max_tokens:
                raise RetrievalError("Lexical snapshot exceeds configured token budget")
            corpus.append(tokens)
            ids.append(chunk.chunk_id)
            if position % 128 == 0:
                await asyncio.sleep(0)
        if not token_count:
            raise RetrievalError("Lexical snapshot contains no searchable terms")
        index = LexicalIndex(ids, [set(tokens) for tokens in corpus], BM25Okapi(corpus), token_count, char_count)
        self._indexes[key] = index
        self._indexes.move_to_end(key)
        while (len(self._indexes) > self._max_entries
               or sum(item.token_count for item in self._indexes.values()) > self._max_tokens
               or sum(item.char_count for item in self._indexes.values()) > self._max_chars):
            self._indexes.popitem(last=False)
        return index

    async def search(self, question: str, snapshot: GenerationSnapshot, *, limit: int) -> list[str]:
        query = list(dict.fromkeys(lexical_tokens(question)))[:64]
        if not query:
            return []
        index = await self.get(snapshot)
        scores = index.scorer.get_scores(query)
        overlap = set(query)
        positions = [position for position, terms in enumerate(index.terms) if terms & overlap]
        positions.sort(key=lambda position: (-float(scores[position]), index.ids[position]))
        return [index.ids[position] for position in positions[:limit]]

import hashlib
import json
from pathlib import Path

from app.models.sources import PreparedImport
from evals.models import Dataset, EvaluationError, Evidence, FrozenCorpus, Mapping


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def corpus_version(root: Path) -> str:
    versions = {}
    for tenant in ("demo", "atelier"):
        manifest = root / tenant / "sources.json"
        versions[f"{tenant}/sources.json"] = digest(manifest.read_bytes())
        for source in json.loads(manifest.read_text(encoding="utf-8"))["sources"]:
            if source["kind"] == "url":
                raise EvaluationError("Frozen demo corpus must contain local authored sources only")
            path = root / tenant / source["path"]
            path.resolve().relative_to((root / tenant).resolve())
            versions[f"{tenant}/{source['path']}"] = digest(path.read_bytes())
    return digest(json.dumps(versions, sort_keys=True).encode())


def relevant_chunks(evidence: Evidence, prepared: PreparedImport) -> list[str]:
    sources = [source for source in prepared.sources if source.source_id == evidence.source_id]
    if len(sources) != 1 or sources[0].source_version != evidence.source_version:
        raise EvaluationError("Evidence source identity/version does not match the snapshot")
    source = sources[0]
    if source.source_file != evidence.source_file:
        raise EvaluationError("Evidence source file does not match")
    passages = [passage.original_text for passage in source.passages if passage.page == evidence.page
                and evidence.quote in passage.original_text]
    if len(passages) != 1 or passages[0].count(evidence.quote) != 1:
        raise EvaluationError("Evidence quote must identify one exact original passage")
    text = passages[0]
    start = text.index(evidence.quote)
    end = start + len(evidence.quote)
    covered, ids = [], []
    for chunk in prepared.chunks:
        if (chunk.source_id != evidence.source_id or chunk.source_version != evidence.source_version
                or chunk.page != evidence.page or chunk.section_path != evidence.section_path):
            continue
        offset = 0
        while (position := text.find(chunk.original_text, offset)) >= 0:
            left, right = max(start, position), min(end, position + len(chunk.original_text))
            if left < right:
                covered.append((left, right))
                ids.append(chunk.chunk_id)
            offset = position + 1
    cursor = start
    for left, right in sorted(covered):
        if left > cursor:
            break
        cursor = max(cursor, right)
    if cursor < end:
        raise EvaluationError("Evidence is not fully covered by matching section/page chunks")
    return list(dict.fromkeys(ids))


def build_mapping(dataset: Dataset, corpus: FrozenCorpus) -> Mapping:
    if dataset.corpus_version != corpus.corpus_version:
        raise EvaluationError("Dataset and frozen corpus versions differ")
    references = {}
    for case in dataset.cases:
        prepared = corpus.snapshots[case.tenant_id]
        if prepared.tenant_id != case.tenant_id:
            raise EvaluationError("Snapshot tenant does not match")
        ids = [chunk_id for evidence in case.evidence for chunk_id in relevant_chunks(evidence, prepared)]
        references[case.case_id] = list(dict.fromkeys(ids))
    return Mapping(schema_version=1, dataset_sha256=digest(dataset.model_dump_json().encode()),
                   corpus_sha256=digest(corpus.model_dump_json().encode()), relevant_chunks=references)


def validate_mapping(dataset: Dataset, corpus: FrozenCorpus, mapping: Mapping) -> None:
    if mapping != build_mapping(dataset, corpus):
        raise EvaluationError("Stored chunk mapping is stale; remap exact passages for this snapshot")

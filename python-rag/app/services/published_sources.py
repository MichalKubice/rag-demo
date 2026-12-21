from fastapi import HTTPException

from app.models.generations import GenerationSnapshot
from app.models.published_sources import (
    CitationPassage,
    PublishedPassage,
    PublishedSource,
    PublishedSourceDetail,
    PublishedSourceList,
)


def source_not_found():
    return HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Published source is unavailable"})


def source_summary(source):
    return PublishedSource(**source.model_dump(include={"source_id", "source_version", "kind", "title", "source_file", "url"}))


def published_list(snapshot: GenerationSnapshot) -> PublishedSourceList:
    return PublishedSourceList(tenant_id=snapshot.manifest.tenant_id, generation_id=snapshot.manifest.generation_id,
                               sources=[source_summary(source) for source in snapshot.prepared.sources])


def published_detail(snapshot: GenerationSnapshot, source_id: str, generation_id: str, source_version: str,
                     chunk_id: str | None) -> PublishedSourceDetail:
    if snapshot.manifest.generation_id != generation_id:
        raise source_not_found()
    source = next((source for source in snapshot.prepared.sources
                   if source.source_id == source_id and source.source_version == source_version), None)
    if source is None:
        raise source_not_found()
    citation = None
    if chunk_id is not None:
        chunk = next((chunk for chunk in snapshot.prepared.chunks if chunk.chunk_id == chunk_id
                      and chunk.source_id == source_id and chunk.source_version == source_version), None)
        if chunk is None:
            raise source_not_found()
        citation = CitationPassage(chunk_id=chunk.chunk_id, text=chunk.original_text,
                                   section_path=chunk.section_path, page=chunk.page)
    return PublishedSourceDetail(
        tenant_id=snapshot.manifest.tenant_id, generation_id=snapshot.manifest.generation_id, source=source_summary(source),
        passages=[PublishedPassage(text=passage.original_text, section_path=passage.section_path, page=passage.page)
                  for passage in source.passages], citation_passage=citation,
    )

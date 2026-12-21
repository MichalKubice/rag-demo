import { Router } from 'express';
import type { RagService } from '../types/rag.js';
import { demoTenantSchema, sourceIdSchema, sourceQuerySchema, type SourceSummary } from '../schemas/sources.schema.js';
import { AppError } from '../types/error.js';
import { formatZodErrors } from '../utils/validation.js';

function summary(source: SourceSummary) {
  return { sourceId: source.source_id, sourceVersion: source.source_version, kind: source.kind,
    title: source.title, sourceFile: source.source_file, url: source.url };
}

export function createSourcesRoute(service: RagService | undefined): Router {
  const router = Router();
  router.get('/sources/:tenantId', async (request, response, next) => {
    try {
      const tenantId = demoTenantSchema.parse(request.params.tenantId);
      if (Object.keys(request.query).length) {
        throw AppError.validationError('Source list does not accept query fields');
      }
      if (!service?.listSources) {
        throw AppError.serviceUnavailable('Published knowledge base is not ready');
      }
      const data = await service.listSources(tenantId, request.requestId);
      response.json({ tenantId: data.tenant_id, generationId: data.generation_id, sources: data.sources.map(summary) });
    } catch (error) {
      next(error);
    }
  });
  router.get('/sources/:tenantId/:sourceId', async (request, response, next) => {
    try {
      const tenantId = demoTenantSchema.parse(request.params.tenantId);
      const sourceId = sourceIdSchema.safeParse(request.params.sourceId);
      const query = sourceQuerySchema.safeParse(request.query);
      if (!query.success || !sourceId.success) {
        const failed = !query.success ? query.error : !sourceId.success ? sourceId.error : undefined;
        if (failed) {
          const { message, details } = formatZodErrors(failed);
          throw AppError.validationError(message, details);
        }
        throw AppError.validationError('Invalid source request');
      }
      if (!service?.getSource) {
        throw AppError.serviceUnavailable('Published knowledge base is not ready');
      }
      const data = await service.getSource(tenantId, sourceId.data, query.data, request.requestId);
      const passage = (value: { text: string; section_path: string | null; page: number | null }) => ({
        text: value.text, sectionPath: value.section_path, page: value.page,
      });
      response.json({ tenantId: data.tenant_id, generationId: data.generation_id, source: summary(data.source),
        passages: data.passages.map(passage), citationPassage: data.citation_passage ? {
          ...passage(data.citation_passage), chunkId: data.citation_passage.chunk_id,
        } : null });
    } catch (error) {
      next(error);
    }
  });
  return router;
}

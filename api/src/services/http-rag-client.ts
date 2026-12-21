import { z } from 'zod';
import type { ChatResponse, HistoryMessage } from '../types/api.js';
import type { TenantConfig } from '../types/tenant.js';
import type { RagService, IndexStatusResult } from '../types/rag.js';
import { AppError } from '../types/error.js';
import { queryResponseSchema, statusResponseSchema, cacheResponseSchema,
  tenantIdSchema } from '../schemas/rag.schema.js';
import { sourceListSchema, sourceDetailSchema, type SourceQuery } from '../schemas/sources.schema.js';

export interface HttpRagClientOptions {
  readonly baseUrl: string;
  readonly timeoutMs: number;
  readonly serviceToken: string;
}

export function createHttpRagClient(options: HttpRagClientOptions): RagService {
  async function call<T>(path: string, schema: z.ZodType<T>, method: string,
    body?: unknown, signal?: AbortSignal, requestId?: string, timeoutMs = options.timeoutMs): Promise<T> {
    const controller = new AbortController();
    const abort = () => controller.abort();
    if (signal?.aborted) {
      abort();
    }
    signal?.addEventListener('abort', abort, { once: true });
    const timeout = setTimeout(abort, timeoutMs);
    const deadline = new Promise<never>((_resolve, reject) => {
      controller.signal.addEventListener('abort', () => reject(AppError.upstreamTimeout()), { once: true });
      if (controller.signal.aborted) {
        reject(AppError.upstreamTimeout());
      }
    });
    try {
      return await Promise.race([deadline, (async () => {
        const response = await fetch(`${options.baseUrl}${path}`, {
          method,
          headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${options.serviceToken}`,
            ...(requestId ? { 'X-Request-Id': requestId } : {}) },
          signal: controller.signal,
          ...(body === undefined ? {} : { body: JSON.stringify(body) }),
        });
        if (!response.ok) {
          if (response.status === 400) {
            await response.body?.cancel();
            throw AppError.validationError("Question or history exceeds the allowed input budget");
          }
          await response.body?.cancel();
          if (path.startsWith('/rag/sources/') && response.status === 404) {
            throw new AppError('NOT_FOUND', 'Published source is unavailable', 404);
          }
          if (path.startsWith('/rag/sources/') && response.status === 403) {
            throw new AppError('TENANT_DISABLED', 'Tenant is disabled', 403);
          }
          if (response.status === 504) {
            throw AppError.upstreamTimeout();
          }
          if (response.status === 503 || response.status === 501) {
            const error = AppError.serviceUnavailable('RAG service is unavailable');
            const retryAfter = Number(response.headers.get('Retry-After'));
            if (Number.isFinite(retryAfter) && retryAfter > 0) {
              Object.assign(error, { retryAfter: Math.max(1, Math.min(86400, Math.ceil(retryAfter))) });
            }
            throw error;
          }
          throw AppError.llmApiError('RAG service returned an error');
        }
        const result = schema.safeParse(await response.json());
        if (!result.success) {
          throw AppError.llmApiError('RAG service returned an invalid response');
        }
        return result.data;
      })()]);
    } catch (error) {
      if (error instanceof AppError) {
        throw error;
      }
      if (controller.signal.aborted) {
        throw AppError.upstreamTimeout();
      }
      if (error instanceof SyntaxError) {
        throw AppError.llmApiError('RAG service returned invalid JSON');
      }
      throw AppError.serviceUnavailable('RAG service is not reachable');
    } finally {
      clearTimeout(timeout);
      signal?.removeEventListener('abort', abort);
    }
  }

  function tenantPath(tenantId: string): string {
    if (!tenantIdSchema.safeParse(tenantId).success) {
      throw AppError.validationError('Invalid tenant ID');
    }
    return encodeURIComponent(tenantId);
  }

  function checkTenant(actual: string, expected: string): void {
    if (actual !== expected) {
      throw AppError.llmApiError('RAG service returned a different tenant');
    }
  }

  async function processQuery(query: string, tenant: TenantConfig, sessionId: string,
    signal?: AbortSignal, requestId?: string, history: readonly HistoryMessage[] = []): Promise<ChatResponse> {
    tenantPath(tenant.id);
    const data = await call('/rag/query', queryResponseSchema, 'POST', {
      tenant_id: tenant.id, query, session_id: sessionId, history,
      settings: {
        top_k: tenant.ragConfig?.settings?.topK ?? 5,
        fallback_behavior: tenant.ragConfig?.settings?.fallbackBehavior ?? 'admit_unknown',
        cache_enabled: tenant.ragConfig?.settings?.cacheEnabled ?? true,
      },
    }, signal, requestId);
    return {
      text: data.text, type: data.type,
      ...(data.link_url == null ? {} : { linkUrl: data.link_url }),
      citations: data.citations.map((c) => ({
        sourceFile: c.source_file, sourceId: c.source_id, sourceVersion: c.source_version, chunkId: c.chunk_id,
        title: c.title, snippet: c.snippet, sectionPath: c.section_path, page: c.page, url: c.url,
      })),
      generationId: data.generation_id, insufficientEvidence: data.insufficient_evidence, responseSource: data.response_source,
    };
  }

  async function getIndexStatus(tenantId: string, requestId?: string): Promise<IndexStatusResult> {
    const data = await call(`/rag/status/${tenantPath(tenantId)}`, statusResponseSchema, 'GET', undefined, undefined, requestId);
    checkTenant(data.tenant_id, tenantId);
    return { tenantId: data.tenant_id, status: data.status, generationId: data.generation_id, compatible: data.compatible,
      documentsCount: data.documents_count, chunksCount: data.chunks_count, indexedAt: data.indexed_at };
  }

  async function invalidateCache(tenantId: string, requestId?: string): Promise<void> {
    const data = await call(`/rag/cache/${tenantPath(tenantId)}/invalidate`, cacheResponseSchema, 'POST', undefined, undefined, requestId);
    checkTenant(data.tenant_id, tenantId);
  }

  async function listSources(tenantId: string, requestId?: string) {
    const data = await call(`/rag/sources/${tenantPath(tenantId)}`, sourceListSchema, 'GET', undefined, undefined, requestId);
    checkTenant(data.tenant_id, tenantId);
    return data;
  }

  async function getSource(tenantId: string, sourceId: string, query: SourceQuery, requestId?: string) {
    const params = new URLSearchParams({ generationId: query.generationId, sourceVersion: query.sourceVersion });
    if (query.chunkId) {
      params.set('chunkId', query.chunkId);
    }
    const path = `/rag/sources/${tenantPath(tenantId)}/${encodeURIComponent(sourceId)}?${params}`;
    const data = await call(path, sourceDetailSchema, 'GET', undefined, undefined, requestId);
    checkTenant(data.tenant_id, tenantId);
    if (data.generation_id !== query.generationId || data.source.source_id !== sourceId ||
        data.source.source_version !== query.sourceVersion ||
        (query.chunkId ? data.citation_passage?.chunk_id !== query.chunkId : data.citation_passage !== null)) {
      throw AppError.llmApiError('RAG service returned a different published source');
    }
    return data;
  }

  return { checkReady: async (requestId) => {
    await call('/rag/ready', z.object({ status: z.literal('ready'), timestamp: z.string() }).strict(),
      'GET', undefined, undefined, requestId, 2000);
  }, processQuery, getIndexStatus, invalidateCache, listSources, getSource,
    isAvailable: () => Boolean(options.serviceToken) };
}

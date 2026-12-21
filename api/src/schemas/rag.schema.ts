import { z } from 'zod';
import { hasControlCharacters } from '../utils/validation.js';

export const tenantIdSchema = z.string().regex(/^[a-zA-Z0-9_-]{1,64}$(?![\s\S])/);
export const httpsUrlSchema = z.string().url().refine((value) => {
  const url = new URL(value);
  return url.protocol === 'https:' && !url.username && !url.password;
});
const nullableId = z.string().min(1).nullable();
const count = z.number().int().nonnegative();
export const citationSchema = z.object({
  source_file: z.string().min(1).refine((value) => !/[\\/]/.test(value) && !hasControlCharacters(value)).nullable(),
  source_id: nullableId,
  source_version: nullableId,
  chunk_id: nullableId,
  title: z.string(),
  snippet: z.string().min(1),
  section_path: nullableId,
  page: z.number().int().positive().nullable(),
  url: httpsUrlSchema.nullable(),
}).strict();
export const queryResponseSchema = z.object({
  text: z.string().min(1),
  type: z.enum(['text', 'link', 'error']),
  link_url: httpsUrlSchema.nullable().optional(),
  citations: z.array(citationSchema),
  generation_id: nullableId,
  insufficient_evidence: z.boolean(),
  response_source: z.enum(['rag', 'fallback', 'mock']),
}).strict().refine((data) => data.type !== 'link' || data.link_url != null)
  .refine((data) => data.response_source !== 'fallback' || (data.insufficient_evidence && data.citations.length === 0));
export const statusResponseSchema = z.object({
  tenant_id: tenantIdSchema,
  status: z.enum(['READY', 'UPDATING', 'ERROR', 'EMPTY']),
  generation_id: nullableId,
  compatible: z.boolean(),
  documents_count: count.nullable(),
  chunks_count: count.nullable(),
  indexed_at: z.string().datetime({ offset: true }).refine((value) => /(?:Z|\+00:00)$/.test(value)).nullable(),
}).strict().refine((data) => data.status !== 'READY' || (data.compatible && data.generation_id !== null));
export const cacheResponseSchema = z.object({
  tenant_id: tenantIdSchema,
  message: z.literal('Cache invalidated'),
}).strict();

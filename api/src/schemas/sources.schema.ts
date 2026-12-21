import { z } from 'zod';
import { citationSchema, httpsUrlSchema } from './rag.schema.js';

export const demoTenantSchema = z.enum(['demo', 'atelier']);
export const generationIdSchema = z.string().regex(/^[a-f0-9]{32}$(?![\s\S])/);
export const sourceIdSchema = z.string().regex(/^source-[a-f0-9]{64}$(?![\s\S])/);
export const sourceVersionSchema = z.string().regex(/^[a-f0-9]{64}$(?![\s\S])/);
export const chunkIdSchema = z.string().regex(/^chunk-[a-f0-9]{64}$(?![\s\S])/);
export const sourceQuerySchema = z.object({
  generationId: generationIdSchema,
  sourceVersion: sourceVersionSchema,
  chunkId: chunkIdSchema.optional(),
}).strict();
export const sourceSummarySchema = z.object({
  source_id: sourceIdSchema,
  source_version: sourceVersionSchema,
  kind: z.enum(['markdown', 'text', 'pdf', 'url']),
  title: z.string().min(1).max(300),
  source_file: citationSchema.shape.source_file,
  url: httpsUrlSchema.nullable(),
}).strict();
const passageSchema = z.object({
  text: z.string().min(1).max(2000000),
  section_path: z.string().max(2000000).nullable(),
  page: z.number().int().positive().nullable(),
}).strict();
export const sourceListSchema = z.object({
  tenant_id: demoTenantSchema,
  generation_id: generationIdSchema,
  sources: z.array(sourceSummarySchema).max(100),
}).strict().refine((data) => new Set(data.sources.map((source) => source.source_id)).size === data.sources.length);
export const sourceDetailSchema = z.object({
  tenant_id: demoTenantSchema,
  generation_id: generationIdSchema,
  source: sourceSummarySchema,
  passages: z.array(passageSchema).min(1).max(10000),
  citation_passage: passageSchema.extend({ chunk_id: chunkIdSchema }).nullable(),
}).strict().refine((data) => data.passages.reduce((sum, passage) => sum + passage.text.length, 0) <= 2000000);

export type SourceQuery = z.infer<typeof sourceQuerySchema>;
export type SourceSummary = z.infer<typeof sourceSummarySchema>;
export type SourceList = z.infer<typeof sourceListSchema>;
export type SourceDetail = z.infer<typeof sourceDetailSchema>;

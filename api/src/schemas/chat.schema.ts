import { z } from 'zod';
import { hasControlCharacters } from '../utils/validation.js';
import { httpsUrlSchema, tenantIdSchema } from './rag.schema.js';

export const historyMessageSchema = z.object({
  role: z.enum(['user', 'assistant']),
  content: z.string().min(1).max(10000).refine((value) => Boolean(value.trim())),
}).strict();
export const chatRequestSchema = z.object({
  text: z.string().min(1, 'Message cannot be empty').max(10000, 'Message too long'),
  tenantId: tenantIdSchema,
  sessionId: z.string().min(1, 'Session ID is required').max(128).refine((value) => !hasControlCharacters(value)),
  history: z.array(historyMessageSchema).max(6).optional(),
}).strict();

export const chatResponseSchema = z.object({
  text: z.string().min(1),
  type: z.enum(['text', 'link', 'error']),
  linkUrl: httpsUrlSchema.optional(),
  citations: z.array(z.object({
    sourceFile: z.string().nullable(), sourceId: z.string().nullable(), sourceVersion: z.string().nullable(),
    chunkId: z.string().nullable(), title: z.string(), snippet: z.string(), sectionPath: z.string().nullable(),
    page: z.number().int().positive().nullable(), url: httpsUrlSchema.nullable(),
  }).strict()),
  generationId: z.string().nullable(),
  insufficientEvidence: z.boolean(),
  responseSource: z.enum(['rag', 'fallback', 'mock']),
}).strict();

export type ChatRequestInput = z.infer<typeof chatRequestSchema>;
export type ChatResponseOutput = z.infer<typeof chatResponseSchema>;

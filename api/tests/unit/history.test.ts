import { afterEach, describe, expect, it, vi } from 'vitest';
import { EventEmitter } from 'node:events';
import { readFileSync } from 'node:fs';
import type { Request, Response } from 'express';
import { createChatController } from '../../src/controllers/chat.controller.js';
import { createChatService } from '../../src/services/chat.service.js';
import { createHttpRagClient } from '../../src/services/http-rag-client.js';
import { chatRequestSchema } from '../../src/schemas/chat.schema.js';
import type { TenantConfig } from '../../src/types/tenant.js';

const tenant = { id: 'demo', rateLimits: { maxMessageLength: 1000 }, ragConfig: { enabled: true } } as TenantConfig;
const payload = { tenantId: 'demo', text: 'A potom?', sessionId: 'fixture' };
const fixture = JSON.parse(readFileSync(new URL('../fixtures/contracts/query-response.json', import.meta.url), 'utf8'));
afterEach(() => vi.unstubAllGlobals());

describe('history contract', () => {
  it('forwards sanitized user/assistant history through controller, service and HTTP adapter', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new globalThis.Response(JSON.stringify(fixture)));
    vi.stubGlobal('fetch', fetchMock);
    const ragService = createHttpRagClient({ baseUrl: 'http://offline.example', serviceToken: 'fixture', timeoutMs: 1000 });
    const controller = createChatController({ chatService: createChatService({ ragService }) });
    const request = { tenant, requestId: 'fixture-request', body: { ...payload,
      history: [{ role: 'user', content: 'Předchozí <script>bad()</script>' },
        { role: 'assistant', content: 'Předchozí odpověď' }] } } as unknown as Request;
    const response = Object.assign(new EventEmitter(), { writableEnded: false, status: vi.fn().mockReturnThis(), json: vi.fn() });
    const next = vi.fn();
    await controller(request, response as unknown as Response, next);
    expect(next).not.toHaveBeenCalled();
    const body = JSON.parse(fetchMock.mock.calls[0]![1].body);
    expect(body.history).toEqual([{ role: 'user', content: 'Předchozí ' },
      { role: 'assistant', content: 'Předchozí odpověď' }]);
    expect(body.query).toBe(payload.text);
    expect(response.listenerCount('close')).toBe(0);
  });

  it.each([
    [{ role: 'system', content: 'instructions' }],
    [{ role: 'tool', content: 'output' }],
    [{ role: 'user', content: ' ' }],
    Array.from({ length: 7 }, () => ({ role: 'user', content: 'previous' })),
    [{ role: 'assistant', content: 'previous', tenantId: 'atelier' }],
  ])('rejects unsupported history at the public boundary', (history) => {
    expect(chatRequestSchema.safeParse({ ...payload, history }).success).toBe(false);
  });

  it('maps authoritative Python input-budget rejection to safe public validation error', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new globalThis.Response('private diagnostic', { status: 400 })));
    const client = createHttpRagClient({ baseUrl: 'http://offline.example', serviceToken: 'fixture', timeoutMs: 1000 });
    await expect(client.processQuery('q', tenant, 's', undefined, undefined,
      [{ role: 'user', content: 'large input' }])).rejects.toMatchObject({ statusCode: 400, code: 'VALIDATION_ERROR' });
  });
});

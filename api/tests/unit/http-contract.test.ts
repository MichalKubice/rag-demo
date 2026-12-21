import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { createServer } from 'node:http';
import type { AddressInfo } from 'node:net';
import { createHttpRagClient } from '../../src/services/http-rag-client.js';
import { chatRequestSchema } from '../../src/schemas/chat.schema.js';
import type { TenantConfig } from '../../src/types/tenant.js';

const fixture = (name: string) => JSON.parse(readFileSync(new URL(`../fixtures/contracts/${name}.json`, import.meta.url), 'utf8'));
const tenant = { id: 'demo' } as TenantConfig;
const client = () => createHttpRagClient({ baseUrl: 'http://localhost:8000', serviceToken: 'offline-fixture', timeoutMs: 30 });

beforeEach(() => vi.stubGlobal('fetch', vi.fn()));
afterEach(() => vi.unstubAllGlobals());

describe('HTTP boundary contract', () => {
  it('validates the Python fixture and converts all provenance centrally', async () => {
    vi.mocked(fetch).mockResolvedValue(new Response(JSON.stringify(fixture('query-response'))));
    const response = await client().processQuery('vrácení', tenant, 's1', undefined, 'request-fixture');
    expect(response).toMatchObject({ generationId: null, insufficientEvidence: false, responseSource: 'rag',
      citations: [{ sourceFile: 'returns.md', sourceId: null, chunkId: null, sectionPath: 'Vrácení' }] });
    expect(response).not.toHaveProperty('confidence');
    expect(fetch).toHaveBeenCalledWith(expect.any(String), expect.objectContaining({ headers: expect.objectContaining({
      Authorization: 'Bearer offline-fixture', 'X-Request-Id': 'request-fixture',
    }) }));
  });

  it.each([{}, { ...fixture('query-response'), confidence: 0.5 }, { ...fixture('query-response'), citations: null }])(
    'rejects malformed or obsolete Python payloads', async (data) => {
      vi.mocked(fetch).mockResolvedValue(new Response(JSON.stringify(data)));
      await expect(client().processQuery('query', tenant, 's1')).rejects.toMatchObject({ code: 'LLM_API_ERROR', statusCode: 502 });
    });

  it('rejects invalid upstream JSON', async () => {
    vi.mocked(fetch).mockResolvedValue(new Response('{'));
    await expect(client().processQuery('query', tenant, 's1')).rejects.toMatchObject({ statusCode: 502 });
  });

  it('has a finite deadline including a server body that never completes', async () => {
    const server = createServer((_req, res) => { res.writeHead(200, { 'Content-Type': 'application/json' }); res.write('{'); });
    await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
    vi.unstubAllGlobals();
    const bounded = createHttpRagClient({ baseUrl: `http://127.0.0.1:${(server.address() as AddressInfo).port}`,
      serviceToken: 'offline-fixture', timeoutMs: 50 });
    try {
      await expect(bounded.processQuery('query', tenant, 's1')).rejects.toMatchObject({ code: 'UPSTREAM_TIMEOUT', statusCode: 504 });
    } finally {
      server.closeAllConnections();
      await new Promise<void>((resolve) => server.close(() => resolve()));
    }
  });

  it('propagates cancellation without requiring the timeout to expire', async () => {
    vi.mocked(fetch).mockImplementation(() => new Promise(() => {}));
    const signal = new AbortController();
    const result = client().processQuery('query', tenant, 's1', signal.signal);
    signal.abort();
    await expect(result).rejects.toMatchObject({ statusCode: 504 });
  });

  it('reads status and awaits cache invalidation using the documented fixtures', async () => {
    vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify(fixture('status-response'))))
      .mockResolvedValueOnce(new Response(JSON.stringify(fixture('cache-response'))));
    await expect(client().getIndexStatus('demo')).resolves.toMatchObject({ status: 'ERROR', compatible: false, chunksCount: null });
    await expect(client().invalidateCache('demo')).resolves.toBeUndefined();
  });

  it('rejects a different tenant in status response', async () => {
    vi.mocked(fetch).mockResolvedValue(new Response(JSON.stringify({ ...fixture('status-response'), tenant_id: 'other' })));
    await expect(client().getIndexStatus('demo')).rejects.toMatchObject({ statusCode: 502 });
  });

  it('maps internal unauthorized to upstream failure rather than public caller auth', async () => {
    vi.mocked(fetch).mockResolvedValue(new Response('', { status: 401 }));
    await expect(client().getIndexStatus('demo')).rejects.toMatchObject({ statusCode: 502 });
  });

  it('accepts bounded history and rejects client-selected operator settings', () => {
    const request = { text: 'query', tenantId: 'demo', sessionId: 's1' };
    expect(chatRequestSchema.safeParse({ ...request, history: [{ role: 'user', content: 'previous' }] }).success).toBe(true);
    expect(chatRequestSchema.safeParse({ ...request, topK: 40 }).success).toBe(false);
    expect(chatRequestSchema.safeParse({ ...request, tenantId: 'demo\n' }).success).toBe(false);
  });
});

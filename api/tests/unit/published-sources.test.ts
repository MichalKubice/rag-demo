import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import request from 'supertest';
import type { Express } from 'express';
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { createApp } from '../../src/app.js';
import { container } from '../../src/container.js';
import { createHttpRagClient } from '../../src/services/http-rag-client.js';

const sourceId = `source-${'a'.repeat(64)}`;
const sourceVersion = 'b'.repeat(64);
const generationId = 'c'.repeat(32);
const chunkId = `chunk-${'d'.repeat(64)}`;
const source = { source_id: sourceId, source_version: sourceVersion, kind: 'pdf', title: 'Původní PDF',
  source_file: 'source.pdf', url: null };
const listing = { tenant_id: 'demo', generation_id: generationId, sources: [source] };
const detail = { tenant_id: 'demo', generation_id: generationId, source,
  passages: [{ text: 'Celá původní stránka.', section_path: null, page: 2 }],
  citation_passage: { text: 'Celá původní stránka.', section_path: null, page: 2, chunk_id: chunkId } };
const query = `generationId=${generationId}&sourceVersion=${sourceVersion}&chunkId=${chunkId}`;
const fetch = vi.fn();
let app: Express;
let cleanup: () => void;

beforeAll(async () => {
  vi.stubGlobal('fetch', fetch);
  const service = createHttpRagClient({ baseUrl: 'http://offline.example', serviceToken: 'offline-fixture', timeoutMs: 1000 });
  vi.spyOn(container, 'getRagService').mockReturnValue(service);
  const context = await createApp();
  app = context.app;
  cleanup = context.cleanup;
});
beforeEach(() => {
  fetch.mockReset().mockImplementation(async (url: string) => new Response(JSON.stringify(url.includes('?') ? detail : listing)));
});
afterAll(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); container.reset(); });

describe('published source contract', () => {
  it('lists summaries and maps the exact PDF passage without exposing internal fields', async () => {
    const list = await request(app).get('/v1/sources/demo').set('Origin', 'http://localhost:3000');
    expect(list.status).toBe(200);
    expect(list.headers['cache-control']).toBe('no-store');
    expect(list.body).toEqual({ tenantId: 'demo', generationId, sources: [{ sourceId, sourceVersion, kind: 'pdf',
      title: 'Původní PDF', sourceFile: 'source.pdf', url: null }] });
    const expanded = await request(app).get(`/v1/sources/demo/${sourceId}?${query}`);
    expect(expanded.status).toBe(200);
    expect(expanded.body.citationPassage).toEqual({ text: 'Celá původní stránka.', page: 2, sectionPath: null, chunkId });
    expect(fetch.mock.calls[1]?.[1].headers.Authorization).toBe('Bearer offline-fixture');
  });

  it.each(['', `${query}&unexpected=x`, `${query}&generationId=${generationId}`, 'generationId=invalid'])
  ('rejects missing, extra, duplicate and malformed query fields', async (value) => {
    const response = await request(app).get(`/v1/sources/demo/${sourceId}?${value}`);
    expect(response.status).toBe(400);
    expect(response.headers['cache-control']).toBe('no-store');
    expect(fetch).not.toHaveBeenCalled();
  });

  it('validates request identities and full upstream schema before returning anything', async () => {
    fetch.mockResolvedValueOnce(new Response(JSON.stringify({ ...detail, tenant_id: 'atelier' })));
    expect((await request(app).get(`/v1/sources/demo/${sourceId}?${query}`)).status).toBe(502);
    fetch.mockResolvedValueOnce(new Response(JSON.stringify({ ...detail,
      citation_passage: { ...detail.citation_passage, chunk_id: `chunk-${'e'.repeat(64)}` } })));
    expect((await request(app).get(`/v1/sources/demo/${sourceId}?${query}`)).status).toBe(502);
    fetch.mockResolvedValueOnce(new Response(JSON.stringify({ ...listing, index_host: 'private' })));
    expect((await request(app).get('/v1/sources/demo')).status).toBe(502);
    fetch.mockResolvedValueOnce(new Response('private upstream error', { status: 404 }));
    const stale = await request(app).get(`/v1/sources/demo/${sourceId}?${query}`);
    expect(stale.status).toBe(404);
    expect(stale.headers['cache-control']).toBe('no-store');
    expect(stale.text).not.toContain('private upstream');
  });

  it('checks allowlist, origin and freshly disabled policy before upstream reads', async () => {
    expect((await request(app).get('/v1/sources/other')).status).toBe(404);
    expect((await request(app).get('/v1/sources/demo').set('Origin', 'https://forbidden.invalid')).status).toBe(403);
    const path = join(process.env.DATA_DIR!, 'tenants/demo.json');
    const original = readFileSync(path, 'utf8');
    try {
      writeFileSync(path, JSON.stringify({ ...JSON.parse(original), enabled: false }));
      const disabled = await request(app).get('/v1/sources/demo');
      expect(disabled.status).toBe(403);
      expect(disabled.headers['cache-control']).toBe('no-store');
    } finally { writeFileSync(path, original); }
    expect(fetch).not.toHaveBeenCalled();
  });

  it('applies the existing tenant read rate policy', async () => {
    const limit = vi.spyOn(container.getRateLimitService(), 'checkBothLimits').mockReturnValueOnce({
      allowed: false, remaining: 0, resetAt: Date.now() + 1000,
    });
    const response = await request(app).get('/v1/sources/demo');
    expect(response.status).toBe(429);
    expect(response.headers['retry-after']).toBeDefined();
    expect(fetch).not.toHaveBeenCalled();
    limit.mockRestore();
  });

  it('serves built demo and IIFE through GET/HEAD with no HTML API or asset fallback', async () => {
    const html = await request(app).get('/demo/');
    expect(html.status).toBe(200);
    expect(html.text).toContain('/demo/assets/');
    expect((await request(app).head('/widget.js')).status).toBe(200);
    expect((await request(app).get('/embed/')).text).toContain('data-tenant="demo"');
    for (const path of ['/v1/unknown', '/rag/unknown', '/demo/assets/missing.js', '/demo/missing']) {
      const result = await request(app).get(path);
      expect(result.status).toBe(404);
      expect(result.headers['content-type']).not.toContain('text/html');
    }
  });
});

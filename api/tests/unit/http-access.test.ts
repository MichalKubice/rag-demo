import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';
import request from 'supertest';
import type { Express } from 'express';
import { createApp } from '../../src/app.js';
import { container } from '../../src/container.js';
import { clearEnvCache } from '../../src/config/env.js';
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

let app: Express;
let cleanup: () => void;
const processQuery = vi.fn().mockResolvedValue({ text: 'fixture', type: 'text', citations: [], generationId: null,
  insufficientEvidence: false, responseSource: 'mock' });
const status = vi.fn().mockResolvedValue({ tenantId: 'demo', status: 'ERROR', generationId: null, compatible: false,
  documentsCount: null, chunksCount: null, indexedAt: null });
const invalidate = vi.fn().mockResolvedValue(undefined);

beforeAll(async () => {
  vi.stubEnv('ADMIN_TOKEN', 'admin-offline-fixture');
  vi.stubEnv('PUBLIC_MODE', 'true');
  clearEnvCache();
  vi.spyOn(container, 'getRagService').mockReturnValue({ processQuery, getIndexStatus: status,
    invalidateCache: invalidate, isAvailable: () => true });
  const context = await createApp();
  app = context.app;
  cleanup = context.cleanup;
});
afterAll(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllEnvs(); clearEnvCache(); container.reset(); });

describe('Access contract', () => {
  it('authenticates admin before tenant lookup and JSON parsing', async () => {
    const response = await request(app).post('/admin/cache/missing/invalidate')
      .set('Content-Type', 'application/json').send('{');
    expect(response.status).toBe(401);
    expect(response.headers['www-authenticate']).toBe('Bearer');
    expect(response.body.error.code).toBe('UNAUTHORIZED');
  });

  it('allows authenticated status reads and awaits the real service result', async () => {
    const response = await request(app).get('/admin/index/demo/status').set('Authorization', 'Bearer admin-offline-fixture');
    expect(response.status).toBe(200);
    expect(response.body).toMatchObject({ status: 'ERROR', compatible: false });
    expect(status).toHaveBeenCalledWith('demo', expect.any(String));
  });

  it('blocks public-mode mutations before the service action', async () => {
    const response = await request(app).post('/admin/cache/demo/invalidate').set('Authorization', 'Bearer admin-offline-fixture');
    expect(response.status).toBe(403);
    expect(invalidate).not.toHaveBeenCalled();
    vi.stubEnv('PUBLIC_MODE', 'false');
    clearEnvCache();
    try {
      const removed = await request(app).post('/admin/index/demo').set('Authorization', 'Bearer admin-offline-fixture');
      expect(removed.status).toBe(404);
    } finally {
      vi.stubEnv('PUBLIC_MODE', 'true');
      clearEnvCache();
    }
  });

  it('rejects disabled tenants even after a successful earlier read', async () => {
    const file = join(process.env.DATA_DIR!, 'tenants/demo.json');
    const original = readFileSync(file, 'utf8');
    try {
      writeFileSync(file, JSON.stringify({ ...JSON.parse(original), enabled: false }));
      const response = await request(app).get('/admin/index/demo/status').set('Authorization', 'Bearer admin-offline-fixture');
      expect(response.status).toBe(403);
      expect(response.body.error.code).toBe('TENANT_DISABLED');
    } finally {
      writeFileSync(file, original);
    }
  });

  it('uses the safe public envelope for invalid JSON and too-large bodies', async () => {
    const invalid = await request(app).post('/v1/chat').set('Content-Type', 'application/json').send('{');
    expect(invalid.status).toBe(400);
    expect(invalid.body.error).toMatchObject({ code: 'VALIDATION_ERROR', requestId: expect.any(String) });
    const large = await request(app).post('/v1/chat').send({ text: 'x'.repeat(65536) });
    expect(large.status).toBe(413);
    expect(large.body.error.code).toBe('PAYLOAD_TOO_LARGE');
  });
});

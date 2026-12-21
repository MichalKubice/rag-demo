import { mkdtemp, readFile, writeFile, rename } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
import request from 'supertest';
import { createChatService } from '../../src/services/chat.service.js';
import { createQuotaService } from '../../src/services/quota.service.js';
import { createApp } from '../../src/app.js';
import { container } from '../../src/container.js';
import { clearEnvCache } from '../../src/config/env.js';

const directory = () => mkdtemp(join(tmpdir(), 'rag-quota-tests-'));
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllEnvs(); clearEnvCache(); container.reset(); });

describe('Durable global admission', () => {
  it('serializes competing attempts, persists restart and never refunds', async () => {
    const dir = await directory();
    const quota = createQuotaService(dir, 2);
    await quota.initialize();
    const admitted = await Promise.allSettled([quota.reserve(), quota.reserve(), quota.reserve()]);
    expect(admitted.filter((result) => result.status === 'fulfilled')).toHaveLength(2);
    const restarted = createQuotaService(dir, 2);
    await restarted.initialize();
    await expect(restarted.reserve()).rejects.toMatchObject({ statusCode: 429, retryAfter: expect.any(Number) });
    expect(JSON.parse(await readFile(join(dir, 'quota.json'), 'utf8')).attempts).toBe(2);
  });

  it('fails closed on corrupt state and on later corruption', async () => {
    const dir = await directory();
    await writeFile(join(dir, 'quota.json'), '{');
    const quota = createQuotaService(dir);
    await expect(quota.initialize()).rejects.toMatchObject({ statusCode: 503 });
    await expect(quota.reserve()).rejects.toMatchObject({ statusCode: 503 });
    const healthyDir = await directory();
    const healthy = createQuotaService(healthyDir);
    await healthy.initialize();
    await writeFile(join(healthyDir, 'quota.json'), '{');
    await expect(healthy.check()).rejects.toMatchObject({ statusCode: 503 });
    await expect(healthy.reserve()).rejects.toMatchObject({ statusCode: 503 });
    await rename(join(healthyDir, 'quota.json'), join(healthyDir, 'retained-corrupt-state.json'));
    await expect(createQuotaService(healthyDir).initialize()).rejects.toMatchObject({ statusCode: 503 });
  });

  it('advances only at UTC day boundary and rejects clock reversal', async () => {
    let time = new Date('2026-10-07T23:59:59Z');
    const quota = createQuotaService(await directory(), 1, () => time);
    await quota.initialize();
    await quota.reserve();
    await expect(quota.reserve()).rejects.toMatchObject({ statusCode: 429, retryAfter: 1 });
    time = new Date('2026-10-08T00:00:00Z');
    await quota.reserve();
    time = new Date('2026-10-07T23:59:59Z');
    await expect(quota.reserve()).rejects.toMatchObject({ statusCode: 503 });
  });

  it('counts failed dispatch and ignores spoofed IP headers', async () => {
    const quota = createQuotaService(await directory(), 2);
    await quota.initialize();
    vi.spyOn(container, 'getQuotaService').mockReturnValue(quota);
    const processQuery = vi.fn().mockRejectedValue(new Error('private-query-secret'));
    const ragService = { processQuery, getIndexStatus: vi.fn(), invalidateCache: vi.fn(), isAvailable: () => true };
    vi.spyOn(container, 'getRagService').mockReturnValue(ragService);
    vi.spyOn(container, 'getChatService').mockReturnValue(createChatService({ ragService, quotaService: quota }));
    const seen: string[] = [];
    const rates = container.getRateLimitService();
    const original = rates.checkBothLimits.bind(rates);
    vi.spyOn(rates, 'checkBothLimits').mockImplementation((session, ip, tenant) => {
      seen.push(ip);
      return original(session, ip, tenant);
    });
    const { app, cleanup } = await createApp();
    try {
      for (const sessionId of ['first', 'second']) {
        const response = await request(app).post('/v1/chat').set('X-Forwarded-For', '203.0.113.99')
          .set('X-Real-IP', '203.0.113.98').send({ text: 'fixture', tenantId: 'demo', sessionId });
        expect(response.status).toBe(503);
        expect(response.text).not.toContain('private-query-secret');
      }
      const denied = await request(app).post('/v1/chat').send({ text: 'fixture', tenantId: 'demo', sessionId: 'third' });
      expect(denied.status).toBe(429);
      expect(Number(denied.headers['retry-after'])).toBeGreaterThanOrEqual(1);
      expect(processQuery).toHaveBeenCalledTimes(2);
      expect(seen.every((ip) => !ip.startsWith('203.0.113.'))).toBe(true);
    } finally { await cleanup(); }
  });

  it('uses only the expected immediate proxy and stops at the next untrusted hop', async () => {
    vi.stubEnv('TRUSTED_PROXY_PEER', '127.0.0.1');
    clearEnvCache();
    const seen: string[] = [];
    vi.spyOn(container.getRateLimitService(), 'checkBothLimits').mockImplementation((_session, ip) => {
      seen.push(ip);
      return { allowed: true, remaining: 1, resetAt: Date.now() + 60000 };
    });
    const { app, cleanup } = await createApp();
    try {
      await request(app).post('/v1/chat').set('X-Forwarded-For', '203.0.113.99, 198.51.100.1')
        .send({ text: 'fixture', tenantId: 'demo', sessionId: 'proxy' });
      expect(seen).toEqual(['198.51.100.1']);
    } finally { await cleanup(); }
  });

  it('keeps liveness while readiness fails closed without a configured backend', async () => {
    vi.spyOn(container, 'getRagService').mockReturnValue(undefined);
    const { app, cleanup } = await createApp();
    try {
      expect((await request(app).get('/health')).status).toBe(200);
      const ready = await request(app).get('/ready');
      expect(ready.status).toBe(503);
      expect(ready.headers['cache-control']).toBe('no-store');
      expect(ready.body.error.code).toBe('SERVICE_UNAVAILABLE');
    } finally { await cleanup(); }
  });
});

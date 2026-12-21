import { describe, it, expect, beforeAll, afterAll } from 'vitest';
import request from 'supertest';
import type { Express } from 'express';
import { clearEnvCache } from '../../src/config/env.js';
import { createApp } from '../../src/app.js';

describe('App Integration Tests', () => {
  let app: Express;
  let cleanup: () => void;

  beforeAll(async () => {
    clearEnvCache();
    const context = await createApp();
    app = context.app;
    cleanup = context.cleanup;
  });

  afterAll(() => {
    cleanup();
  });

  describe('GET /health', () => {
    it('should return healthy status', async () => {
      const response = await request(app).get('/health');

      expect(response.status).toBe(200);
      expect(response.body.status).toBe('healthy');
      expect(response.body.version).toBeDefined();
      expect(response.body.timestamp).toBeDefined();
      expect(response.body.uptime).toBeGreaterThanOrEqual(0);
    });
  });

  describe('POST /v1/chat', () => {
    it('should report unavailable provider without an implicit mock', async () => {
      const response = await request(app)
        .post('/v1/chat')
        .set('Content-Type', 'application/json')
        .set('Origin', 'http://localhost:5173')
        .send({
          text: 'hello',
          tenantId: 'demo',
          sessionId: 'test-session',
        });

      expect(response.status).toBe(503);
      expect(response.body.error.code).toBe('LLM_NOT_CONFIGURED');
    });

    it('should return 404 for unknown tenant', async () => {
      const response = await request(app)
        .post('/v1/chat')
        .set('Content-Type', 'application/json')
        .send({
          text: 'hello',
          tenantId: 'nonexistent',
          sessionId: 'test-session',
        });

      expect(response.status).toBe(404);
      expect(response.body.error.code).toBe('TENANT_NOT_FOUND');
    });

    it('should reject invalid origin for tenant', async () => {
      const response = await request(app)
        .post('/v1/chat')
        .set('Content-Type', 'application/json')
        .set('Origin', 'http://evil.com')
        .send({
          text: 'hello',
          tenantId: 'demo',
          sessionId: 'test-session',
        });

      expect(response.status).toBe(403);
      expect(response.body.error.code).toBe('ORIGIN_NOT_ALLOWED');
    });

    it('should reject validation errors', async () => {
      const response = await request(app)
        .post('/v1/chat')
        .set('Content-Type', 'application/json')
        .set('Origin', 'http://localhost:5173')
        .send({
          text: '',
          tenantId: 'demo',
          sessionId: 'test-session',
        });

      expect(response.status).toBe(400);
      expect(response.body.error.code).toBe('VALIDATION_ERROR');
    });

    it('should reject message exceeding tenant max length', async () => {
      const response = await request(app)
        .post('/v1/chat')
        .set('Content-Type', 'application/json')
        .set('Origin', 'http://localhost:5173')
        .send({
          text: 'a'.repeat(1001), // demo tenant has max 1000
          tenantId: 'demo',
          sessionId: 'test-session',
        });

      expect(response.status).toBe(400);
      expect(response.body.error.code).toBe('MESSAGE_TOO_LONG');
    });

    it('should include rate limit headers', async () => {
      const response = await request(app)
        .post('/v1/chat')
        .set('Content-Type', 'application/json')
        .set('Origin', 'http://localhost:5173')
        .send({
          text: 'hello',
          tenantId: 'demo',
          sessionId: 'rate-limit-test',
        });

      expect(response.headers['x-ratelimit-remaining']).toBeDefined();
      expect(response.headers['x-ratelimit-reset']).toBeDefined();
    });
  });


  describe('Request ID', () => {
    it('should include requestId in error responses', async () => {
      const response = await request(app)
        .post('/v1/chat')
        .set('Content-Type', 'application/json')
        .send({
          text: 'hello',
          tenantId: 'nonexistent',
          sessionId: 'test-session',
        });

      expect(response.body.error.requestId).toBeDefined();
      expect(response.body.error.requestId.length).toBeGreaterThan(0);
    });
  });

  describe('Client IP extraction', () => {
    it('should ignore untrusted X-Forwarded-For header', async () => {
      const response = await request(app)
        .post('/v1/chat')
        .set('Content-Type', 'application/json')
        .set('Origin', 'http://localhost:5173')
        .set('X-Forwarded-For', '1.2.3.4, 5.6.7.8')
        .send({
          text: 'hello',
          tenantId: 'demo',
          sessionId: 'ip-test',
        });

      expect(response.status).toBe(503);
    });

    it('should ignore untrusted X-Real-IP header', async () => {
      const response = await request(app)
        .post('/v1/chat')
        .set('Content-Type', 'application/json')
        .set('Origin', 'http://localhost:5173')
        .set('X-Real-IP', '10.0.0.1')
        .send({
          text: 'hello',
          tenantId: 'demo',
          sessionId: 'ip-test-2',
        });

      expect(response.status).toBe(503);
    });
  });

  describe('Versioned API Routes (v1)', () => {
    describe('POST /v1/chat', () => {
      it('should report unavailable provider without an implicit mock', async () => {
        const response = await request(app)
          .post('/v1/chat')
          .set('Content-Type', 'application/json')
          .set('Origin', 'http://localhost:5173')
          .send({
            text: 'hello from v1',
            tenantId: 'demo',
            sessionId: 'test-session-v1',
          });

        expect(response.status).toBe(503);
        expect(response.body.error.code).toBe('LLM_NOT_CONFIGURED');
      });

      it('should return 404 for unknown tenant', async () => {
        const response = await request(app)
          .post('/v1/chat')
          .set('Content-Type', 'application/json')
          .send({
            text: 'hello',
            tenantId: 'nonexistent',
            sessionId: 'test-session',
          });

        expect(response.status).toBe(404);
      });

      it('should reject invalid origin for tenant', async () => {
        const response = await request(app)
          .post('/v1/chat')
          .set('Content-Type', 'application/json')
          .set('Origin', 'http://evil.com')
          .send({
            text: 'hello',
            tenantId: 'demo',
            sessionId: 'test-session',
          });

        expect(response.status).toBe(403);
      });
    });

  });
});

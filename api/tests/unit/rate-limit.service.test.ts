import { describe, it, expect, beforeEach, vi, afterEach } from 'vitest';
import { createRateLimitService } from '../../src/services/rate-limit.service.js';
import type { TenantConfig } from '../../src/types/tenant.js';

const mockTenant: TenantConfig = {
  id: 'test-tenant',
  allowedOrigins: ['http://localhost'],
  brandSettings: {
    name: 'Test Bot',
    tone: 'friendly',
    handoffEmail: 'test@example.com',
  },
  rateLimits: {
    maxMessageLength: 1000,
    messagesPerMinute: 5,
    messagesPerMinutePerIp: 10,
  },
  enabled: true,
  createdAt: '2024-01-01T00:00:00.000Z',
  updatedAt: '2024-01-01T00:00:00.000Z',
};

describe('RateLimitService', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  describe('checkSessionLimit', () => {
    it('should allow requests under the limit', () => {
      const service = createRateLimitService();

      const result = service.checkSessionLimit('session-1', mockTenant);

      expect(result.allowed).toBe(true);
      expect(result.remaining).toBe(4); // 5 - 1
    });

    it('should deny requests over the limit', () => {
      const service = createRateLimitService();

      // Make 5 requests (limit)
      for (let i = 0; i < 5; i++) {
        service.checkSessionLimit('session-1', mockTenant);
      }

      const result = service.checkSessionLimit('session-1', mockTenant);

      expect(result.allowed).toBe(false);
      expect(result.remaining).toBe(0);
    });

    it('should reset after window expires', () => {
      const service = createRateLimitService();

      // Use up limit
      for (let i = 0; i < 5; i++) {
        service.checkSessionLimit('session-1', mockTenant);
      }

      // Advance time past the window
      vi.advanceTimersByTime(60 * 1000 + 1);

      const result = service.checkSessionLimit('session-1', mockTenant);

      expect(result.allowed).toBe(true);
      expect(result.remaining).toBe(4);
    });

    it('should track sessions independently', () => {
      const service = createRateLimitService();

      // Use up limit for session-1
      for (let i = 0; i < 5; i++) {
        service.checkSessionLimit('session-1', mockTenant);
      }

      // session-2 should still work
      const result = service.checkSessionLimit('session-2', mockTenant);

      expect(result.allowed).toBe(true);
    });
  });

  describe('checkIpLimit', () => {
    it('should allow requests under the limit', () => {
      const service = createRateLimitService();

      const result = service.checkIpLimit('192.168.1.1', mockTenant);

      expect(result.allowed).toBe(true);
      expect(result.remaining).toBe(9); // 10 - 1
    });

    it('should deny requests over the limit', () => {
      const service = createRateLimitService();

      // Make 10 requests (limit)
      for (let i = 0; i < 10; i++) {
        service.checkIpLimit('192.168.1.1', mockTenant);
      }

      const result = service.checkIpLimit('192.168.1.1', mockTenant);

      expect(result.allowed).toBe(false);
    });
  });

  describe('checkBothLimits', () => {
    it('should allow when both limits are ok', () => {
      const service = createRateLimitService();

      const result = service.checkBothLimits('session-1', '192.168.1.1', mockTenant);

      expect(result.allowed).toBe(true);
    });

    it('should deny when session limit exceeded', () => {
      const service = createRateLimitService();

      // Use up session limit
      for (let i = 0; i < 5; i++) {
        service.checkBothLimits('session-1', '192.168.1.1', mockTenant);
      }

      const result = service.checkBothLimits('session-1', '192.168.1.1', mockTenant);

      expect(result.allowed).toBe(false);
    });

    it('should return minimum remaining', () => {
      const service = createRateLimitService();

      // Make 3 requests (session: 2 remaining, ip: 7 remaining)
      for (let i = 0; i < 3; i++) {
        service.checkBothLimits('session-1', '192.168.1.1', mockTenant);
      }

      const result = service.checkBothLimits('session-1', '192.168.1.1', mockTenant);

      expect(result.remaining).toBe(1); // session limit (5-4=1) < ip limit (10-4=6)
    });
  });

  describe('cleanup', () => {
    it('should remove expired entries', () => {
      const service = createRateLimitService();

      service.checkSessionLimit('session-1', mockTenant);

      // Advance time past 2x window
      vi.advanceTimersByTime(120 * 1000 + 1);

      service.cleanup();

      // After cleanup, session should start fresh
      const result = service.checkSessionLimit('session-1', mockTenant);

      expect(result.remaining).toBe(4); // Fresh session
    });
  });
});

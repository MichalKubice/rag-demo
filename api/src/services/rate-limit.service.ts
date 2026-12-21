import type { TenantConfig } from '../types/tenant.js';
import { logger } from '../utils/logger.js';

interface RateLimitEntry {
  count: number;
  windowStart: number;
}

export interface RateLimitResult {
  readonly allowed: boolean;
  readonly remaining: number;
  readonly resetAt: number;
}

export interface RateLimitService {
  checkSessionLimit(
    sessionId: string,
    tenant: TenantConfig
  ): RateLimitResult;
  checkIpLimit(
    ip: string,
    tenant: TenantConfig
  ): RateLimitResult;
  checkBothLimits(
    sessionId: string,
    ip: string,
    tenant: TenantConfig
  ): RateLimitResult;
  cleanup(): void;
}

const WINDOW_MS = 60 * 1000;

export function createRateLimitService(): RateLimitService {
  const sessionLimits = new Map<string, RateLimitEntry>();
  const ipLimits = new Map<string, RateLimitEntry>();

  function getOrCreateEntry(
    store: Map<string, RateLimitEntry>,
    key: string
  ): RateLimitEntry {
    const now = Date.now();
    const existing = store.get(key);

    if (!existing || now - existing.windowStart >= WINDOW_MS) {
      const newEntry: RateLimitEntry = {
        count: 0,
        windowStart: now,
      };
      store.set(key, newEntry);
      return newEntry;
    }

    return existing;
  }

  function checkLimit(
    store: Map<string, RateLimitEntry>,
    key: string,
    maxRequests: number
  ): RateLimitResult {
    const entry = getOrCreateEntry(store, key);
    const resetAt = entry.windowStart + WINDOW_MS;

    if (entry.count >= maxRequests) {
      return {
        allowed: false,
        remaining: 0,
        resetAt,
      };
    }

    entry.count += 1;

    return {
      allowed: true,
      remaining: maxRequests - entry.count,
      resetAt,
    };
  }

  return {
    checkSessionLimit(sessionId: string, tenant: TenantConfig): RateLimitResult {
      const key = `${tenant.id}:${sessionId}`;
      return checkLimit(
        sessionLimits,
        key,
        tenant.rateLimits.messagesPerMinute
      );
    },

    checkIpLimit(ip: string, tenant: TenantConfig): RateLimitResult {
      const key = `${tenant.id}:${ip}`;
      return checkLimit(
        ipLimits,
        key,
        tenant.rateLimits.messagesPerMinutePerIp
      );
    },

    checkBothLimits(
      sessionId: string,
      ip: string,
      tenant: TenantConfig
    ): RateLimitResult {
      const sessionResult = this.checkSessionLimit(sessionId, tenant);
      if (!sessionResult.allowed) {
        logger.warn(
          { tenantId: tenant.id },
          'Session rate limit exceeded'
        );
        return sessionResult;
      }

      const ipResult = this.checkIpLimit(ip, tenant);
      if (!ipResult.allowed) {
        logger.warn({ tenantId: tenant.id }, 'IP rate limit exceeded');
        return ipResult;
      }

      return {
        allowed: true,
        remaining: Math.min(sessionResult.remaining, ipResult.remaining),
        resetAt: Math.max(sessionResult.resetAt, ipResult.resetAt),
      };
    },

    cleanup(): void {
      const now = Date.now();

      for (const [key, entry] of sessionLimits) {
        if (now - entry.windowStart >= WINDOW_MS * 2) {
          sessionLimits.delete(key);
        }
      }

      for (const [key, entry] of ipLimits) {
        if (now - entry.windowStart >= WINDOW_MS * 2) {
          ipLimits.delete(key);
        }
      }

      logger.debug('Rate limit stores cleaned up');
    },
  };
}

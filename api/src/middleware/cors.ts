import cors from 'cors';
import type { RequestHandler } from 'express';

const isDevelopment = process.env.NODE_ENV !== 'production';
const skipCorsValidation = process.env.SKIP_CORS_VALIDATION === 'true';

const devOrigins = [
  'http://localhost:5173',
  'http://localhost:3000',
  'http://127.0.0.1:5173',
  'http://127.0.0.1:3000',
];

export function createCorsMiddleware(): RequestHandler {
  return cors({
    origin: isDevelopment && skipCorsValidation ? devOrigins : true,
    credentials: true,
    methods: ['GET', 'POST', 'OPTIONS'],
    allowedHeaders: ['Content-Type', 'Authorization', 'X-Request-ID'],
    exposedHeaders: ['X-Request-ID', 'X-RateLimit-Remaining', 'X-RateLimit-Reset'],
    maxAge: 86400,
  });
}

function matchesWildcardHost(hostname: string, pattern: string): boolean {
  const baseDomain = pattern.slice(2);
  return hostname.endsWith(`.${baseDomain}`) || hostname === baseDomain;
}

function matchesOriginPattern(origin: string, pattern: string): boolean {
  if (origin === pattern) {
    return true;
  }
  if (!pattern.includes('*')) {
    return false;
  }
  try {
    const originUrl = new URL(origin);
    const patternUrl = new URL(pattern.replace('*', 'wildcard-placeholder'));
    if (originUrl.protocol !== patternUrl.protocol || originUrl.port !== patternUrl.port) {
      return false;
    }
    return matchesWildcardHost(originUrl.hostname, patternUrl.hostname.replace('wildcard-placeholder', '*'));
  } catch {
    return false;
  }
}

export function isOriginAllowedForTenant(origin: string, allowedOrigins: readonly string[]): boolean {
  return allowedOrigins.some((pattern) => matchesOriginPattern(origin, pattern));
}

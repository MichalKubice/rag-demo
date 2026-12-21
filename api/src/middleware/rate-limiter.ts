import type { Request, Response, NextFunction, RequestHandler } from 'express';
import type { RateLimitService } from '../services/rate-limit.service.js';
import { AppError } from '../types/error.js';

interface RateLimiterOptions {
  rateLimitService: RateLimitService;
}

interface RequestBody {
  sessionId?: string;
}

export function createRateLimiter(options: RateLimiterOptions): RequestHandler {
  const { rateLimitService } = options;

  return function rateLimiter(
    request: Request,
    reply: Response,
    next: NextFunction
  ): void {
    const tenant = request.tenant;

    if (!tenant) {
      next();
      return;
    }

    const body = request.body as RequestBody | undefined;
    const sessionId = body?.sessionId ?? 'anonymous';
    const clientIp = request.clientIp ?? request.ip ?? '0.0.0.0';

    const result = rateLimitService.checkBothLimits(sessionId, clientIp, tenant);

    reply.set('X-RateLimit-Remaining', result.remaining.toString());
    reply.set('X-RateLimit-Reset', result.resetAt.toString());

    if (!result.allowed) {
      const retryAfter = Math.max(1, Math.min(60, Math.ceil((result.resetAt - Date.now()) / 1000)));
      reply.set('Retry-After', retryAfter.toString());
      next(AppError.rateLimitExceeded());
      return;
    }

    next();
  };
}

import type { Request, Response, NextFunction, RequestHandler } from 'express';
import { AppError } from '../types/error.js';
import { isOriginAllowedForTenant } from './cors.js';
import { logger } from '../utils/logger.js';

const isDevelopment = process.env.NODE_ENV !== 'production';
const skipOriginValidation = process.env.SKIP_ORIGIN_VALIDATION === 'true';

export const originValidator: RequestHandler = (
  request: Request,
  _reply: Response,
  next: NextFunction
): void => {
  const origin = request.headers.origin;

  if (!origin) {
    next();
    return;
  }

  if (isDevelopment && skipOriginValidation) {
    logger.debug({ origin }, 'Origin validation skipped (development mode)');
    next();
    return;
  }

  const tenant = request.tenant;
  if (!tenant) {
    next();
    return;
  }

  const allowedOrigins = tenant.allowedOrigins;

  if (!isOriginAllowedForTenant(origin, allowedOrigins)) {
    logger.warn(
      {
        requestId: request.requestId,
        tenantId: tenant.id,
        origin,
        allowedOrigins,
      },
      'Origin not allowed for tenant'
    );
    next(AppError.originNotAllowed(origin));
    return;
  }

  logger.debug(
    { requestId: request.requestId, tenantId: tenant.id, origin },
    'Origin validated successfully'
  );

  next();
};

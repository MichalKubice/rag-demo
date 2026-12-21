import express, { type Express, type Request, type Response, type NextFunction, type ErrorRequestHandler } from 'express';
import { nanoid } from 'nanoid';

import { env } from './config/env.js';
import { logger } from './utils/logger.js';
import { container } from './container.js';
import './types/express.js';

import { errorHandler } from './middleware/error-handler.js';
import { notFoundHandler } from './middleware/not-found.js';
import { createCorsMiddleware } from './middleware/cors.js';
import { originValidator } from './middleware/origin-validator.js';
import { createRateLimiter } from './middleware/rate-limiter.js';
import { extractClientIp } from './plugins/tenant-loader.js';

import { adminAuth } from './middleware/admin-auth.js';
import { tenantIdSchema } from './schemas/rag.schema.js';
import { AppError } from './types/error.js';
import { createRoutes } from './routes/index.js';
import { demoTenantSchema } from './schemas/sources.schema.js';
import { createStaticRoutes } from './routes/static.route.js';

export interface AppContext {
  app: Express;
  cleanup: () => Promise<void>;
}

export async function createApp(): Promise<AppContext> {
  await container.initialize();

  const tenantService = container.getTenantService();
  const rateLimitService = container.getRateLimitService();

  const app = express();

  app.set('trust proxy', (ip: string, hop: number) => hop === 0 &&
    Boolean(env.TRUSTED_PROXY_PEER) && ip.replace(/^::ffff:/, '') === env.TRUSTED_PROXY_PEER);

  app.use((req: Request, _res: Response, next: NextFunction) => {
    req.requestId = nanoid();
    _res.setHeader("X-Request-Id", req.requestId);
    next();
  });

  app.use((req: Request, res: Response, next: NextFunction) => {
    const startTime = Date.now();

    res.on('finish', () => {
      logger.info(
        {
          requestId: req.requestId,
          method: req.method,
          statusCode: res.statusCode,
          responseTime: Date.now() - startTime,
          tenantId: req.tenant?.id,
        },
        'Request completed'
      );
    });

    next();
  });

  app.use("/admin", adminAuth);
  app.use(express.json({ limit: "64kb" }));

  app.use(extractClientIp);

  app.use(createCorsMiddleware());

  app.use(async (req: Request, _res: Response, next: NextFunction) => {
    try {
      if (req.path.startsWith("/admin/")) {
        next();
        return;
      }
      const sourcePath = req.path.match(/^\/v1\/sources\/([^/]+)(?:\/|$)/i);
      if (sourcePath) {
        _res.setHeader('Cache-Control', 'no-store');
        const sourceTenant = decodeURIComponent(sourcePath[1] ?? '');
        if (!demoTenantSchema.safeParse(sourceTenant).success) {
          throw new AppError('NOT_FOUND', 'Published source is unavailable', 404);
        }
        req.tenant = await tenantService.getTenant(sourceTenant);
        next();
        return;
      }
      const body = req.body as { tenantId?: string } | undefined;
      const tenantId = body?.tenantId;

      if (tenantId === undefined) {
        next();
        return;
      }

      if (!tenantIdSchema.safeParse(tenantId).success) {
        throw AppError.validationError("Invalid tenant ID");
      }
      const tenant = await tenantService.getTenant(tenantId);
      req.tenant = tenant;
      logger.debug(
        { requestId: req.requestId, tenantId },
        'Tenant loaded for request'
      );
      next();
    } catch (error) {
      next(error);
    }
  });

  app.use(originValidator);

  app.use(createRateLimiter({ rateLimitService }));

  const routes = createRoutes();
  app.use(routes);
  app.use(createStaticRoutes());

  app.use(notFoundHandler);

  app.use(errorHandler as ErrorRequestHandler);

  const cleanup = () => {
    return container.cleanup();
  };

  return { app, cleanup };
}

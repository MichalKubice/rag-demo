import { Router } from 'express';
import { container } from '../container.js';
import { tenantIdSchema } from '../schemas/rag.schema.js';
import { AppError } from '../types/error.js';

export function createAdminRoute(): Router {
  const router = Router();
  router.param('tenantId', async (req, _res, next, id: string) => {
    try {
      if (!tenantIdSchema.safeParse(id).success) {
        throw AppError.validationError('Invalid tenant ID');
      }
      req.tenant = await container.getTenantService().getTenant(id);
      next();
    } catch (error) {
      next(error);
    }
  });

  router.get('/admin/index/:tenantId/status', async (req, res, next) => {
    try {
      const service = container.getRagService();
      if (!service) {
        throw AppError.llmNotConfigured();
      }
      res.json(await service.getIndexStatus(req.tenant!.id, req.requestId));
    } catch (error) {
      next(error);
    }
  });

  router.post('/admin/cache/:tenantId/invalidate', async (req, res, next) => {
    try {
      const service = container.getRagService();
      if (!service) {
        throw AppError.llmNotConfigured();
      }
      await service.invalidateCache(req.tenant!.id, req.requestId);
      res.json({ tenantId: req.tenant!.id, message: 'Cache invalidated' });
    } catch (error) {
      next(error);
    }
  });
  return router;
}

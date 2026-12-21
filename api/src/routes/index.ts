import { Router } from 'express';
import { container } from '../container.js';
import { healthRoute } from './health.route.js';
import { createChatRoute } from './chat.route.js';
import { createAdminRoute } from './admin.route.js';
import { createSourcesRoute } from './sources.route.js';

export function createRoutes(): Router {
  const router = Router();

  const chatService = container.getChatService();

  router.use(healthRoute);

  router.use(createAdminRoute());

  const v1Router = Router();
  v1Router.use(createSourcesRoute(container.getRagService()));
  v1Router.use(createChatRoute({ chatService }));
  router.use('/v1', v1Router);

  return router;
}

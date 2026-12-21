import { Router, static as serveStatic } from 'express';
import { fileURLToPath } from 'node:url';
import { resolve } from 'node:path';

export function createStaticRoutes(): Router {
  const router = Router({ strict: true });
  const root = fileURLToPath(new URL('../../../widget/', import.meta.url));
  const send = (file: string) => (_request: import('express').Request, response: import('express').Response,
    next: import('express').NextFunction) => {
    response.sendFile(resolve(root, file), (error) => {
      if (error) {
        next(error);
      }
    });
  };
  router.get('/demo', (_request, response) => response.redirect(308, '/demo/'));
  router.get('/demo/', send('dist-demo/index.html'));
  router.use('/demo/assets', serveStatic(resolve(root, 'dist-demo/assets'), { index: false, dotfiles: 'deny' }));
  router.get('/widget.js', send('dist/widget.js'));
  router.get('/embed', (_request, response) => response.redirect(308, '/embed/'));
  router.get('/embed/', send('dist-demo/embed.html'));
  return router;
}

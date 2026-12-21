import type { Request, Response, RequestHandler, NextFunction } from 'express';
import { access } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { container } from '../container.js';
import { AppError } from '../types/error.js';
import type { HealthResponse } from '../types/api.js';

const startTime = Date.now();
const version = '0.1.0';

export const healthController: RequestHandler = (
  _request: Request,
  reply: Response
): void => {
  const response: HealthResponse = {
    status: 'healthy',
    timestamp: new Date().toISOString(),
    version,
    uptime: Math.floor((Date.now() - startTime) / 1000),
  };

  reply.status(200).json(response);
};

export const readyController: RequestHandler = async (request: Request, reply: Response, next: NextFunction) => {
  reply.set('Cache-Control', 'no-store');
  try {
    await container.getQuotaService().check();
    for (const asset of ['dist/widget.js', 'dist-demo/index.html', 'dist-demo/embed.html']) {
      await access(fileURLToPath(new URL(`../../../widget/${asset}`, import.meta.url)));
    }
    const rag = container.getRagService();
    if (!rag?.checkReady) { throw AppError.serviceUnavailable('RAG service is unavailable'); }
    await rag.checkReady(request.requestId);
    reply.status(200).json({ status: 'ready', timestamp: new Date().toISOString() });
  } catch {
    next(AppError.serviceUnavailable('Service is not ready'));
  }
};

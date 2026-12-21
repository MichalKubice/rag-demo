import { Router } from 'express';
import { healthController, readyController } from '../controllers/health.controller.js';

export const healthRoute = Router();

healthRoute.get('/health', healthController);
healthRoute.get('/ready', readyController);

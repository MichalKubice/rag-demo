import type { Request, Response, NextFunction } from 'express';
import type { TenantConfig } from './tenant.js';

declare global {
  // eslint-disable-next-line @typescript-eslint/no-namespace
  namespace Express {
    interface Request {
      requestId: string;
      tenant?: TenantConfig;
      clientIp?: string;
    }
  }
}

export interface AppRequest extends Request {
  requestId: string;
  tenant?: TenantConfig;
  clientIp?: string;
}

export type RequestWithTenant = AppRequest & {
  tenant: TenantConfig;
};

export type Middleware = (
  req: Request,
  res: Response,
  next: NextFunction
) => void | Promise<void>;

export type ErrorMiddleware = (
  error: Error,
  req: Request,
  res: Response,
  next: NextFunction
) => void;

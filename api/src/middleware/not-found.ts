import type { Request, Response, NextFunction } from 'express';
import { AppError } from '../types/error.js';

export function notFoundHandler(
  request: Request,
  _response: Response,
  next: NextFunction
): void {
  const path = `${request.method} ${request.path}`;
  next(AppError.notFound(path));
}

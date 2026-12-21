import { timingSafeEqual } from 'node:crypto';
import type { RequestHandler } from 'express';
import { env } from '../config/env.js';
import { AppError, ErrorCodes } from '../types/error.js';

export const adminAuth: RequestHandler = (req, res, next) => {
  const expected = env.ADMIN_TOKEN;
  const supplied = req.headers.authorization;
  const actual = supplied?.startsWith('Bearer ') ? supplied.slice(7) : '';
  if (!expected || Buffer.byteLength(actual) !== Buffer.byteLength(expected)
    || !timingSafeEqual(Buffer.from(actual), Buffer.from(expected))) {
    res.setHeader('WWW-Authenticate', 'Bearer');
    next(new AppError(ErrorCodes.UNAUTHORIZED, 'Authentication required', 401));
    return;
  }
  if (env.PUBLIC_MODE && req.method !== 'GET' && req.method !== 'HEAD' && req.method !== 'OPTIONS') {
    next(new AppError(ErrorCodes.FORBIDDEN, 'Admin mutations are disabled in public mode', 403));
    return;
  }
  next();
};

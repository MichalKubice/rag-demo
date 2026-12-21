import type { Request, Response, NextFunction, RequestHandler } from 'express';

export const extractClientIp: RequestHandler = (
  request: Request,
  _reply: Response,
  next: NextFunction
): void => {
  request.clientIp = request.ip ?? request.socket.remoteAddress ?? '0.0.0.0';
  next();
};

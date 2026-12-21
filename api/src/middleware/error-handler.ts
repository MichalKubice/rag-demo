import type { Request, Response, NextFunction } from 'express';
import { AppError, ErrorCodes, type ValidationDetail } from '../types/error.js';
import type { ApiErrorResponse } from '../types/api.js';
import { logger } from '../utils/logger.js';

interface AppErrorWithDetails extends AppError {
  readonly details?: readonly ValidationDetail[];
}

export function errorHandler(
  error: Error | AppError,
  request: Request,
  reply: Response,
  _next: NextFunction
): void {
  const requestId = request.requestId ?? 'unknown';
  const bodyError = error as Error & { type?: string };
  if (bodyError.type === 'entity.too.large') {
    error = new AppError(ErrorCodes.PAYLOAD_TOO_LARGE, 'Request body exceeds 64 KiB', 413);
  } else if (bodyError.type === 'entity.parse.failed') {
    error = AppError.validationError('Invalid JSON body');
  }

  if (error instanceof AppError) {
    const errorWithDetails = error as AppErrorWithDetails;

    logger.warn(
      {
        requestId,
        code: error.code,
        statusCode: error.statusCode,
      },
      'Application error'
    );

    const response: ApiErrorResponse = {
      error: {
        code: error.code,
        message: error.message,
        requestId,
        ...(errorWithDetails.details && { details: errorWithDetails.details }),
      },
    };

    const retryAfter = (error as AppError & { retryAfter?: number }).retryAfter;
    if (retryAfter !== undefined) { reply.set("Retry-After", String(Math.max(1, Math.min(86400, Math.ceil(retryAfter))))); }
    reply.status(error.statusCode).json(response);
    return;
  }

  logger.error(
    {
      requestId,
      code: "INTERNAL_ERROR",
    },
    'Unexpected error'
  );

  const response: ApiErrorResponse = {
    error: {
      code: ErrorCodes.INTERNAL_ERROR,
      message: 'An unexpected error occurred',
      requestId,
    },
  };

  reply.status(500).json(response);
}

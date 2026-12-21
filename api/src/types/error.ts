export const ErrorCodes = {
  UNAUTHORIZED: 'UNAUTHORIZED',
  FORBIDDEN: 'FORBIDDEN',
  UPSTREAM_TIMEOUT: 'UPSTREAM_TIMEOUT',
  PAYLOAD_TOO_LARGE: 'PAYLOAD_TOO_LARGE',
  TENANT_NOT_FOUND: 'TENANT_NOT_FOUND',
  TENANT_DISABLED: 'TENANT_DISABLED',
  ORIGIN_NOT_ALLOWED: 'ORIGIN_NOT_ALLOWED',
  RATE_LIMIT_EXCEEDED: 'RATE_LIMIT_EXCEEDED',
  VALIDATION_ERROR: 'VALIDATION_ERROR',
  MESSAGE_TOO_LONG: 'MESSAGE_TOO_LONG',
  INTERNAL_ERROR: 'INTERNAL_ERROR',
  NOT_FOUND: 'NOT_FOUND',
  LLM_API_ERROR: 'LLM_API_ERROR',
  LLM_NOT_CONFIGURED: 'LLM_NOT_CONFIGURED',
  SERVICE_UNAVAILABLE: 'SERVICE_UNAVAILABLE',
} as const;

export type ErrorCode = (typeof ErrorCodes)[keyof typeof ErrorCodes];

export interface ValidationDetail {
  readonly field: string;
  readonly message: string;
  readonly code: string;
}

export class AppError extends Error {
  readonly code: ErrorCode;
  readonly statusCode: number;
  readonly isOperational: boolean;

  constructor(
    code: ErrorCode,
    message: string,
    statusCode: number = 400,
    isOperational: boolean = true
  ) {
    super(message);
    this.code = code;
    this.statusCode = statusCode;
    this.isOperational = isOperational;
    this.name = 'AppError';
    Error.captureStackTrace(this, this.constructor);
  }

  static tenantNotFound(tenantId: string): AppError {
    return new AppError(
      ErrorCodes.TENANT_NOT_FOUND,
      `Tenant '${tenantId}' not found`,
      404
    );
  }

  static tenantDisabled(tenantId: string): AppError {
    return new AppError(
      ErrorCodes.TENANT_DISABLED,
      `Tenant '${tenantId}' is disabled`,
      403
    );
  }

  static originNotAllowed(origin: string): AppError {
    return new AppError(
      ErrorCodes.ORIGIN_NOT_ALLOWED,
      `Origin '${origin}' is not allowed`,
      403
    );
  }

  static rateLimitExceeded(): AppError {
    return new AppError(
      ErrorCodes.RATE_LIMIT_EXCEEDED,
      'Rate limit exceeded. Please try again later.',
      429
    );
  }

  static validationError(message: string, details?: readonly ValidationDetail[]): AppError {
    const error = new AppError(ErrorCodes.VALIDATION_ERROR, message, 400);
    if (details) {
      (error as AppError & { details: readonly ValidationDetail[] }).details = details;
    }
    return error;
  }

  static messageTooLong(maxLength: number): AppError {
    return new AppError(
      ErrorCodes.MESSAGE_TOO_LONG,
      `Message exceeds maximum length of ${maxLength} characters`,
      400
    );
  }

  static internalError(): AppError {
    return new AppError(
      ErrorCodes.INTERNAL_ERROR,
      'An unexpected error occurred',
      500,
      false
    );
  }

  static notFound(_path: string): AppError {
    return new AppError(
      ErrorCodes.NOT_FOUND,
      'Endpoint not found',
      404
    );
  }

  static llmNotConfigured(): AppError {
    return new AppError(
      ErrorCodes.LLM_NOT_CONFIGURED,
      'AI service is not configured. Please contact support.',
      503
    );
  }

  static llmApiError(userMessage: string): AppError {
    return new AppError(
      ErrorCodes.LLM_API_ERROR,
      userMessage,
      502
    );
  }

  static upstreamTimeout(): AppError {
    return new AppError(ErrorCodes.UPSTREAM_TIMEOUT, 'RAG request timed out', 504);
  }

  static serviceUnavailable(userMessage: string): AppError {
    return new AppError(
      ErrorCodes.SERVICE_UNAVAILABLE,
      userMessage,
      503
    );
  }
}

export function serializeError(error: unknown): Record<string, unknown> {
  if (error instanceof AppError) {
    return {
      name: error.name,
      code: error.code,
      message: error.message,
      statusCode: error.statusCode,
      isOperational: error.isOperational,
      stack: error.stack,
    };
  }

  if (error instanceof Error) {
    return {
      name: error.name,
      message: error.message,
      stack: error.stack,
      ...(error.cause ? { cause: serializeError(error.cause) } : {}),
    };
  }

  return { value: String(error) };
}

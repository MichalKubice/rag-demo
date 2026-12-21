import { describe, it, expect } from 'vitest';
import { AppError, ErrorCodes } from '../../src/types/error.js';

describe('AppError', () => {
  describe('constructor', () => {
    it('should create an error with required properties', () => {
      const error = new AppError(ErrorCodes.VALIDATION_ERROR, 'Test message', 400);

      expect(error.code).toBe(ErrorCodes.VALIDATION_ERROR);
      expect(error.message).toBe('Test message');
      expect(error.statusCode).toBe(400);
      expect(error.isOperational).toBe(true);
      expect(error.name).toBe('AppError');
    });

    it('should default to isOperational true', () => {
      const error = new AppError(ErrorCodes.VALIDATION_ERROR, 'Test', 400);
      expect(error.isOperational).toBe(true);
    });

    it('should allow setting isOperational to false', () => {
      const error = new AppError(ErrorCodes.INTERNAL_ERROR, 'Test', 500, false);
      expect(error.isOperational).toBe(false);
    });
  });

  describe('static factory methods', () => {
    it('tenantNotFound should create correct error', () => {
      const error = AppError.tenantNotFound('test-tenant');

      expect(error.code).toBe(ErrorCodes.TENANT_NOT_FOUND);
      expect(error.message).toBe("Tenant 'test-tenant' not found");
      expect(error.statusCode).toBe(404);
    });

    it('tenantDisabled should create correct error', () => {
      const error = AppError.tenantDisabled('disabled-tenant');

      expect(error.code).toBe(ErrorCodes.TENANT_DISABLED);
      expect(error.message).toBe("Tenant 'disabled-tenant' is disabled");
      expect(error.statusCode).toBe(403);
    });

    it('originNotAllowed should create correct error', () => {
      const error = AppError.originNotAllowed('http://evil.com');

      expect(error.code).toBe(ErrorCodes.ORIGIN_NOT_ALLOWED);
      expect(error.message).toBe("Origin 'http://evil.com' is not allowed");
      expect(error.statusCode).toBe(403);
    });

    it('rateLimitExceeded should create correct error', () => {
      const error = AppError.rateLimitExceeded();

      expect(error.code).toBe(ErrorCodes.RATE_LIMIT_EXCEEDED);
      expect(error.statusCode).toBe(429);
    });

    it('validationError should create correct error', () => {
      const error = AppError.validationError('Invalid input');

      expect(error.code).toBe(ErrorCodes.VALIDATION_ERROR);
      expect(error.message).toBe('Invalid input');
      expect(error.statusCode).toBe(400);
    });

    it('messageTooLong should create correct error', () => {
      const error = AppError.messageTooLong(500);

      expect(error.code).toBe(ErrorCodes.MESSAGE_TOO_LONG);
      expect(error.message).toBe('Message exceeds maximum length of 500 characters');
      expect(error.statusCode).toBe(400);
    });

    it('internalError should create correct error', () => {
      const error = AppError.internalError();

      expect(error.code).toBe(ErrorCodes.INTERNAL_ERROR);
      expect(error.statusCode).toBe(500);
      expect(error.isOperational).toBe(false);
    });

  });
});

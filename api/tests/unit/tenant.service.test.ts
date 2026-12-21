import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { createTenantService } from '../../src/services/tenant.service.js';
import type { TenantRepository } from '../../src/repositories/tenant.repository.js';
import type { TenantConfig } from '../../src/types/tenant.js';
import { AppError, ErrorCodes } from '../../src/types/error.js';

const mockTenant: TenantConfig = {
  id: 'test-tenant',
  allowedOrigins: ['http://localhost'],
  brandSettings: {
    name: 'Test Bot',
    tone: 'friendly',
    handoffEmail: 'test@example.com',
  },
  rateLimits: {
    maxMessageLength: 1000,
    messagesPerMinute: 10,
    messagesPerMinutePerIp: 30,
  },
  enabled: true,
  createdAt: '2024-01-01T00:00:00.000Z',
  updatedAt: '2024-01-01T00:00:00.000Z',
};

const disabledTenant: TenantConfig = {
  ...mockTenant,
  id: 'disabled-tenant',
  enabled: false,
};

describe('TenantService', () => {
  let mockRepository: TenantRepository;

  beforeEach(() => {
    vi.useFakeTimers();
    mockRepository = {
      findById: vi.fn(),
      findAll: vi.fn(),
    };
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  describe('getTenant', () => {
    it('should return tenant when found and enabled', async () => {
      vi.mocked(mockRepository.findById).mockResolvedValue(mockTenant);

      const service = createTenantService(mockRepository);
      const result = await service.getTenant('test-tenant');

      expect(result).toEqual(mockTenant);
      expect(mockRepository.findById).toHaveBeenCalledWith('test-tenant');
    });

    it('should throw when tenant not found', async () => {
      vi.mocked(mockRepository.findById).mockResolvedValue(null);

      const service = createTenantService(mockRepository);

      await expect(service.getTenant('unknown')).rejects.toThrow(AppError);
      await expect(service.getTenant('nonexistent')).rejects.toMatchObject({
        code: ErrorCodes.TENANT_NOT_FOUND,
      });
    });

    it('should throw when tenant is disabled', async () => {
      vi.mocked(mockRepository.findById).mockResolvedValue(disabledTenant);

      const service = createTenantService(mockRepository);

      await expect(service.getTenant('disabled-tenant')).rejects.toThrow(AppError);
      await expect(service.getTenant('disabled-tenant')).rejects.toMatchObject({
        code: ErrorCodes.TENANT_DISABLED,
      });
    });

    it('should read current access policy for every request', async () => {
      vi.mocked(mockRepository.findById).mockResolvedValue(mockTenant);

      const service = createTenantService(mockRepository);

      await service.getTenant('test-tenant');
      await service.getTenant('test-tenant');

      expect(mockRepository.findById).toHaveBeenCalledTimes(2);
    });

    it('should refresh cache after TTL', async () => {
      vi.mocked(mockRepository.findById).mockResolvedValue(mockTenant);

      const service = createTenantService(mockRepository);

      await service.getTenant('test-tenant');

      // Advance past cache TTL (1 minute)
      vi.advanceTimersByTime(61 * 1000);

      await service.getTenant('test-tenant');

      expect(mockRepository.findById).toHaveBeenCalledTimes(2);
    });
  });

  describe('getTenantOrNull', () => {
    it('should return tenant when found', async () => {
      vi.mocked(mockRepository.findById).mockResolvedValue(mockTenant);

      const service = createTenantService(mockRepository);
      const result = await service.getTenantOrNull('test-tenant');

      expect(result).toEqual(mockTenant);
    });

    it('should return null when tenant not found', async () => {
      vi.mocked(mockRepository.findById).mockResolvedValue(null);

      const service = createTenantService(mockRepository);
      const result = await service.getTenantOrNull('unknown');

      expect(result).toBeNull();
    });

    it('should return null when tenant is disabled', async () => {
      vi.mocked(mockRepository.findById).mockResolvedValue(disabledTenant);

      const service = createTenantService(mockRepository);
      const result = await service.getTenantOrNull('disabled-tenant');

      expect(result).toBeNull();
    });

    it('should rethrow non-AppError errors', async () => {
      const dbError = new Error('Database connection failed');
      vi.mocked(mockRepository.findById).mockRejectedValue(dbError);

      const service = createTenantService(mockRepository);

      await expect(service.getTenantOrNull('test-tenant')).rejects.toThrow(
        'Database connection failed'
      );
    });
  });

  describe('clearCache', () => {
    it('should clear all cached tenants', async () => {
      vi.mocked(mockRepository.findById).mockResolvedValue(mockTenant);

      const service = createTenantService(mockRepository);

      await service.getTenant('test-tenant');
      service.clearCache();
      await service.getTenant('test-tenant');

      expect(mockRepository.findById).toHaveBeenCalledTimes(2);
    });
  });
});

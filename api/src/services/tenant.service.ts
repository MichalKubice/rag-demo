import type { TenantConfig } from '../types/tenant.js';
import type { TenantRepository } from '../repositories/tenant.repository.js';
import { AppError } from '../types/error.js';
import { tenantIdSchema } from '../schemas/rag.schema.js';

export interface TenantService {
  getTenant(id: string): Promise<TenantConfig>;
  getTenantOrNull(id: string): Promise<TenantConfig | null>;
  clearCache(): void;
}

export function createTenantService(repository: TenantRepository): TenantService {
  return {
    async getTenant(id: string): Promise<TenantConfig> {
      if (!tenantIdSchema.safeParse(id).success) {
        throw AppError.validationError('Invalid tenant ID');
      }
      // Access policy is read on every request so disabling a tenant takes effect on cache hits too.
      const tenant = await repository.findById(id);
      if (!tenant) {
        throw AppError.tenantNotFound(id);
      }
      if (tenant.id !== id) {
        throw AppError.internalError();
      }
      if (tenant.enabled !== true) {
        throw AppError.tenantDisabled(id);
      }
      return tenant;
    },
    async getTenantOrNull(id: string): Promise<TenantConfig | null> {
      try {
        return await this.getTenant(id);
      } catch (error) {
        if (error instanceof AppError) {
          return null;
        }
        throw error;
      }
    },
    clearCache(): void {},
  };
}

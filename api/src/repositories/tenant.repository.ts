import { readFile, readdir } from 'node:fs/promises';
import { join } from 'node:path';
import type { TenantConfig } from '../types/tenant.js';
import { tenantIdSchema } from '../schemas/rag.schema.js';
import { AppError } from '../types/error.js';
import { env } from '../config/env.js';
import { logger } from '../utils/logger.js';

export interface TenantRepository {
  findById(id: string): Promise<TenantConfig | null>;
  findAll(): Promise<TenantConfig[]>;
}

function getTenantPath(tenantId: string): string {
  if (!tenantIdSchema.safeParse(tenantId).success) {
    throw AppError.validationError('Invalid tenant ID');
  }
  return join(env.DATA_DIR, 'tenants', `${tenantId}.json`);
}

async function loadTenantFile(filePath: string): Promise<TenantConfig | null> {
  try {
    logger.debug({ filePath }, 'Attempting to load tenant file');
    const content = await readFile(filePath, 'utf-8');
    return JSON.parse(content) as TenantConfig;
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') {
      logger.debug({ filePath }, 'Tenant file not found');
      return null;
    }
    logger.error({ error, filePath }, 'Failed to load tenant file');
    throw error;
  }
}

export function createTenantRepository(): TenantRepository {
  return {
    async findById(id: string): Promise<TenantConfig | null> {
      const filePath = getTenantPath(id);
      return loadTenantFile(filePath);
    },

    async findAll(): Promise<TenantConfig[]> {
      const tenantsDir = join(env.DATA_DIR, 'tenants');

      try {
        const files = await readdir(tenantsDir);
        const jsonFiles = files.filter((f) => f.endsWith('.json'));

        const tenants: TenantConfig[] = [];
        for (const file of jsonFiles) {
          const tenant = await loadTenantFile(join(tenantsDir, file));
          if (tenant) {
            tenants.push(tenant);
          }
        }

        return tenants;
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code === 'ENOENT') {
          return [];
        }
        throw error;
      }
    },
  };
}

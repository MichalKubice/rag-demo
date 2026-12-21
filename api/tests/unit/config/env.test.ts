/**
 * Tests for environment configuration validation
 */

import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import { clearEnvCache } from '../../../src/config/env.js';

describe('env configuration', () => {
  const originalEnv = process.env;

  beforeEach(() => {
    process.env = { ...originalEnv };
    clearEnvCache();
  });

  afterEach(() => {
    process.env = originalEnv;
    clearEnvCache();
  });

  describe('existing environment variables', () => {
    it('should maintain compatibility with existing PORT variable', async () => {
      process.env.PORT = '4000';
      const { env } = await import('../../../src/config/env.js');
      expect(env.PORT).toBe(4000);
    });


    it('should maintain compatibility with DATA_DIR', async () => {
      process.env.DATA_DIR = './custom-data';
      const { env } = await import('../../../src/config/env.js');
      expect(env.DATA_DIR).toBe('./custom-data');
    });
  });

});

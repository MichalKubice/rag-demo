import { join } from 'node:path';
import { mkdtempSync, mkdirSync, copyFileSync } from 'node:fs';
import { tmpdir } from 'node:os';

// Set environment variables before any module imports
const testDataDir = mkdtempSync(join(tmpdir(), 'rag-api-tests-'));
mkdirSync(join(testDataDir, 'tenants'));
copyFileSync(join(process.cwd(), 'tests/fixtures/contracts/tenant.json'), join(testDataDir, 'tenants/demo.json'));
process.env['DATA_DIR'] = testDataDir;
process.env['QUOTA_DIR'] = join(testDataDir, 'quota');
process.env['NODE_ENV'] = 'test';
process.env['LOG_LEVEL'] = 'error';
process.env['MOCK_LLM'] = 'true';
process.env['MOCK_EMBEDDINGS'] = 'true';

// Global fetch guard to prevent accidental real API calls during tests
const BLOCKED_DOMAINS: readonly string[] = [
  'api.openai.com',
  'api.anthropic.com',
];

const originalFetch = globalThis.fetch;

globalThis.fetch = async (
  input: RequestInfo | URL,
  init?: RequestInit
): Promise<Response> => {
  const getUrl = (requestInput: RequestInfo | URL): URL => {
    if (typeof requestInput === 'string') {
      return new URL(requestInput);
    }
    if (requestInput instanceof URL) {
      return requestInput;
    }
    return new URL(requestInput.url);
  };

  const url = getUrl(input);

  if (BLOCKED_DOMAINS.includes(url.hostname)) {
    throw new Error(
      `Test attempted to call blocked domain: ${url.hostname}. Use mocks instead.`
    );
  }

  return originalFetch(input, init);
};

// Clear env cache to ensure test env vars are picked up
import { clearEnvCache } from '../src/config/env.js';
clearEnvCache();

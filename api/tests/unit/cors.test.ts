import { describe, it, expect } from 'vitest';
import { isOriginAllowedForTenant } from '../../src/middleware/cors.js';

describe('isOriginAllowedForTenant', () => {
  it('allows an exact origin including port', () => {
    expect(isOriginAllowedForTenant('http://localhost:3000', ['http://localhost:3000'])).toBe(true);
  });

  it('does not match a different port or scheme', () => {
    expect(isOriginAllowedForTenant('http://localhost:3001', ['http://localhost:3000'])).toBe(false);
    expect(isOriginAllowedForTenant('http://example.com', ['https://example.com'])).toBe(false);
  });

  it('denies a non-matching origin', () => {
    expect(isOriginAllowedForTenant('http://evil.com', ['http://localhost:3000'])).toBe(false);
  });

  it('allows wildcard subdomains and the base domain on the same scheme', () => {
    const allowed = ['https://*.example.com'];
    expect(isOriginAllowedForTenant('https://api.example.com', allowed)).toBe(true);
    expect(isOriginAllowedForTenant('https://api.staging.example.com', allowed)).toBe(true);
    expect(isOriginAllowedForTenant('https://example.com', allowed)).toBe(true);
    expect(isOriginAllowedForTenant('http://api.example.com', allowed)).toBe(false);
    expect(isOriginAllowedForTenant('https://example.org', allowed)).toBe(false);
  });

  it('rejects hostname-only patterns', () => {
    expect(isOriginAllowedForTenant('http://localhost', ['localhost'])).toBe(false);
  });

  it('handles an invalid origin and an empty list', () => {
    expect(isOriginAllowedForTenant('not-a-valid-url', ['https://*.example.com'])).toBe(false);
    expect(isOriginAllowedForTenant('http://localhost', [])).toBe(false);
  });
});

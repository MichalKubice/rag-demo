import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import {
  getWidgetConfigFromScriptTag,
  buildApiUrl,
  findWidgetScript,
  validateApiUrl,
} from './widget-config.js';

describe('getWidgetConfigFromScriptTag', () => {
  let mockScript: HTMLScriptElement;

  beforeEach(() => {
    mockScript = document.createElement('script');
    mockScript.setAttribute('data-tenant', 'demo');
    document.body.appendChild(mockScript);
  });

  afterEach(() => {
    mockScript.remove();
  });

  it('should extract tenant from data-tenant attribute', () => {
    const config = getWidgetConfigFromScriptTag(mockScript);
    expect(config.tenantId).toBe('demo');
  });

  it('should extract api URL from data-api attribute', () => {
    mockScript.setAttribute('data-api', 'https://api.example.com');
    const config = getWidgetConfigFromScriptTag(mockScript);
    expect(config.apiBaseUrl).toBe('https://api.example.com');
  });

  it('should use default api URL for local env when data-api not provided', () => {
    mockScript.setAttribute('data-env', 'local');
    const config = getWidgetConfigFromScriptTag(mockScript);
    expect(config.apiBaseUrl).toBe('http://localhost:3000');
  });

  it('should use production default when no env specified', () => {
    const config = getWidgetConfigFromScriptTag(mockScript);
    expect(config.env).toBe('production');
  });

  it('should throw error when tenant is missing', () => {
    mockScript.removeAttribute('data-tenant');
    expect(() => getWidgetConfigFromScriptTag(mockScript)).toThrow(
      'Missing required data-tenant'
    );
  });

  it('should throw error when script is null', () => {
    expect(() => getWidgetConfigFromScriptTag(null)).toThrow(
      'Script element not found'
    );
  });

  it('should extract env from data-env attribute', () => {
    mockScript.setAttribute('data-env', 'staging');
    const config = getWidgetConfigFromScriptTag(mockScript);
    expect(config.env).toBe('staging');
  });

  it('should default env to production', () => {
    const config = getWidgetConfigFromScriptTag(mockScript);
    expect(config.env).toBe('production');
  });

  it('uses the current origin in staging without an explicit API', () => {
    mockScript.setAttribute('data-env', 'staging');
    const config = getWidgetConfigFromScriptTag(mockScript);
    expect(config.apiBaseUrl).toBe(window.location.origin);
  });
});

describe('buildApiUrl', () => {
  it('should build correct URL for chat endpoint', () => {
    const url = buildApiUrl('https://api.example.com', '/v1/chat');
    expect(url).toBe('https://api.example.com/v1/chat');
  });

  it('should handle base URL with trailing slash', () => {
    const url = buildApiUrl('https://api.example.com/', '/v1/chat');
    expect(url).toBe('https://api.example.com/v1/chat');
  });

  it('should handle path without leading slash', () => {
    const url = buildApiUrl('https://api.example.com', 'v1/chat');
    expect(url).toBe('https://api.example.com/v1/chat');
  });

  it('should handle both trailing and leading slash', () => {
    const url = buildApiUrl('https://api.example.com/', '/v1/chat');
    expect(url).toBe('https://api.example.com/v1/chat');
  });

  it('should handle localhost URL', () => {
    const url = buildApiUrl('http://localhost:3000', '/v1/chat');
    expect(url).toBe('http://localhost:3000/v1/chat');
  });
});

describe('findWidgetScript', () => {
  afterEach(() => {
    const scripts = document.querySelectorAll('script[data-tenant]');
    scripts.forEach((s) => s.remove());
  });

  it('should return null when no script with data-tenant exists', () => {
    const result = findWidgetScript();
    expect(result).toBeNull();
  });

  it('should find script with data-tenant attribute', () => {
    const script = document.createElement('script');
    script.setAttribute('data-tenant', 'test');
    document.body.appendChild(script);

    const result = findWidgetScript();
    expect(result).toBe(script);
  });

  it('should return first script when multiple exist', () => {
    const script1 = document.createElement('script');
    script1.setAttribute('data-tenant', 'first');
    document.body.appendChild(script1);

    const script2 = document.createElement('script');
    script2.setAttribute('data-tenant', 'second');
    document.body.appendChild(script2);

    const result = findWidgetScript();
    expect(result).toBe(script1);
  });
});


describe('explicit API origin admission', () => {
  it.each(['https://user:secret@example.com', 'https://example.com/path', 'https://example.com/?tenant=demo',
    'https://example.com/#fragment', 'http://remote.example', 'javascript:alert(1)'])('rejects unsafe/non-origin configuration %s', (value) => {
    expect(() => validateApiUrl(value)).toThrow();
  });
  it('uses this page origin and admits configured HTTPS/loopback origins only', () => {
    expect(validateApiUrl('')).toBe(window.location.origin);
    expect(validateApiUrl('https://example.com/')).toBe('https://example.com');
    expect(validateApiUrl('http://127.0.0.1:9876')).toBe('http://127.0.0.1:9876');
  });
});

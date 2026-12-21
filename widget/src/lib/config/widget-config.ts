export type Environment = 'local' | 'staging' | 'production';

export interface WidgetConfig {
  readonly tenantId: string;
  readonly apiBaseUrl: string;
  readonly env: Environment;
}

export function validateApiUrl(value: string): string {
  const url = new URL(value || window.location.origin, window.location.origin);
  const loopback = ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname);
  if ((url.protocol !== 'https:' && !(url.protocol === 'http:' && loopback)) || url.username || url.password ||
      url.search || url.hash || (url.pathname !== '/' && url.pathname !== '')) {
    throw new Error('[ChatWidget] API must be an HTTPS origin or a local HTTP origin');
  }
  return url.origin;
}

export function getWidgetConfigFromScriptTag(
  script: HTMLScriptElement | null
): WidgetConfig {
  if (!script) {
    throw new Error('[ChatWidget] Script element not found');
  }

  const tenantId = script.dataset.tenant;
  if (!tenantId) {
    throw new Error('[ChatWidget] Missing required data-tenant attribute');
  }
  if (!/^[a-zA-Z0-9_-]{1,64}$/.test(tenantId)) {
    throw new Error('[ChatWidget] Invalid data-tenant attribute');
  }

  const environment = script.dataset.env ?? 'production';
  if (environment !== 'local' && environment !== 'staging' && environment !== 'production') {
    throw new Error('[ChatWidget] Invalid data-env attribute');
  }
  const env: Environment = environment;
  const apiBaseUrl = validateApiUrl(script.dataset.api ?? window.location.origin);

  return {
    tenantId,
    apiBaseUrl,
    env,
  };
}

export function buildApiUrl(baseUrl: string, path: string): string {
  const normalizedBase = baseUrl.endsWith('/') ? baseUrl.slice(0, -1) : baseUrl;
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  return `${normalizedBase}${normalizedPath}`;
}

export function findWidgetScript(): HTMLScriptElement | null {
  if (document.currentScript instanceof HTMLScriptElement) {
    return document.currentScript;
  }

  const scripts = document.querySelectorAll('script[data-tenant]');
  if (scripts.length === 1) {
    return scripts[0] as HTMLScriptElement;
  }

  if (scripts.length > 1) {
    console.warn('[ChatWidget] Multiple widget scripts found, using first one');
    return scripts[0] as HTMLScriptElement;
  }

  return null;
}

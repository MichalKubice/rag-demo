export const SESSION_KEY_PREFIX = 'cw-session-';

function generateSessionId(): string {
  const timestamp = Date.now().toString(36);
  const randomPart = Math.random().toString(36).substring(2, 11);
  return `${timestamp}-${randomPart}`;
}

export function getOrCreateSessionId(tenantId: string): string {
  const storageKey = `${SESSION_KEY_PREFIX}${tenantId}`;

  try {
    const existing = localStorage.getItem(storageKey);
    if (existing) {
      return existing;
    }

    const newSessionId = generateSessionId();
    localStorage.setItem(storageKey, newSessionId);
    return newSessionId;
  } catch {
    return generateSessionId();
  }
}

export function clearSession(tenantId: string): void {
  const storageKey = `${SESSION_KEY_PREFIX}${tenantId}`;
  try {
    localStorage.removeItem(storageKey);
  } catch {
  }
}

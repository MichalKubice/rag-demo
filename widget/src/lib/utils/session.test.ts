import { describe, it, expect, beforeEach, vi } from 'vitest';
import {
  getOrCreateSessionId,
  clearSession,
  SESSION_KEY_PREFIX,
} from './session.js';

describe('getOrCreateSessionId', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it('should create new session ID when none exists', () => {
    const sessionId = getOrCreateSessionId('demo');
    expect(sessionId).toBeDefined();
    expect(sessionId.length).toBeGreaterThan(10);
  });

  it('should return existing session ID from localStorage', () => {
    const existingId = 'existing-session-123';
    localStorage.setItem(`${SESSION_KEY_PREFIX}demo`, existingId);

    const sessionId = getOrCreateSessionId('demo');
    expect(sessionId).toBe(existingId);
  });

  it('should store new session ID in localStorage', () => {
    const sessionId = getOrCreateSessionId('tenant1');
    const stored = localStorage.getItem(`${SESSION_KEY_PREFIX}tenant1`);
    expect(stored).toBe(sessionId);
  });

  it('should use different keys for different tenants', () => {
    const session1 = getOrCreateSessionId('tenant1');
    const session2 = getOrCreateSessionId('tenant2');

    expect(session1).not.toBe(session2);
    expect(localStorage.getItem(`${SESSION_KEY_PREFIX}tenant1`)).toBe(session1);
    expect(localStorage.getItem(`${SESSION_KEY_PREFIX}tenant2`)).toBe(session2);
  });

  it('should generate unique session IDs', () => {
    localStorage.clear();
    const session1 = getOrCreateSessionId('test1');
    localStorage.clear();
    const session2 = getOrCreateSessionId('test2');

    expect(session1).not.toBe(session2);
  });

  it('should handle localStorage errors gracefully', () => {
    const originalGetItem = localStorage.getItem;
    const originalSetItem = localStorage.setItem;

    localStorage.getItem = vi.fn(() => {
      throw new Error('QuotaExceeded');
    });
    localStorage.setItem = vi.fn();

    // Should not throw, returns new session ID
    const sessionId = getOrCreateSessionId('demo');
    expect(sessionId).toBeDefined();
    expect(sessionId.length).toBeGreaterThan(10);

    localStorage.getItem = originalGetItem;
    localStorage.setItem = originalSetItem;
  });
});

describe('clearSession', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it('should remove session from localStorage', () => {
    localStorage.setItem(`${SESSION_KEY_PREFIX}demo`, 'test-session');
    clearSession('demo');
    expect(localStorage.getItem(`${SESSION_KEY_PREFIX}demo`)).toBeNull();
  });

  it('should not affect other tenants sessions', () => {
    localStorage.setItem(`${SESSION_KEY_PREFIX}tenant1`, 'session1');
    localStorage.setItem(`${SESSION_KEY_PREFIX}tenant2`, 'session2');

    clearSession('tenant1');

    expect(localStorage.getItem(`${SESSION_KEY_PREFIX}tenant1`)).toBeNull();
    expect(localStorage.getItem(`${SESSION_KEY_PREFIX}tenant2`)).toBe('session2');
  });

  it('should handle localStorage errors gracefully', () => {
    const originalRemoveItem = localStorage.removeItem;
    localStorage.removeItem = vi.fn(() => {
      throw new Error('Storage error');
    });

    // Should not throw
    expect(() => clearSession('demo')).not.toThrow();

    localStorage.removeItem = originalRemoveItem;
  });
});

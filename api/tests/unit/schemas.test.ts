import { describe, it, expect } from 'vitest';
import { chatRequestSchema } from '../../src/schemas/chat.schema.js';

describe('Zod schemas', () => {
  describe('chatRequestSchema', () => {
    it('should validate valid request', () => {
      const result = chatRequestSchema.safeParse({
        text: 'Hello',
        tenantId: 'demo',
        sessionId: 'session-123',
      });

      expect(result.success).toBe(true);
    });

    it('should reject empty text', () => {
      const result = chatRequestSchema.safeParse({
        text: '',
        tenantId: 'demo',
        sessionId: 'session-123',
      });

      expect(result.success).toBe(false);
      if (!result.success) {
        expect(result.error.issues[0]?.message).toContain('empty');
      }
    });

    it('should reject missing tenantId', () => {
      const result = chatRequestSchema.safeParse({
        text: 'Hello',
        sessionId: 'session-123',
      });

      expect(result.success).toBe(false);
    });

    it('should reject missing sessionId', () => {
      const result = chatRequestSchema.safeParse({
        text: 'Hello',
        tenantId: 'demo',
      });

      expect(result.success).toBe(false);
    });

    it('should reject text exceeding max length', () => {
      const result = chatRequestSchema.safeParse({
        text: 'a'.repeat(10001),
        tenantId: 'demo',
        sessionId: 'session-123',
      });

      expect(result.success).toBe(false);
      if (!result.success) {
        expect(result.error.issues[0]?.message).toContain('too long');
      }
    });
  });

});

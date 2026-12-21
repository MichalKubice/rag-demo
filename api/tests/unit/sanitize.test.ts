import { describe, it, expect } from 'vitest';
import { sanitizeString, sanitizeObject } from '../../src/utils/sanitize.js';

describe('sanitize utilities', () => {
  describe('sanitizeString', () => {
    it('should remove script tags', () => {
      const input = '<script>alert("xss")</script>hello';
      const result = sanitizeString(input);
      expect(result).toBe('hello');
    });

    it('should remove onclick attributes', () => {
      const input = '<div onclick="alert(1)">click me</div>';
      const result = sanitizeString(input);
      expect(result).not.toContain('onclick');
    });

    it('should keep plain text unchanged', () => {
      const input = 'Hello, this is a normal message';
      const result = sanitizeString(input);
      expect(result).toBe(input);
    });

    it('should handle empty strings', () => {
      const result = sanitizeString('');
      expect(result).toBe('');
    });

    it('should strip style tags', () => {
      const input = '<style>body{display:none}</style>visible';
      const result = sanitizeString(input);
      expect(result).toBe('visible');
    });
  });

  describe('sanitizeObject', () => {
    it('should sanitize string values in objects', () => {
      const input = {
        name: '<script>alert("xss")</script>John',
        message: 'Hello',
      };
      const result = sanitizeObject(input);
      expect(result.name).toBe('John');
      expect(result.message).toBe('Hello');
    });

    it('should preserve non-string values', () => {
      const input = {
        count: 42,
        active: true,
        data: null,
      };
      const result = sanitizeObject(input);
      expect(result.count).toBe(42);
      expect(result.active).toBe(true);
      expect(result.data).toBe(null);
    });

    it('should handle nested objects', () => {
      const input = {
        user: {
          name: '<script>x</script>Name',
        },
      };
      const result = sanitizeObject(input);
      expect(result.user.name).toBe('Name');
    });

    it('should handle arrays with strings', () => {
      const input = {
        tags: ['<script>x</script>', 'valid'],
      };
      const result = sanitizeObject(input);
      expect(result.tags).toEqual(['', 'valid']);
    });

    it('should handle arrays with objects', () => {
      const input = {
        items: [{ name: '<script>x</script>' }],
      };
      const result = sanitizeObject(input);
      expect(result.items[0]?.name).toBe('');
    });
  });
});

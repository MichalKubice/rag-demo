import { describe, it, expect } from 'vitest';
import { createChatService } from '../../src/services/chat.service.js';
import type { TenantConfig } from '../../src/types/tenant.js';

const mockTenant: TenantConfig = {
  id: 'test-tenant',
  allowedOrigins: ['http://localhost'],
  brandSettings: {
    name: 'Test Bot',
    tone: 'friendly',
    handoffEmail: 'test@example.com',
    welcomeMessage: 'Hello! How can I help?',
    fallbackMessage: 'I do not understand.',
  },
  rateLimits: {
    maxMessageLength: 1000,
    messagesPerMinute: 10,
    messagesPerMinutePerIp: 30,
  },
  enabled: true,
  createdAt: '2024-01-01T00:00:00.000Z',
  updatedAt: '2024-01-01T00:00:00.000Z',
};

describe('ChatService', () => {
  it('reports missing provider instead of producing implicit mock answers', async () => {
    const service = createChatService();
    await expect(service.processMessage('hello', mockTenant, 'session-1'))
      .rejects.toMatchObject({ code: 'LLM_NOT_CONFIGURED', statusCode: 503 });
  });
});

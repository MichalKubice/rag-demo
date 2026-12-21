import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { sendMessage, ApiError, CHAT_ENDPOINT, getSource } from './client.js';
import type { SendMessagePayload } from '../types/index.js';

describe('sendMessage', () => {
  const mockFetch = vi.fn();

  beforeEach(() => {
    vi.stubGlobal('fetch', mockFetch);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.clearAllMocks();
  });

  const validPayload: SendMessagePayload = {
    text: 'Hello',
    tenantId: 'demo',
    sessionId: 'session-123',
  };

  it('should call correct endpoint /v1/chat', async () => {
    mockFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ text: 'Hi!', type: 'text' }),
    });

    await sendMessage(validPayload, 'http://localhost:3000');

    expect(mockFetch).toHaveBeenCalledWith(
      'http://localhost:3000/v1/chat',
      expect.objectContaining({
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(validPayload),
      })
    );
  });

  it('should return parsed response on success', async () => {
    const mockResponse = { text: 'Hello there!', type: 'text' as const };
    mockFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => mockResponse,
    });

    const result = await sendMessage(validPayload, 'http://localhost:3000');
    expect(result).toEqual(mockResponse);
  });

  it('should handle response with linkUrl', async () => {
    const mockResponse = {
      text: 'Click here',
      type: 'link' as const,
      linkUrl: 'https://example.com',
    };
    mockFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => mockResponse,
    });

    const result = await sendMessage(validPayload, 'http://localhost:3000');
    expect(result.linkUrl).toBe('https://example.com');
  });

  it('should throw ApiError on non-ok response', async () => {
    mockFetch.mockResolvedValueOnce({
      ok: false,
      status: 403,
      json: async () => ({ error: { message: 'Origin not allowed' } }),
    });

    await expect(
      sendMessage(validPayload, 'http://localhost:3000')
    ).rejects.toThrow(ApiError);
  });

  it('should include status code in ApiError', async () => {
    mockFetch.mockResolvedValueOnce({
      ok: false,
      status: 404,
      json: async () => ({ error: { message: 'Not found' } }),
    });

    try {
      await sendMessage(validPayload, 'http://localhost:3000');
      expect.fail('Should have thrown');
    } catch (error) {
      expect(error).toBeInstanceOf(ApiError);
      expect((error as ApiError).statusCode).toBe(404);
    }
  });

  it('should throw ApiError with 408 on timeout', async () => {
    mockFetch.mockImplementationOnce(
      () =>
        new Promise((_, reject) => {
          const error = new Error('Aborted');
          error.name = 'AbortError';
          reject(error);
        })
    );

    try {
      await sendMessage(validPayload, 'http://localhost:3000');
      expect.fail('Should have thrown');
    } catch (error) {
      expect(error).toBeInstanceOf(ApiError);
      expect((error as ApiError).statusCode).toBe(408);
    }
  });

  it('should throw ApiError on network error', async () => {
    mockFetch.mockRejectedValueOnce(new Error('Network error'));

    await expect(
      sendMessage(validPayload, 'http://localhost:3000')
    ).rejects.toThrow(ApiError);
  });

  it('should handle URL with trailing slash', async () => {
    mockFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ text: 'Hi!', type: 'text' }),
    });

    await sendMessage(validPayload, 'http://localhost:3000/');

    expect(mockFetch).toHaveBeenCalledWith(
      'http://localhost:3000/v1/chat',
      expect.anything()
    );
  });
});

describe('CHAT_ENDPOINT', () => {
  it('should be /v1/chat', () => {
    expect(CHAT_ENDPOINT).toBe('/v1/chat');
  });
});

describe('ApiError', () => {
  it('should have correct name', () => {
    const error = new ApiError('Test error', 500);
    expect(error.name).toBe('ApiError');
  });

  it('should have correct message and statusCode', () => {
    const error = new ApiError('Server error', 500);
    expect(error.message).toBe('Server error');
    expect(error.statusCode).toBe(500);
  });
});


describe('published source request', () => {
  afterEach(() => vi.unstubAllGlobals());
  it('binds generation, source version and optional canonical chunk in a cancellable no-store request', async () => {
    const fetch = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ citationPassage: { text: 'Original' } }) });
    vi.stubGlobal('fetch', fetch);
    const controller = new AbortController();
    const result = await getSource('demo', 'source-id', 'generation', 'version', 'https://example.com', 'chunk-id', controller.signal);
    expect(result.citationPassage?.text).toBe('Original');
    expect(fetch).toHaveBeenCalledWith('https://example.com/v1/sources/demo/source-id?generationId=generation&sourceVersion=version&chunkId=chunk-id',
      expect.objectContaining({ method: 'GET', cache: 'no-store', signal: expect.any(AbortSignal) }));
  });
  it('propagates caller cancellation to the pending fetch', async () => {
    let observed: AbortSignal | undefined;
    vi.stubGlobal('fetch', (_url: string, init: RequestInit) => new Promise((_resolve, reject) => {
      observed = init.signal as AbortSignal;
      observed.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')));
    }));
    const controller = new AbortController();
    const pending = getSource('demo', 'source-id', 'generation', 'version', 'https://example.com', undefined, controller.signal);
    controller.abort();
    await expect(pending).rejects.toBeInstanceOf(ApiError);
    expect(observed?.aborted).toBe(true);
  });
});

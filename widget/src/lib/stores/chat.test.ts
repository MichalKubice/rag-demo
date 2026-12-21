import { afterEach, describe, expect, it, vi } from 'vitest';
import { createChatStore, boundedHistory, HISTORY_BYTE_BUDGET } from './chat.svelte.js';
import type { Message } from '../types/index.js';

const config = { tenantId: 'demo', sessionId: 'offline', apiUrl: 'http://localhost:3000' };
const answer = { text: 'Původní odpověď', type: 'text', citations: [{ sourceId: 'source-id', snippet: 'původní' }],
  generationId: 'generation-id', insufficientEvidence: false, responseSource: 'rag' };
afterEach(() => vi.unstubAllGlobals());

describe('bounded memory conversation', () => {
  it('keeps canonical fields and sends only prior history', async () => {
    const fetch = vi.fn().mockResolvedValue({ ok: true, json: async () => answer });
    vi.stubGlobal('fetch', fetch);
    const store = createChatStore(config);
    await store.sendMessage('první');
    expect(store.messages[1]).toMatchObject(answer);
    await store.sendMessage('návazná');
    expect(JSON.parse(fetch.mock.calls[1]![1].body).history).toEqual([
      { role: 'user', content: 'první' }, { role: 'assistant', content: answer.text },
    ]);
    store.dispose();
  });

  it('reset, disposal and a newer question discard delayed responses', async () => {
    let finish: ((value: unknown) => void) | undefined;
    const fetch = vi.fn().mockImplementationOnce(() => new Promise((resolve) => { finish = resolve; }))
      .mockResolvedValue({ ok: true, json: async () => answer });
    vi.stubGlobal('fetch', fetch);
    const store = createChatStore(config);
    const pending = store.sendMessage('pomalu');
    const signal = fetch.mock.calls[0]![1].signal;
    store.clearMessages();
    await store.sendMessage('nová');
    finish?.({ ok: true, json: async () => ({ ...answer, text: 'starý výsledek' }) });
    await pending;
    expect(signal.aborted).toBe(true);
    expect(store.messages.map((message) => message.text)).toEqual(['nová', answer.text]);
    store.dispose();
    await store.sendMessage('po zavření');
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it('bounds UTF-8 history and excludes failed/mock answers', () => {
    const messages: Message[] = Array.from({ length: 12 }, (_, index) => ({ id: String(index),
      text: 'Příliš dlouhá návaznost '.repeat(25), sender: 'bot', type: 'text', timestamp: new Date(),
      citations: [], generationId: null, insufficientEvidence: false, responseSource: 'rag' }));
    const history = boundedHistory(messages);
    expect(history.length).toBeLessThanOrEqual(6);
    expect(new TextEncoder().encode(JSON.stringify(history)).length).toBeLessThanOrEqual(HISTORY_BYTE_BUDGET);
    expect(boundedHistory([{ ...messages[0]!, responseSource: 'mock' }, { ...messages[1]!, type: 'error' }])).toEqual([]);
  });
});

import type { Message, ChatConfig, HistoryMessage, ApiResponse } from '../types/index.js';
import { errorText, sendMessage as apiSendMessage } from '../api/client.js';

export const HISTORY_BYTE_BUDGET = 1600;

export function boundedHistory(messages: readonly Message[]): HistoryMessage[] {
  const candidate = messages.filter((message) => message.type !== 'error' && message.responseSource !== 'mock')
    .slice(-6).map((message): HistoryMessage => ({ role: message.sender === 'user' ? 'user' : 'assistant',
      content: message.text }));
  // UTF-8 bytes upper-bound tokenizer pieces; leave framing headroom below Python's 2000-token limit.
  while (candidate.length && new TextEncoder().encode(JSON.stringify(candidate)).length > HISTORY_BYTE_BUDGET) {
    candidate.shift();
  }
  return candidate;
}

function createMessage(text: string, sender: 'user' | 'bot', response?: ApiResponse): Message {
  return { id: crypto.randomUUID(), text, sender, type: response?.type ?? 'text', timestamp: new Date(),
    linkUrl: response?.linkUrl, citations: response?.citations ?? [], generationId: response?.generationId ?? null,
    insufficientEvidence: response?.insufficientEvidence ?? false, responseSource: response?.responseSource ?? null };
}

export function createChatStore(config: ChatConfig) {
  let messages = $state<Message[]>([]);
  let isOpen = $state(false);
  let isTyping = $state(false);
  let error = $state<string | null>(null);
  let pending: AbortController | null = null;
  let revision = 0;
  let disposed = false;

  function cancel(): void {
    revision += 1;
    pending?.abort();
    pending = null;
    isTyping = false;
  }

  async function sendMessage(text: string): Promise<void> {
    const trimmedText = text.trim();
    if (!trimmedText || disposed) {
      return;
    }
    cancel();
    const current = revision;
    const history = boundedHistory(messages);
    const controller = new AbortController();
    pending = controller;
    messages = [...messages, createMessage(trimmedText, 'user')].slice(-6);
    error = null;
    isTyping = true;
    try {
      const response = await apiSendMessage({ text: trimmedText, tenantId: config.tenantId,
        sessionId: config.sessionId, history }, config.apiUrl, controller.signal);
      if (current !== revision || disposed) {
        return;
      }
      messages = [...messages, createMessage(response.text, 'bot', response)].slice(-6);
    } catch (err) {
      if (current !== revision || disposed) {
        return;
      }
      error = errorText(err);
      messages = [...messages, createMessage(error, 'bot', { text: error, type: 'error', citations: [],
        generationId: null, insufficientEvidence: false, responseSource: 'fallback' })].slice(-6);
    } finally {
      if (current === revision) {
        pending = null;
        isTyping = false;
      }
    }
  }

  function clearMessages(): void {
    cancel();
    messages = [];
    error = null;
  }

  return {
    get messages() { return messages; },
    get isOpen() { return isOpen; },
    get isTyping() { return isTyping; },
    get error() { return error; },
    get config() { return config; },
    sendMessage,
    cancel,
    toggleOpen: () => { isOpen = !isOpen; },
    open: () => { isOpen = true; },
    close: () => { isOpen = false; cancel(); },
    clearError: () => { error = null; },
    clearMessages,
    dispose: () => { cancel(); disposed = true; },
  };
}

export type ChatStore = ReturnType<typeof createChatStore>;

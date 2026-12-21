import type { SendMessagePayload, ApiResponse, SourceList, SourceDetail } from '../types/index.js';
import { buildApiUrl } from '../config/widget-config.js';

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly statusCode: number
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

const REQUEST_TIMEOUT_MS = 30000;
export const CHAT_ENDPOINT = '/v1/chat';

async function request<T>(path: string, apiUrl: string, init: RequestInit, signal?: AbortSignal): Promise<T> {
  const controller = new AbortController();
  const abort = () => controller.abort();
  signal?.addEventListener('abort', abort, { once: true });
  if (signal?.aborted) {
    controller.abort();
  }
  const timeoutId = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);

  try {
    const url = buildApiUrl(apiUrl, path);

    const response = await fetch(url, {
      ...init,
      cache: 'no-store',
      signal: controller.signal,
    });

    if (!response.ok) {
      throw new ApiError(
        `Server responded with status ${response.status}`,
        response.status
      );
    }

    const data: T = await response.json();
    return data;
  } catch (error) {
    if (error instanceof ApiError) {
      throw error;
    }

    if (error instanceof Error) {
      if (error.name === 'AbortError') {
        throw new ApiError('Request timed out', 408);
      }
      throw new ApiError(error.message, 0);
    }

    throw new ApiError('Unknown error occurred', 0);
  } finally {
    clearTimeout(timeoutId);
    signal?.removeEventListener('abort', abort);
  }
}

export function sendMessage(payload: SendMessagePayload, apiUrl: string, signal?: AbortSignal): Promise<ApiResponse> {
  return request(CHAT_ENDPOINT, apiUrl, { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload) }, signal);
}

export function listSources(tenantId: string, apiUrl: string, signal?: AbortSignal): Promise<SourceList> {
  return request(`/v1/sources/${encodeURIComponent(tenantId)}`, apiUrl, { method: 'GET' }, signal);
}

export function getSource(tenantId: string, sourceId: string, generationId: string, sourceVersion: string,
  apiUrl: string, chunkId?: string, signal?: AbortSignal): Promise<SourceDetail> {
  const query = new URLSearchParams({ generationId, sourceVersion });
  if (chunkId) {
    query.set('chunkId', chunkId);
  }
  return request(`/v1/sources/${encodeURIComponent(tenantId)}/${encodeURIComponent(sourceId)}?${query}`, apiUrl,
    { method: 'GET' }, signal);
}

export function errorText(error: unknown): string {
  const status = error instanceof ApiError ? error.statusCode : 0;
  if (status === 404) {
    return 'Tato verze zdroje už není publikovaná. Obnovte seznam a položte otázku znovu.';
  }
  if (status === 429) {
    return 'Příliš mnoho požadavků. Chvíli počkejte a zkuste to znovu.';
  }
  if (status === 400 || status === 413) {
    return 'Otázka nebo historie je příliš dlouhá. Zkraťte ji nebo začněte novou konverzaci.';
  }
  if (status === 403) {
    return 'Tato znalostní báze nebo původ stránky není povolený.';
  }
  if (status === 503) {
    return 'Znalostní báze není připravená nebo služba není dostupná. Zkuste to později.';
  }
  if (status === 408 || status === 504) {
    return 'Vypršel čas na odpověď. Zkuste otázku znovu.';
  }
  if (status === 502 || status === 500) {
    return 'Poskytovatel odpovědi selhal. Zkuste to znovu později.';
  }
  return 'Nepodařilo se spojit se serverem. Zkontrolujte připojení a zkuste to znovu.';
}

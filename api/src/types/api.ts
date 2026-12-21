export interface HistoryMessage {
  readonly role: "user" | "assistant";
  readonly content: string;
}

export interface ChatRequest {
  readonly text: string;
  readonly tenantId: string;
  readonly sessionId: string;
  readonly history?: readonly HistoryMessage[];
}

import type { Citation } from "./rag.js";

export interface ChatResponse {
  readonly text: string;
  readonly type: "text" | "link" | "error";
  readonly linkUrl?: string;
  readonly citations: readonly Citation[];
  readonly generationId: string | null;
  readonly insufficientEvidence: boolean;
  readonly responseSource: "rag" | "fallback" | "mock";
}

export interface HealthResponse {
  readonly status: "healthy" | "degraded" | "unhealthy";
  readonly timestamp: string;
  readonly version: string;
  readonly uptime: number;
}

export interface ApiValidationDetail {
  readonly field: string;
  readonly message: string;
  readonly code: string;
}

export interface ApiErrorResponse {
  readonly error: {
    readonly code: string;
    readonly message: string;
    readonly requestId: string;
    readonly details?: readonly ApiValidationDetail[];
  };
}

export type MessageType = 'text' | 'link' | 'error';

export type MessageSender = 'user' | 'bot';

export interface Message {
  readonly id: string;
  readonly text: string;
  readonly sender: MessageSender;
  readonly type: MessageType;
  readonly timestamp: Date;
  readonly linkUrl?: string;
  readonly citations: readonly Citation[];
  readonly generationId: string | null;
  readonly insufficientEvidence: boolean;
  readonly responseSource: 'rag' | 'fallback' | 'mock' | null;
}

export interface ChatConfig {
  readonly tenantId: string;
  readonly sessionId: string;
  readonly apiUrl: string;
}

export interface SendMessagePayload {
  readonly text: string;
  readonly tenantId: string;
  readonly sessionId: string;
  readonly history?: readonly HistoryMessage[];
}

export interface HistoryMessage {
  readonly role: 'user' | 'assistant';
  readonly content: string;
}

export interface SourceSummary {
  readonly sourceId: string;
  readonly sourceVersion: string;
  readonly kind: 'markdown' | 'text' | 'pdf' | 'url';
  readonly title: string;
  readonly sourceFile: string | null;
  readonly url: string | null;
}

export interface SourceList {
  readonly tenantId: string;
  readonly generationId: string;
  readonly sources: readonly SourceSummary[];
}

export interface Passage {
  readonly text: string;
  readonly sectionPath: string | null;
  readonly page: number | null;
}

export interface SourceDetail {
  readonly tenantId: string;
  readonly generationId: string;
  readonly source: SourceSummary;
  readonly passages: readonly Passage[];
  readonly citationPassage: (Passage & { readonly chunkId: string }) | null;
}

export interface Citation {
  readonly sourceFile: string | null;
  readonly sourceId: string | null;
  readonly sourceVersion: string | null;
  readonly chunkId: string | null;
  readonly title: string;
  readonly snippet: string;
  readonly sectionPath: string | null;
  readonly page: number | null;
  readonly url: string | null;
}

export interface ApiResponse {
  readonly citations: readonly Citation[];
  readonly generationId: string | null;
  readonly insufficientEvidence: boolean;
  readonly responseSource: 'rag' | 'fallback' | 'mock';
  readonly text: string;
  readonly type: MessageType;
  readonly linkUrl?: string;
}

export interface ChatState {
  readonly messages: readonly Message[];
  readonly isOpen: boolean;
  readonly isTyping: boolean;
  readonly error: string | null;
}

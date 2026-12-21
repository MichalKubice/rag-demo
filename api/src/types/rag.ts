import type { TenantConfig } from "./tenant.js";
import type { ChatResponse, HistoryMessage } from "./api.js";
import type { SourceDetail, SourceList, SourceQuery } from "../schemas/sources.schema.js";

export type FallbackBehavior = "admit_unknown" | "handoff" | "generic";
export type IndexStatus = "READY" | "UPDATING" | "ERROR" | "EMPTY";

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

export interface IndexStatusResult {
  readonly tenantId: string;
  readonly status: IndexStatus;
  readonly generationId: string | null;
  readonly compatible: boolean;
  readonly documentsCount: number | null;
  readonly chunksCount: number | null;
  readonly indexedAt: string | null;
}

export interface RagService {
  checkReady?(requestId?: string): Promise<void>;
  listSources?(tenantId: string, requestId?: string): Promise<SourceList>;
  getSource?(tenantId: string, sourceId: string, query: SourceQuery, requestId?: string): Promise<SourceDetail>;
  processQuery(
    query: string,
    tenant: TenantConfig,
    sessionId: string,
    signal?: AbortSignal,
    requestId?: string,
    history?: readonly HistoryMessage[],
  ): Promise<ChatResponse>;
  getIndexStatus(tenantId: string, requestId?: string): Promise<IndexStatusResult>;
  invalidateCache(tenantId: string, requestId?: string): Promise<void>;
  isAvailable(): boolean;
}

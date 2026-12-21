import type { TenantConfig } from "../types/tenant.js";
import type { ChatResponse, HistoryMessage } from "../types/api.js";
import type { RagService } from "../types/rag.js";
import { logger } from "../utils/logger.js";
import { AppError } from "../types/error.js";

import type { QuotaService } from "./quota.service.js";

export interface ChatServiceOptions {
  readonly quotaService?: QuotaService;
  readonly ragService?: RagService | undefined;
}

export interface ChatService {
  processMessage(
    text: string,
    tenant: TenantConfig,
    sessionId: string,
    signal?: AbortSignal,
    requestId?: string,
    history?: readonly HistoryMessage[],
  ): Promise<ChatResponse>;
}

export function createChatService(
  options: ChatServiceOptions = {},
): ChatService {
  const { ragService, quotaService } = options;

  return {
    async processMessage(
      text: string,
      tenant: TenantConfig,
      sessionId: string,
      signal?: AbortSignal,
      requestId?: string,
      history?: readonly HistoryMessage[],
    ): Promise<ChatResponse> {
      logger.info(
        { tenantId: tenant.id, requestId },
        "Processing chat message",
      );

      if (tenant.ragConfig?.enabled && ragService?.isAvailable()) {
        try {
          if (signal?.aborted) { throw AppError.serviceUnavailable("Query cancelled"); }
          await quotaService?.reserve();
          logger.debug(
            { tenantId: tenant.id, requestId },
            "Using RAG for response",
          );
          return await ragService.processQuery(text, tenant, sessionId, signal, requestId, history);
        } catch (error) {
          logger.error(
            { tenantId: tenant.id, requestId, errorCode: error instanceof AppError ? error.code : "UNKNOWN" },
            "RAG processing failed",
          );

          if (error instanceof AppError) {
            throw error;
          }

          throw AppError.serviceUnavailable(
            "Unable to process your message. Please try again later.",
          );
        }
      }

      throw AppError.llmNotConfigured();
    },
  };
}


import { env } from "./config/env.js";
import { logger } from "./utils/logger.js";

import {
  createTenantRepository,
  type TenantRepository,
} from "./repositories/tenant.repository.js";

import {
  createTenantService,
  type TenantService,
} from "./services/tenant.service.js";
import {
  createRateLimitService,
  type RateLimitService,
} from "./services/rate-limit.service.js";
import {
  createChatService,
  type ChatService,
} from "./services/chat.service.js";

import { createQuotaService, type QuotaService } from "./services/quota.service.js";

import type { RagService } from "./types/rag.js";
import { createHttpRagClient } from "./services/http-rag-client.js";

export interface ServiceContainer {
  getTenantRepository(): TenantRepository;

  getTenantService(): TenantService;
  getRateLimitService(): RateLimitService;
  getChatService(): ChatService;

  getRagService(): RagService | undefined;

  initialize(): Promise<void>;
  getQuotaService(): QuotaService;
  cleanup(): Promise<void>;
  reset(): void;
}

interface ContainerState {
  quotaService: QuotaService | null;
  initialized: boolean;
  cleanupInterval: NodeJS.Timeout | null;

  tenantRepository: TenantRepository | null;
  tenantService: TenantService | null;
  rateLimitService: RateLimitService | null;
  chatService: ChatService | null;
  ragService: RagService | null | undefined; // undefined = not yet initialized, null = initialized but not available
}

function createContainer(): ServiceContainer {
  const state: ContainerState = {
    quotaService: null,
    initialized: false,
    cleanupInterval: null,
    tenantRepository: null,
    tenantService: null,
    rateLimitService: null,
    chatService: null,
    ragService: undefined,
  };

  function initializeRagService(): RagService | null {
    const ragServiceUrl = env.RAG_SERVICE_URL;
    if (!ragServiceUrl || !env.INFERENCE_ENABLED) {
      logger.info("RAG_SERVICE_URL not configured, RAG disabled");
      return null;
    }

    const ragService = createHttpRagClient({
      baseUrl: ragServiceUrl,
      timeoutMs: env.RAG_SERVICE_TIMEOUT_MS,
      serviceToken: env.RAG_SERVICE_TOKEN ?? "",
    });

    logger.info("RAG HTTP client initialized");
    return ragService;
  }

  function getQuotaService(): QuotaService {
    state.quotaService ??= createQuotaService(env.QUOTA_DIR, env.DAILY_ATTEMPTS);
    return state.quotaService;
  }

  function getTenantRepository(): TenantRepository {
    if (!state.tenantRepository) {
      state.tenantRepository = createTenantRepository();
    }
    return state.tenantRepository;
  }

  function getTenantService(): TenantService {
    if (!state.tenantService) {
      state.tenantService = createTenantService(getTenantRepository());
    }
    return state.tenantService;
  }

  function getRateLimitService(): RateLimitService {
    if (!state.rateLimitService) {
      state.rateLimitService = createRateLimitService();
    }
    return state.rateLimitService;
  }

  function getChatService(): ChatService {
    if (!state.chatService) {
      state.chatService = createChatService({ ragService: getRagService(), quotaService: getQuotaService() });
    }
    return state.chatService;
  }

  function getRagService(): RagService | undefined {
    if (state.ragService === undefined) {
      state.ragService = initializeRagService();
    }
    return state.ragService ?? undefined;
  }

  async function initialize(): Promise<void> {
    if (state.initialized) {
      return;
    }

    try { await getQuotaService().initialize(); } catch { logger.error({ code: "QUOTA_UNAVAILABLE" }, "Quota unavailable"); }

    getTenantService();
    getRateLimitService();
    getChatService();

    state.cleanupInterval = setInterval(() => {
      getRateLimitService().cleanup();
    }, 60 * 1000);

    state.initialized = true;
    logger.info("Service container initialized");
  }

  async function cleanup(): Promise<void> {
    if (state.cleanupInterval) {
      clearInterval(state.cleanupInterval);
      state.cleanupInterval = null;
    }

    if (state.tenantService) {
      state.tenantService.clearCache();
    }

    state.initialized = false;
    logger.info("Service container cleaned up");
  }

  function reset(): void {
    void cleanup();

    state.tenantRepository = null;
    state.tenantService = null;
    state.rateLimitService = null;
    state.chatService = null;
    state.ragService = undefined;
    state.quotaService = null;

    logger.debug("Service container reset");
  }

  return {
    getQuotaService,
    getTenantRepository,
    getTenantService,
    getRateLimitService,
    getChatService,
    getRagService,
    initialize,
    cleanup,
    reset,
  };
}

export const container = createContainer();

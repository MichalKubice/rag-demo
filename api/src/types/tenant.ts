import type { FallbackBehavior } from "./rag.js";

export interface BrandSettings {
  readonly name: string;
  readonly tone: "formal" | "friendly" | "professional";
  readonly handoffEmail: string;
  readonly welcomeMessage?: string;
  readonly fallbackMessage?: string;
}

export interface RateLimits {
  readonly maxMessageLength: number;
  readonly messagesPerMinute: number;
  readonly messagesPerMinutePerIp: number;
}

export interface RagConfig {
  readonly enabled: boolean;
  readonly settings?: {
    readonly topK?: number;
    readonly fallbackBehavior?: FallbackBehavior;
    readonly cacheEnabled?: boolean;
  };
}

export interface TenantConfig {
  readonly id: string;
  readonly allowedOrigins: readonly string[];
  readonly brandSettings: BrandSettings;
  readonly rateLimits: RateLimits;
  readonly ragConfig?: RagConfig;
  readonly enabled: boolean;
  readonly createdAt: string;
  readonly updatedAt: string;
}

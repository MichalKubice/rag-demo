
import { isIP } from "node:net";
import { z } from "zod";

const envSchema = z.object({
  PORT: z.coerce.number().int().min(1).max(65535).default(3000),
  NODE_ENV: z
    .enum(["development", "production", "test"])
    .default("development"),
  DATA_DIR: z.string().default("./data"),
  LOG_LEVEL: z
    .enum(["fatal", "error", "warn", "info", "debug", "trace"])
    .default("info"),
  QUOTA_DIR: z.string().default("../var/quota"),
  DAILY_ATTEMPTS: z.coerce.number().int().min(1).max(100).default(100),
  INFERENCE_ENABLED: z.enum(["true", "false"]).default("true").transform((value) => value === "true"),
  TRUSTED_PROXY_PEER: z.preprocess((value) => value === "" ? undefined : value,
    z.string().refine((value) => isIP(value) !== 0, "Expected proxy peer must be an exact IP").optional()),
  RAG_SERVICE_URL: z.preprocess((value) => value === "" ? undefined : value, z.string().url().optional()),
  RAG_SERVICE_TIMEOUT_MS: z.coerce.number().int().min(20001).max(29999).default(25000),
  RAG_SERVICE_TOKEN: z.preprocess((value) => value === "" ? undefined : value, z.string().min(1).optional()),
  ADMIN_TOKEN: z.preprocess((value) => value === "" ? undefined : value, z.string().min(1).optional()),
  PUBLIC_MODE: z.enum(["true", "false"]).default("true").transform((value) => value === "true"),
}).refine((value) => !value.RAG_SERVICE_URL || Boolean(value.RAG_SERVICE_TOKEN), {
  message: "RAG_SERVICE_TOKEN is required with RAG_SERVICE_URL", path: ["RAG_SERVICE_TOKEN"],
}).refine((value) => !value.ADMIN_TOKEN || value.ADMIN_TOKEN !== value.RAG_SERVICE_TOKEN, {
  message: "ADMIN_TOKEN must differ from RAG_SERVICE_TOKEN", path: ["ADMIN_TOKEN"],
});

export type EnvConfig = z.infer<typeof envSchema>;

let cachedEnv: EnvConfig | null = null;

function loadEnv(): EnvConfig {
  if (cachedEnv) {
    return cachedEnv;
  }

  const result = envSchema.safeParse(process.env);

  if (!result.success) {
    const formattedErrors = result.error.issues
      .map((issue) => `  - ${issue.path.join(".")}: ${issue.message}`)
      .join("\n");

    throw new Error(
      `Environment validation failed:\n${formattedErrors}\n\nCheck process configuration or settings.example.`,
    );
  }

  cachedEnv = result.data;
  return cachedEnv;
}

export const env: EnvConfig = new Proxy({} as EnvConfig, {
  get(_target, prop: keyof EnvConfig) {
    return loadEnv()[prop];
  },
});

export function clearEnvCache(): void {
  cachedEnv = null;
}

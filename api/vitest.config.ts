import { defineConfig } from 'vitest/config';
import { join } from 'node:path';


export default defineConfig({
  test: {
    globals: true,
    environment: "node",
    include: ["tests/**/*.test.ts"],
    setupFiles: ["./tests/setup.ts"],
    globalSetup: ["./tests/globalSetup.ts"],
    poolOptions: {
      threads: {
        singleThread: true,
      },
    },
    env: {
      DATA_DIR: join(process.cwd(), "data"),
      NODE_ENV: "test",
      LOG_LEVEL: "error",
      // Override development settings for tests
      SKIP_CORS_VALIDATION: "false",
      SKIP_ORIGIN_VALIDATION: "false",
    },
    coverage: {
      provider: "v8",
      reporter: ["text", "json", "html"],
      include: ["src/**/*.ts"],
      exclude: ["src/index.ts", "src/**/*.d.ts"],
      thresholds: {
        statements: 75,
        branches: 75,
        functions: 75,
        lines: 75,
      },
    },
  },
});

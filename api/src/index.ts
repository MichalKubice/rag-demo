import { createServer } from 'node:http';
import { createApp } from './app.js';
import { env } from './config/env.js';
import { logger } from './utils/logger.js';
import type { Server } from 'node:http';

async function main() {
  let server: Server | undefined;
  let cleanup: (() => Promise<void>) | undefined;

  try {
    const context = await createApp();
    cleanup = context.cleanup;

    server = createServer({ requestTimeout: 10000, headersTimeout: 10000, connectionsCheckingInterval: 1000 }, context.app)
      .listen(env.PORT, '0.0.0.0', () => {
      logger.info(
        {
          port: env.PORT,
          env: env.NODE_ENV,
        },
        `Server started on port ${env.PORT}`
      );
    });

    server.requestTimeout = 10000;
    server.headersTimeout = 10000;
    server.setTimeout(30000, (socket) => socket.destroy());
    server.keepAliveTimeout = 5000;

    const shutdown = async (signal: string) => {
      logger.info({ signal }, 'Received shutdown signal');

      try {
        if (cleanup) {
          await cleanup();
        }

        if (server) {
          server.close(() => {
            logger.info('Server closed gracefully');
            process.exit(0);
          });
        } else {
          process.exit(0);
        }
      } catch {
        logger.error({ code: "SHUTDOWN_FAILED" }, 'Error during shutdown');
        process.exit(1);
      }
    };

    process.on('SIGTERM', () => shutdown('SIGTERM'));
    process.on('SIGINT', () => shutdown('SIGINT'));
  } catch {
    logger.fatal({ code: "STARTUP_FAILED" }, 'Failed to start server');
    process.exit(1);
  }
}

main();

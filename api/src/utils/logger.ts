import pino, { type LoggerOptions } from 'pino';

const sensitiveFields = [
  'password',
  'token',
  'apiKey',
  'secret',
  'authorization',
  'cookie',
  'email',
  'phone',
];

function redactValue(key: string, value: unknown): unknown {
  if (typeof value !== 'string') {
    return value;
  }

  const lowerKey = key.toLowerCase();
  for (const field of sensitiveFields) {
    if (lowerKey.includes(field.toLowerCase())) {
      return '[REDACTED]';
    }
  }

  return value;
}

function createRedactPaths(): string[] {
  const paths: string[] = [];
  for (const field of sensitiveFields) {
    paths.push(field);
    paths.push(`*.${field}`);
    paths.push(`req.headers.${field}`);
    paths.push(`req.body.${field}`);
  }
  return paths;
}

const loggerOptions: LoggerOptions = {
  level: process.env['LOG_LEVEL'] ?? 'info',
  redact: {
    paths: createRedactPaths(),
    censor: '[REDACTED]',
  },
  formatters: {
    level: (label) => ({ level: label }),
    log: (object) => Object.fromEntries(Object.entries(object).filter(([key]) =>
      ['requestId', 'tenantId', 'mode', 'method', 'statusCode', 'responseTime', 'durationMs',
        'code', 'errorCode', 'signal', 'port', 'environment', 'usage'].includes(key))),
  },
  serializers: {
    req: (req) => ({
      method: req.method,
      url: req.url,
      headers: Object.fromEntries(
        Object.entries(req.headers ?? {}).map(([key, val]) => [
          key,
          redactValue(key, val),
        ])
      ),
    }),
    res: (res) => ({
      statusCode: res.statusCode,
    }),
    err: pino.stdSerializers.err,
  },
};

if (process.env['NODE_ENV'] === 'development') {
  loggerOptions.transport = {
    target: 'pino-pretty',
    options: {
      colorize: true,
      translateTime: 'SYS:standard',
      ignore: 'pid,hostname',
    },
  };
}

export const logger = pino(loggerOptions);

export function createChildLogger(bindings: Record<string, unknown>) {
  return logger.child(bindings);
}

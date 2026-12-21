import { constants } from 'node:fs';
import { mkdir, open, rename } from 'node:fs/promises';
import { join } from 'node:path';
import { randomUUID } from 'node:crypto';
import { z } from 'zod';
import { AppError } from '../types/error.js';

const stateSchema = z.object({ version: z.literal(1), day: z.string().regex(/^\d{4}-\d{2}-\d{2}$/),
  attempts: z.number().int().nonnegative().max(100) }).strict();

export interface QuotaService {
  initialize(): Promise<void>;
  check(): Promise<void>;
  reserve(): Promise<void>;
}

// One Node process owns this volume. Never refund an admitted attempt, including after a crash.
export function createQuotaService(directory: string, limit = 100, now = () => new Date()): QuotaService {
  const file = join(directory, 'quota.json');
  const marker = join(directory, 'initialized');
  let queue = Promise.resolve();
  let failed = false;
  let initialized = false;
  const day = () => now().toISOString().slice(0, 10);
  const unavailable = () => Object.assign(AppError.serviceUnavailable('Quota storage is unavailable'), { retryAfter: 1 });

  function serialize<T>(operation: () => Promise<T>): Promise<T> {
    const result = queue.then(async () => {
      if (failed) { throw unavailable(); }
      try { return await operation(); } catch (error) {
        if (error instanceof AppError && error.statusCode === 429) { throw error; }
        failed = true;
        throw unavailable();
      }
    });
    queue = result.then(() => undefined, () => undefined);
    return result;
  }

  async function syncDirectory(): Promise<void> {
    const handle = await open(directory, 'r');
    try { await handle.sync(); } finally { await handle.close(); }
  }

  async function readBounded(path: string): Promise<string> {
    const handle = await open(path, constants.O_RDONLY | constants.O_NOFOLLOW);
    try {
      const stat = await handle.stat();
      if (!stat.isFile() || stat.size > 512) { throw unavailable(); }
      const buffer = Buffer.alloc(513);
      const { bytesRead } = await handle.read(buffer, 0, 513, 0);
      if (bytesRead > 512) { throw unavailable(); }
      return buffer.subarray(0, bytesRead).toString('utf8');
    } finally { await handle.close(); }
  }

  async function readState() {
    if (!initialized) { throw unavailable(); }
    const content = await readBounded(file);
    const state = stateSchema.parse(JSON.parse(content));
    if (new Date(`${state.day}T00:00:00Z`).toISOString().slice(0, 10) !== state.day) { throw unavailable(); }
    if (state.day > day()) { throw unavailable(); }
    return state;
  }

  async function initialize(): Promise<void> {
    return serialize(async () => {
      if (initialized) { await readState(); return; }
      await mkdir(directory, { recursive: true });
      let marked = false;
      try {
        if (await readBounded(marker) !== '1\n') { throw unavailable(); }
        marked = true;
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code !== 'ENOENT') { throw error; }
      }
      if (marked) {
        initialized = true;
        await readState();
        return;
      }
      try {
        const handle = await open(file, 'wx', 0o600);
        try {
          await handle.writeFile(JSON.stringify({ version: 1, day: day(), attempts: 0 }) + '\n');
          await handle.sync();
        } finally { await handle.close(); }
        await syncDirectory();
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code !== 'EEXIST') { throw error; }
      }
      initialized = true;
      await readState();
      const handle = await open(marker, 'wx', 0o600);
      try { await handle.writeFile('1\n'); await handle.sync(); } finally { await handle.close(); }
      await syncDirectory();
    });
  }

  async function reserve(): Promise<void> {
    return serialize(async () => {
      const previous = await readState();
      const today = day();
      if (today < previous.day) { throw unavailable(); }
      const attempts = today === previous.day ? previous.attempts : 0;
      if (attempts >= limit) {
        const reset = Date.parse(`${today}T00:00:00Z`) + 86400000;
        throw Object.assign(AppError.rateLimitExceeded(), {
          retryAfter: Math.max(1, Math.min(86400, Math.ceil((reset - now().getTime()) / 1000))),
        });
      }
      const temporary = join(directory, `quota-${randomUUID()}.tmp`);
      const handle = await open(temporary, 'wx', 0o600);
      try {
        await handle.writeFile(JSON.stringify({ version: 1, day: today, attempts: attempts + 1 }) + '\n');
        await handle.sync();
      } finally { await handle.close(); }
      await rename(temporary, file);
      await syncDirectory();
    });
  }

  return { initialize, reserve, check: () => serialize(async () => { await readState(); }) };
}

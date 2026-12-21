import type { ZodError } from 'zod';
import type { ValidationDetail } from '../types/error.js';

export function formatZodErrors(zodError: ZodError): {
  readonly message: string;
  readonly details: readonly ValidationDetail[];
} {
  const details: ValidationDetail[] = zodError.issues.map((issue) => ({
    field: issue.path.join('.') || 'body',
    message: issue.message,
    code: issue.code,
  }));

  const missingFields = details
    .filter((d) => d.code === 'invalid_type' && d.message.includes('Required'))
    .map((d) => d.field);

  const invalidFields = details
    .filter((d) => d.code !== 'invalid_type' || !d.message.includes('Required'))
    .map((d) => d.field);

  const messageParts: string[] = [];

  if (missingFields.length > 0) {
    messageParts.push(`Missing required fields: ${missingFields.join(', ')}`);
  }

  if (invalidFields.length > 0) {
    const invalidMessages = details
      .filter((d) => d.code !== 'invalid_type' || !d.message.includes('Required'))
      .map((d) => `${d.field}: ${d.message}`);
    messageParts.push(`Invalid fields: ${invalidMessages.join('; ')}`);
  }

  const message = messageParts.length > 0
    ? messageParts.join('. ')
    : 'Validation failed';

  return { message, details };
}

export function hasControlCharacters(value: string): boolean {
  return [...value].some((char) => char.charCodeAt(0) < 32 || char.charCodeAt(0) === 127);
}

import type { Request, Response, NextFunction, RequestHandler } from 'express';
import type { ChatService } from '../services/chat.service.js';
import type { ChatResponse } from '../types/api.js';
import { chatRequestSchema } from '../schemas/chat.schema.js';
import { AppError } from '../types/error.js';
import { sanitizeString } from '../utils/sanitize.js';
import { formatZodErrors } from '../utils/validation.js';

interface ChatControllerOptions {
  chatService: ChatService;
}

export function createChatController(options: ChatControllerOptions): RequestHandler {
  const { chatService } = options;

  return async function chatController(
    request: Request,
    reply: Response,
    next: NextFunction
  ): Promise<void> {
    try {
      const parseResult = chatRequestSchema.safeParse(request.body);
      if (!parseResult.success) {
        const { message, details } = formatZodErrors(parseResult.error);
        throw AppError.validationError(message, details);
      }

      const tenant = request.tenant;
      if (!tenant) {
        throw AppError.tenantNotFound(parseResult.data.tenantId);
      }

      const sanitizedText = sanitizeString(parseResult.data.text);
      if (!sanitizedText.trim()) {
        throw AppError.validationError("Message cannot be empty after sanitization");
      }
      if (sanitizedText.length > tenant.rateLimits.maxMessageLength) {
        throw AppError.messageTooLong(tenant.rateLimits.maxMessageLength);
      }

      const history = (parseResult.data.history ?? []).map((message) => ({
        role: message.role, content: sanitizeString(message.content),
      }));
      if (history.some((message) => !message.content.trim())) {
        throw AppError.validationError("History cannot be empty after sanitization");
      }

      const controller = new AbortController();
      const abort = () => {
        if (!reply.writableEnded) {
          controller.abort();
        }
      };
      reply.once("close", abort);
      let response: ChatResponse;
      try {
        response = await chatService.processMessage(
          sanitizedText,
          tenant,
          parseResult.data.sessionId,
          controller.signal,
          request.requestId,
          history
        );
      } finally {
        reply.removeListener("close", abort);
      }

      reply.status(200).json(response);
    } catch (error) {
      next(error);
    }
  };
}

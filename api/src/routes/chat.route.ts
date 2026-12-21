import { Router } from 'express';
import type { ChatService } from '../services/chat.service.js';
import { createChatController } from '../controllers/chat.controller.js';

interface ChatRouteOptions {
  chatService: ChatService;
}

export function createChatRoute(options: ChatRouteOptions): Router {
  const chatController = createChatController({
    chatService: options.chatService,
  });

  const router = Router();
  router.post('/chat', chatController);

  return router;
}

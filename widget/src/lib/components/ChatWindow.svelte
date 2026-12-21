<script lang="ts">
  import type { ChatStore } from '../stores/chat.svelte.js';
  import MessageList from './MessageList.svelte';
  import ChatInput from './ChatInput.svelte';
  let { store, onClose, inline = false, title = 'Průvodce dokumenty' }: {
    store: ChatStore; onClose?: () => void; inline?: boolean; title?: string;
  } = $props();
</script>

<section class="cw-window" class:cw-window--inline={inline} aria-label={title}>
  <header><div><span class="cw-window__dot" aria-hidden="true"></span><h2>{title}</h2></div>
    <div class="cw-window__actions">
      <button type="button" onclick={store.clearMessages} aria-label="Nová konverzace">Nová konverzace</button>
      {#if onClose}<button type="button" onclick={onClose} aria-label="Zavřít chat">×</button>{/if}
    </div>
  </header>
  <MessageList messages={store.messages} isTyping={store.isTyping} tenantId={store.config.tenantId} apiUrl={store.config.apiUrl} />
  {#if store.isTyping}<button class="cw-window__cancel" type="button" onclick={store.cancel}>Zastavit odpověď</button>{/if}
  <ChatInput onSend={(text) => { void store.sendMessage(text); }} disabled={store.isTyping} />
</section>

<style>
  .cw-window { position: fixed; bottom: 90px; right: 20px; width: 400px; height: 600px;
    max-height: calc(100dvh - 120px); max-width: calc(100vw - 40px); display: flex; flex-direction: column;
    background: white; border: 1px solid #19232b; box-shadow: 8px 8px 0 #19232b26; z-index: 2147483646; color: #19232b; }
  .cw-window--inline { position: static; width: 100%; height: 620px; max-width: none; max-height: none; box-shadow: none; }
  header { display: flex; justify-content: space-between; align-items: center; gap: 8px; padding: 17px 20px;
    border-bottom: 1px solid #d7dee4; }
  header > div { display: flex; align-items: center; gap: 9px; }
  h2 { font: 600 15px 'cw Bricolage', sans-serif; margin: 0; }
  .cw-window__dot { width: 7px; height: 7px; background: #164dff; }
  button { border: 0; background: transparent; font: 11px 'cw Manrope', sans-serif; padding: 6px; color: #52616c; cursor: pointer; }
  button:hover { color: #164dff; }
  button:focus-visible { outline: 3px solid #164dff; outline-offset: 2px; }
  .cw-window__cancel { color: #164dff; margin: 0 20px 10px; align-self: start; text-decoration: underline; }
  @media (max-width: 480px) {
    .cw-window:not(.cw-window--inline) { bottom: 0; right: 0; width: 100%; height: 100dvh; max-height: 100dvh; max-width: 100vw; }
    .cw-window--inline { height: 560px; }
    header { padding: 14px; } h2 { font-size: 13px; }
  }
</style>

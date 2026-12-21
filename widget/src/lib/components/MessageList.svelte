<script lang="ts">
  import { tick } from 'svelte';
  import type { Message as MessageType } from '../types/index.js';
  import Message from './Message.svelte';
  import TypingIndicator from './TypingIndicator.svelte';
  let { messages, isTyping, tenantId, apiUrl }: {
    messages: readonly MessageType[]; isTyping: boolean; tenantId: string; apiUrl: string;
  } = $props();
  let container = $state<HTMLDivElement>();
  $effect(() => {
    messages.length;
    isTyping;
    void tick().then(() => container?.scrollTo?.({ top: container.scrollHeight, behavior: 'auto' }));
  });
</script>

<div class="cw-messages" bind:this={container} role="log" aria-label="Konverzace" aria-live="polite" aria-relevant="additions">
  {#if messages.length === 0 && !isTyping}
    <div class="cw-messages__empty"><span aria-hidden="true">?</span>
      <h3>Co chcete zjistit?</h3><p>Zvolte vzorovou otázku nebo napište vlastní.<br />Odpověď si ověřte v původní pasáži.</p></div>
  {:else}
    {#each messages as message (message.id)}<Message {message} {tenantId} {apiUrl} />{/each}
    {#if isTyping}<div role="status" aria-label="Hledám podklady a připravuji odpověď"><TypingIndicator /></div>{/if}
  {/if}
</div>

<style>
  .cw-messages { flex: 1; min-height: 0; overflow-y: auto; padding: 24px; scrollbar-color: #b9c4cf transparent; }
  .cw-messages__empty { min-height: 280px; display: flex; flex-direction: column; justify-content: center; text-align: center; }
  .cw-messages__empty span { align-self: center; display: grid; place-items: center; width: 58px; height: 58px;
    color: #164dff; background: #eaf0ff; font: 700 38px 'cw Bricolage', sans-serif; transform: rotate(-6deg); }
  h3 { font: 600 26px 'cw Bricolage', sans-serif; margin: 20px 0 8px; }
  p { margin: 0; color: #52616c; line-height: 1.8; font-size: 13px; }
  @media (max-width: 600px) { .cw-messages { padding: 18px; } }
</style>

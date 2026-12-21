<script lang="ts">
  import { tick } from 'svelte';
  import { createChatStore } from '../stores/chat.svelte.js';
  import { getOrCreateSessionId } from '../utils/session.js';
  import ChatButton from './ChatButton.svelte';
  import ChatWindow from './ChatWindow.svelte';
  let { tenantId, apiUrl = '' }: { tenantId: string; apiUrl?: string } = $props();
  const store = $derived(createChatStore({ tenantId, sessionId: getOrCreateSessionId(tenantId), apiUrl }));
  let root = $state<HTMLDivElement>();
  $effect(() => {
    const current = store;
    return () => current.dispose();
  });
  async function toggle(): Promise<void> {
    if (store.isOpen) {
      store.close();
      await tick();
      root?.querySelector<HTMLButtonElement>('.cw-button')?.focus();
    } else {
      store.open();
      await tick();
      root?.querySelector<HTMLInputElement>('input[name="question"]')?.focus();
    }
  }
</script>
<svelte:window onkeydown={(event) => { if (event.key === 'Escape' && store.isOpen) { void toggle(); } }} />
<div class="cw-container" bind:this={root}>
  <ChatButton isOpen={store.isOpen} onClick={() => { void toggle(); }} />
  {#if store.isOpen}<ChatWindow {store} onClose={() => { void toggle(); }} />{/if}
</div>
<style>
  .cw-container { font-family: 'cw Manrope', sans-serif; font-size: 14px; line-height: 1.5; color: #19232b; }
  .cw-container :global(*) { box-sizing: border-box; }
  @media (prefers-reduced-motion: reduce) { .cw-container :global(*) { animation: none !important; scroll-behavior: auto !important; } }
</style>

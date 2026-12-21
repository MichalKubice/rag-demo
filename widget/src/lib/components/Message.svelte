<script lang="ts">
  import type { Message } from '../types/index.js';
  import CitationPreview from './CitationPreview.svelte';
  let { message, tenantId, apiUrl }: { message: Message; tenantId: string; apiUrl: string } = $props();
  const isUser = $derived(message.sender === 'user');
</script>

<article class="cw-message" class:cw-message--user={isUser} class:cw-message--error={message.type === 'error'}>
  <p class="cw-message__byline">{isUser ? 'Vaše otázka' : message.type === 'error' ? 'Požadavek se nezdařil' :
    message.insufficientEvidence ? 'V dokumentech chybí odpověď' : 'Odpověď podle dokumentů'}</p>
  {#if message.responseSource === 'mock'}<p class="cw-message__mock">Výslovně vložená testovací odpověď</p>{/if}
  {#if message.type === 'link' && message.linkUrl}
    <a href={message.linkUrl} target="_blank" rel="noopener noreferrer">{message.text}</a>
  {:else}<p class="cw-message__text">{message.text}</p>{/if}
  {#if message.citations.length}
    <div class="cw-message__citations" aria-label="Použité zdroje">
      {#each message.citations as citation}
        <CitationPreview {citation} generationId={message.generationId} {tenantId} {apiUrl} />
      {/each}
    </div>
  {/if}
</article>

<style>
  .cw-message { margin-bottom: 24px; padding: 0 0 0 16px; border-left: 2px solid #164dff; overflow-wrap: anywhere; }
  .cw-message--user { border-left-color: #b9c4cf; padding-top: 14px; padding-bottom: 14px; background: #f3f6f8; }
  .cw-message--error { border-left-color: #a02020; color: #a02020; }
  .cw-message__byline { color: #52616c; margin: 0 0 7px; font-size: 11px; font-weight: 700; }
  .cw-message__text { margin: 0; white-space: pre-wrap; font-size: 14px; line-height: 1.75; }
  .cw-message__mock { padding: 6px; background: #bde740; color: #19232b; font-weight: 700; }
  a { color: #164dff; }
</style>

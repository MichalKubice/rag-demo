<script lang="ts">
  import { onDestroy } from 'svelte';
  import type { Citation, SourceDetail } from '../types/index.js';
  import { getSource, listSources, errorText } from '../api/client.js';
  let { citation, generationId, tenantId, apiUrl }: {
    citation: Citation; generationId: string | null; tenantId: string; apiUrl: string;
  } = $props();
  let detail = $state<SourceDetail | null>(null);
  let loading = $state(false);
  let error = $state<string | null>(null);
  let notice = $state('');
  const controller = new AbortController();
  onDestroy(() => controller.abort());
  async function expand(event: Event): Promise<void> {
    if (!(event.currentTarget instanceof HTMLDetailsElement) || !event.currentTarget.open || loading) {
      return;
    }
    if (!citation.sourceId || !citation.sourceVersion || !citation.chunkId || !generationId) {
      error = 'Citace nemá úplnou publikovanou identitu.';
      return;
    }
    loading = true;
    detail = null;
    error = null;
    try {
      detail = await getSource(tenantId, citation.sourceId, generationId, citation.sourceVersion,
        apiUrl, citation.chunkId, controller.signal);
    } catch (failure) {
      if (!controller.signal.aborted) {
        error = errorText(failure);
      }
    } finally {
      loading = false;
    }
  }
  async function refresh(): Promise<void> {
    loading = true;
    try {
      await listSources(tenantId, apiUrl, controller.signal);
      notice = 'Publikovaný seznam byl obnoven. Položte otázku znovu pro citaci aktuální verze.';
    } catch (failure) {
      error = errorText(failure);
    } finally {
      loading = false;
    }
  }
</script>

<details class="cw-citation" ontoggle={expand}>
  <summary><span>{citation.title}</span><span class="cw-citation__arrow" aria-hidden="true">↗</span></summary>
  <p class="cw-citation__location">{citation.sectionPath ?? 'Původní pasáž'}{citation.page ? ` · strana ${citation.page}` : ''}</p>
  <blockquote>{citation.snippet}</blockquote>
  {#if loading}<p role="status">Načítám publikovanou pasáž…</p>{/if}
  {#if error}
    <p role="alert" class="cw-citation__error">{error}</p>
    <button type="button" onclick={refresh} disabled={loading}>Obnovit publikované zdroje</button>
  {/if}
  {#if notice}<p role="status">{notice}</p>{/if}
  {#if detail?.citationPassage}
    <p class="cw-citation__label">Celá citovaná pasáž</p>
    <p class="cw-citation__original">{detail.citationPassage.text}</p>
    <details class="cw-citation__source">
      <summary>Celý publikovaný zdroj</summary>
      {#each detail.passages as passage}
        <p class="cw-citation__location">{passage.sectionPath ?? 'Text'}{passage.page ? ` · strana ${passage.page}` : ''}</p>
        <p class="cw-citation__original">{passage.text}</p>
      {/each}
    </details>
  {/if}
  {#if citation.url}<a href={citation.url} target="_blank" rel="noopener noreferrer">Veřejný odkaz ↗</a>{/if}
  <p class="cw-citation__version">Verze zdroje {citation.sourceVersion?.slice(0, 12) ?? 'neuvedena'}
    · generace {generationId?.slice(0, 8) ?? 'neuvedena'}</p>
</details>

<style>
  .cw-citation { margin-top: 12px; border: 1px solid #b9c4cf; background: white; padding: 12px; color: #19232b; }
  summary { display: flex; gap: 14px; justify-content: space-between; cursor: pointer; font-weight: 700; }
  summary:focus-visible, button:focus-visible, a:focus-visible { outline: 3px solid #164dff; outline-offset: 3px; }
  .cw-citation__arrow { color: #164dff; }
  blockquote { border-left: 3px solid #bde740; padding-left: 12px; margin: 14px 0; white-space: pre-wrap; }
  .cw-citation__location, .cw-citation__version { font-size: 11px; overflow-wrap: anywhere; color: #52616c; }
  .cw-citation__label { font-size: 12px; font-weight: 700; margin-top: 20px; }
  .cw-citation__original { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.7; font-size: 13px; }
  .cw-citation__source { border-top: 1px solid #d7dee4; padding-top: 12px; margin: 16px 0; }
  .cw-citation__error { color: #a02020; }
  button { border: 1px solid #164dff; background: white; padding: 10px; color: #164dff; font: inherit; cursor: pointer; }
  a { color: #164dff; }
</style>

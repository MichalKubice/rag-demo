<script lang="ts">
  import type { SourceList, SourceDetail, SourceSummary } from '../types/index.js';
  import { getSource, listSources, errorText } from '../api/client.js';
  let { tenantId, apiUrl }: { tenantId: string; apiUrl: string } = $props();
  let sources = $state<SourceList | null>(null);
  let selected = $state<SourceDetail | null>(null);
  let error = $state<string | null>(null);
  let loading = $state(false);
  let controller: AbortController | null = null;
  let revision = 0;
  async function reload(): Promise<void> {
    controller?.abort();
    const current = ++revision;
    controller = new AbortController();
    selected = null;
    sources = null;
    error = null;
    loading = true;
    try {
      const result = await listSources(tenantId, apiUrl, controller.signal);
      if (current === revision) { sources = result; }
    } catch (failure) {
      if (current === revision) { error = errorText(failure); }
    } finally {
      if (current === revision) { loading = false; }
    }
  }
  $effect(() => {
    tenantId;
    apiUrl;
    void reload();
    return () => { revision += 1; controller?.abort(); };
  });
  async function inspect(source: SourceSummary): Promise<void> {
    if (!sources || loading) { return; }
    const current = revision;
    loading = true;
    error = null;
    selected = null;
    try {
      const detail = await getSource(tenantId, source.sourceId, sources.generationId, source.sourceVersion,
        apiUrl, undefined, controller?.signal);
      if (current === revision) { selected = detail; }
    } catch (failure) {
      if (current === revision) { error = errorText(failure); }
    } finally {
      if (current === revision) { loading = false; }
    }
  }
</script>
<aside class="cw-sources" aria-label="Publikované zdroje">
  <div class="cw-sources__heading"><h2>Podklady</h2><button type="button" onclick={reload} aria-label="Obnovit seznam zdrojů">↻</button></div>
  <p class="cw-sources__intro">Původní texty. Jen publikovaná verze.<br />Ukázkový korpus pod licencí CC0.</p>
  {#if loading}<p role="status">Načítám podklady…</p>{/if}
  {#if error}<p role="alert" class="cw-sources__error">{error}</p>{/if}
  {#if sources}
    <p class="cw-sources__generation">Generace {sources.generationId.slice(0, 8)} · {sources.sources.length} zdrojů</p>
    <div class="cw-sources__list">
      {#each sources.sources as source}
        <button type="button" onclick={() => { void inspect(source); }} disabled={loading}
          aria-pressed={selected?.source.sourceId === source.sourceId}>
          <span class="cw-sources__kind">{source.kind === 'markdown' ? 'MD' : source.kind === 'text' ? 'TXT' : source.kind.toUpperCase()}</span>
          <span>{source.title}<small>{source.sourceVersion.slice(0, 10)}</small></span><span aria-hidden="true">↗</span>
        </button>
      {/each}
    </div>
  {/if}
  {#if selected}
    <section class="cw-sources__detail" aria-label="Původní zdroj">
      <h3>{selected.source.title}</h3>
      {#each selected.passages as passage}
        <p class="cw-sources__location">{passage.sectionPath ?? 'Text'}{passage.page ? ` · strana ${passage.page}` : ''}</p>
        <p class="cw-sources__text">{passage.text}</p>
      {/each}
      {#if selected.source.url}<a href={selected.source.url} target="_blank" rel="noopener noreferrer">Veřejný zdroj ↗</a>{/if}
    </section>
  {/if}
  <p class="cw-sources__note">ID zdroje a jeho verze ověřují původ. Správnost odpovědi posuďte podle citované pasáže.</p>
</aside>
<style>
  .cw-sources { min-width: 0; border-top: 3px solid #19232b; padding-top: 16px; }
  .cw-sources__heading { display: flex; justify-content: space-between; align-items: center; }
  h2 { font: 600 22px 'cw Bricolage', sans-serif; margin: 0; }
  .cw-sources__heading button { border: 1px solid #c5cfd7; background: white; font-size: 20px; padding: 2px 10px; cursor: pointer; }
  .cw-sources__intro, .cw-sources__note { font-size: 12px; line-height: 1.8; color: #52616c; }
  .cw-sources__generation { font-size: 10px; margin: 20px 0 10px; color: #52616c; }
  .cw-sources__list { display: grid; gap: 0; border-top: 1px solid #d7dee4; }
  .cw-sources__list button { width: 100%; display: flex; align-items: center; justify-content: space-between; gap: 10px;
    padding: 14px 0; border: 0; border-bottom: 1px solid #d7dee4; background: transparent; text-align: left;
    font: 600 12px 'cw Manrope', sans-serif; cursor: pointer; color: #19232b; }
  .cw-sources__list button[aria-pressed='true'] { color: #164dff; }
  .cw-sources__list button:disabled { opacity: 0.6; cursor: wait; }
  .cw-sources__kind { font-size: 9px; background: #edf2f6; padding: 6px 4px; min-width: 26px; text-align: center; }
  small { display: block; font-size: 9px; color: #52616c; font-weight: 400; margin-top: 4px; }
  .cw-sources__detail { margin-top: 20px; max-height: 470px; overflow: auto; border: 1px solid #c5cfd7; padding: 12px; }
  h3 { font-size: 15px; }
  .cw-sources__location { font-size: 10px; color: #52616c; font-weight: 700; }
  .cw-sources__text { white-space: pre-wrap; overflow-wrap: anywhere; font-size: 12px; line-height: 1.8; }
  .cw-sources__note { border-top: 1px solid #d7dee4; padding-top: 14px; margin-top: 25px; }
  .cw-sources__error { color: #a02020; font-size: 12px; line-height: 1.7; }
  button:focus-visible, a:focus-visible { outline: 3px solid #164dff; outline-offset: 3px; }
  a { color: #164dff; font-size: 12px; }
</style>

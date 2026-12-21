<script lang="ts">
  import { createChatStore } from '../lib/stores/chat.svelte.js';
  import { getOrCreateSessionId } from '../lib/utils/session.js';
  import ChatWindow from '../lib/components/ChatWindow.svelte';
  import SourcePanel from '../lib/components/SourcePanel.svelte';
  const bases = [
    { id: 'demo', name: 'Modrý kufr', category: 'Obchod & péče o vybavení', description: 'Doprava, platby, opravy a záruka.',
      symbol: 'MK', questions: ['Jaké jsou možnosti dopravy?', 'Jak funguje oprava zipu u řady MK-27?', 'Co kryje prodloužená záruka?', 'Prodáváte cestovní pojištění?'] },
    { id: 'atelier', name: 'Zelené kolo', category: 'Dílna & výlety', description: 'Půjčovna, servis, kurzy a bezpečnost.',
      symbol: 'ZK', questions: ['Jak si půjčím městské kolo?', 'Co mám udělat při poškození kola?', 'Co si vzít na cyklovýlet?', 'Poskytujete pronájem automobilů?'] },
  ];
  let tenantId = $state('demo');
  const base = $derived(bases.find((value) => value.id === tenantId) ?? bases[0]!);
  const store = $derived(createChatStore({ tenantId, sessionId: getOrCreateSessionId(tenantId), apiUrl: window.location.origin }));
  $effect(() => { const current = store; return () => current.dispose(); });
  function choose(id: string): void {
    if (id === tenantId) { return; }
    store.dispose();
    tenantId = id;
  }
  function ask(question: string): void {
    store.clearMessages();
    void store.sendMessage(question);
  }
</script>

<svelte:head><title>Podloženě. | České RAG demo</title><meta name="description" content="Položte otázku dvěma českým ukázkovým znalostním bázím a ověřte odpověď v publikovaném zdroji." /></svelte:head>
<div class="demo">
  <header class="demo-nav"><a class="demo-brand" href="/demo/" aria-label="Podloženě, úvod"><span class="demo-mark" aria-hidden="true">p.</span>podloženě<span class="demo-brand__dot">.</span></a>
    <div class="demo-nav__right"><span class="demo-badge">České RAG demo</span><a href="/embed/">Ukázka widgetu ↗</a></div></header>
  <main>
    <section class="demo-hero" aria-labelledby="demo-title">
      <div><p class="demo-eyebrow"><span aria-hidden="true"></span>ODPOVĚĎ MÁ MÍT OPORU</p>
        <h1 id="demo-title">Zeptejte se.<br /><span>Ověřte zdroj.</span></h1></div>
      <div class="demo-hero__note"><div class="demo-note-mark" aria-hidden="true">↙</div><p>Dvě znalostní báze. Původní dokumenty.<br />Každá odpověď má ukázat, odkud vychází.</p>
        <a href="#jak-to-funguje">Jak to funguje <span aria-hidden="true">↓</span></a></div>
    </section>
    <section class="demo-workbench" aria-label="Pracovní plocha znalostních bází">
      <aside class="demo-controls" aria-label="Výběr báze a vzorové otázky">
        <p class="demo-section-label">ZNALOSTNÍ BÁZE</p>
        <div class="demo-bases" role="group" aria-label="Znalostní báze">
          {#each bases as item}<button class="demo-base" class:demo-base--active={tenantId === item.id} type="button"
            onclick={() => choose(item.id)} aria-pressed={tenantId === item.id}>
            <span class="demo-base__symbol" class:demo-base__symbol--green={item.id === 'atelier'}>{item.symbol}</span>
            <span><strong>{item.name}</strong><small>{item.category}</small></span><span class="demo-base__check" aria-hidden="true">{tenantId === item.id ? '↗' : '+'}</span>
          </button>{/each}
        </div>
        <p class="demo-base-description">{base.description}</p>
        <div class="demo-presets"><p class="demo-section-label">ZKUSTE SE ZEPTAT</p>
          {#each base.questions as question}<button type="button" onclick={() => ask(question)}>{question}<span aria-hidden="true">↗</span></button>{/each}
        </div>
        <div class="demo-privacy"><span aria-hidden="true">↳</span><p>Konverzace zůstává v paměti tohoto okna. Změna báze nebo reload ji vymaže.</p></div>
      </aside>
      <div class="demo-chat"><ChatWindow {store} inline title={base.name} /></div>
      <SourcePanel {tenantId} apiUrl={window.location.origin} />
    </section>
    <section class="demo-pipeline" id="jak-to-funguje" aria-labelledby="pipeline-title">
      <div><p class="demo-section-label">UVNITŘ SYSTÉMU</p><h2 id="pipeline-title">Od otázky<br />k původní pasáži.</h2></div>
      <div class="demo-pipeline__body"><div class="demo-flow"><span>Otázka + historie</span><span aria-hidden="true">→</span><span>Publikovaná generace</span><span aria-hidden="true">→</span><span>Vybraný kontext</span><span aria-hidden="true">→</span><span>Odpověď + citace</span></div>
        <p>Server podporuje dense, dense + rerank a dense + BM25/RRF + rerank. Režim a limity řídí server.
          Historie pomáhá s návazností, důkazem jsou pouze původní dokumenty.</p>
      </div>
    </section>
  </main>
  <footer><span>Podloženě. České dokumenty, dohledatelné odpovědi.</span><span>Autorský ukázkový korpus · CC0</span></footer>
</div>

<style>
  :global(body) { margin: 0; background: #fff; color: #19232b; font-family: 'cw Manrope', sans-serif; }
  :global(*) { box-sizing: border-box; }
  :global(button), :global(input) { font-family: inherit; }
  :global(button:focus-visible), :global(a:focus-visible), :global(summary:focus-visible) { outline: 3px solid #164dff; outline-offset: 4px; }
  :global(html) { scroll-behavior: smooth; }
  .demo { max-width: 1500px; margin: 0 auto; }
  .demo-nav { display: flex; justify-content: space-between; align-items: center; padding: 23px 48px; border-bottom: 1px solid #d7dee4; }
  .demo-brand { display: flex; align-items: center; color: #19232b; text-decoration: none; font: 700 27px 'cw Bricolage', sans-serif; letter-spacing: -1px; }
  .demo-mark { width: 36px; height: 36px; display: grid; place-items: center; background: #164dff; color: white; font-size: 28px; margin-right: 12px; letter-spacing: -3px; padding-right: 4px; }
  .demo-brand__dot { color: #164dff; }
  .demo-nav__right { display: flex; align-items: center; gap: 22px; font-size: 11px; }
  .demo-nav__right a { color: #19232b; text-decoration: none; }
  .demo-badge { padding: 7px 10px; border: 1px solid #d7dee4; }
  main { padding: 0 48px; }
  .demo-hero { display: flex; justify-content: space-between; align-items: end; padding: 45px 0 40px; gap: 30px; }
  .demo-eyebrow { font-size: 10px; letter-spacing: 1.4px; font-weight: 700; display: flex; align-items: center; gap: 8px; margin: 0 0 16px; }
  .demo-eyebrow span { width: 6px; height: 6px; background: #164dff; }
  h1 { font: 600 clamp(45px, 4.8vw, 68px)/1.02 'cw Bricolage', sans-serif; letter-spacing: -2.6px; margin: 0; }
  h1 > span { color: #164dff; }
  .demo-hero__note { width: 360px; padding-bottom: 3px; }
  .demo-note-mark { display: inline-grid; place-items: center; height: 35px; width: 35px; font-size: 25px; background: #bde740; transform: rotate(6deg); }
  .demo-hero__note p { font-size: 13px; line-height: 1.8; margin: 15px 0 10px; }
  .demo-hero__note a { color: #52616c; font-size: 11px; }
  .demo-workbench { display: grid; grid-template-columns: 235px minmax(0, 1fr) 250px; gap: 24px; padding-bottom: 45px; }
  .demo-section-label { font-size: 10px; letter-spacing: 1.2px; font-weight: 700; margin: 0 0 15px; }
  .demo-controls { border-top: 3px solid #19232b; padding-top: 20px; }
  .demo-bases { display: grid; gap: 9px; }
  .demo-base { width: 100%; display: flex; align-items: center; gap: 10px; text-align: left; border: 1px solid #c5cfd7;
    padding: 14px 11px; color: #19232b; background: white; cursor: pointer; }
  .demo-base--active { border-color: #164dff; background: #edf2ff; box-shadow: inset 3px 0 #164dff; }
  .demo-base__symbol { display: grid; place-items: center; width: 34px; height: 34px; background: #164dff; color: white; font: 600 12px 'cw Bricolage', sans-serif; }
  .demo-base__symbol--green { background: #bde740; color: #19232b; }
  .demo-base strong { display: block; font: 600 16px 'cw Bricolage', sans-serif; }
  .demo-base small { font-size: 9px; color: #52616c; display: block; margin-top: 4px; }
  .demo-base__check { margin-left: auto; font-size: 16px; color: #164dff; }
  .demo-base-description { font-size: 11px; color: #52616c; line-height: 1.8; margin: 17px 0 32px; }
  .demo-presets button { border: 0; border-top: 1px solid #d7dee4; width: 100%; display: flex; justify-content: space-between;
    gap: 15px; background: white; color: #19232b; text-align: left; font-size: 11px; line-height: 1.7; padding: 13px 0; cursor: pointer; }
  .demo-presets button:hover { color: #164dff; }
  .demo-presets button:last-child { border-bottom: 1px solid #d7dee4; }
  .demo-presets button span { color: #164dff; }
  .demo-privacy { display: flex; gap: 10px; margin-top: 26px; font-size: 10px; line-height: 1.9; color: #52616c; }
  .demo-privacy span { font-size: 25px; color: #164dff; }
  .demo-privacy p { margin: 0; }
  .demo-chat { min-width: 0; }
  .demo-pipeline { border-top: 1px solid #19232b; display: grid; grid-template-columns: 235px 1fr; gap: 24px; padding: 35px 0; }
  h2 { font: 600 29px/1.2 'cw Bricolage', sans-serif; letter-spacing: -0.5px; margin: 0; }
  .demo-pipeline__body { min-width: 0; }
  .demo-flow { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; font-size: 11px; font-weight: 700; }
  .demo-flow span:nth-child(even) { color: #164dff; }
  .demo-pipeline__body p { font-size: 12px; line-height: 1.9; color: #52616c; max-width: 760px; }
  footer { border-top: 1px solid #d7dee4; padding: 24px 48px; display: flex; justify-content: space-between; gap: 15px; font-size: 10px; color: #52616c; }
  @media (max-width: 1150px) { .demo-workbench { grid-template-columns: 205px minmax(0, 1fr); } :global(.cw-sources) { grid-column: 1 / -1; } }
  @media (max-width: 700px) {
    .demo-nav { padding: 18px 20px; } .demo-brand { font-size: 23px; } .demo-badge { display: none; }
    main { padding: 0 20px; } .demo-hero { padding: 32px 0; display: block; }
    h1 { font-size: 48px; letter-spacing: -2px; } .demo-hero__note { width: auto; display: flex; gap: 12px; align-items: center; margin-top: 23px; }
    .demo-hero__note p { margin: 0; font-size: 11px; } .demo-hero__note a { display: none; }
    .demo-workbench { display: flex; flex-direction: column; gap: 24px; }
    .demo-bases { grid-template-columns: 1fr 1fr; } .demo-base { padding: 10px 8px; gap: 6px; }
    .demo-base strong { font-size: 14px; } .demo-base small { font-size: 8px; } .demo-base__check { display: none; }
    .demo-base__symbol { width: 24px; height: 30px; font-size: 9px; flex-shrink: 0; }
    .demo-base-description { margin: 12px 0 20px; } .demo-presets { display: grid; grid-template-columns: 1fr 1fr; gap: 0 14px; }
    .demo-presets > p { grid-column: 1 / -1; } .demo-privacy { display: none; }
    .demo-pipeline { grid-template-columns: 1fr; } h2 br { display: none; } footer { padding: 20px; flex-direction: column; }
  }
  @media (prefers-reduced-motion: reduce) { :global(*) { animation: none !important; scroll-behavior: auto !important; } }
</style>

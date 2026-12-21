<script lang="ts">
  let { onSend, disabled = false }: { onSend: (text: string) => void; disabled?: boolean } = $props();
  let inputValue = $state('');
  function submit(event: Event): void {
    event.preventDefault();
    if (inputValue.trim() && !disabled) {
      onSend(inputValue.trim());
      inputValue = '';
    }
  }
</script>

<form class="cw-input" onsubmit={submit}>
  <label>Vaše otázka
    <input name="question" type="text" placeholder="Například: Jak funguje vrácení zboží?" bind:value={inputValue}
      {disabled} maxlength="1000" autocomplete="off" />
  </label>
  <button type="submit" disabled={disabled || !inputValue.trim()} aria-label="Odeslat otázku">↗</button>
</form>
<p class="cw-input__hint">Historie je jen v tomto okně. Nová konverzace ji vymaže.</p>

<style>
  .cw-input { display: flex; align-items: end; gap: 10px; padding: 18px 20px 6px; border-top: 1px solid #d7dee4; }
  label { flex: 1; min-width: 0; font-weight: 700; font-size: 11px; }
  input { width: 100%; margin-top: 8px; box-sizing: border-box; border: 1px solid #a6b4be; background: white;
    padding: 13px; font: 13px 'cw Manrope', sans-serif; color: #19232b; }
  button { border: 0; width: 46px; height: 46px; background: #164dff; color: white; font-size: 27px; cursor: pointer; }
  button:hover:not(:disabled) { background: #0c35c7; }
  button:disabled { background: #d7dee4; color: #52616c; cursor: not-allowed; }
  input:focus-visible, button:focus-visible { outline: 3px solid #164dff; outline-offset: 3px; }
  .cw-input__hint { padding: 0 20px 14px; margin: 0; color: #52616c; font-size: 10px; line-height: 1.6; }
</style>

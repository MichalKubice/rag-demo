<script lang="ts">
  let { isOpen, onClick }: { isOpen: boolean; onClick: () => void } = $props();
</script>
<button class="cw-button" type="button" onclick={onClick} aria-expanded={isOpen}
  aria-label={isOpen ? 'Zavřít chat' : 'Otevřít chat'}>{isOpen ? '×' : 'Zeptat se ↗'}</button>
<style>
  .cw-button { position: fixed; right: 20px; bottom: 20px; height: 50px; padding: 0 20px; border: 1px solid #164dff;
    background: #164dff; color: white; font: 700 14px 'cw Manrope', sans-serif; cursor: pointer; z-index: 2147483647;
    box-shadow: 4px 4px 0 #19232b30; }
  .cw-button:hover { background: #0c35c7; }
  .cw-button:focus-visible { outline: 3px solid #19232b; outline-offset: 4px; }
  @media (max-width: 480px) { .cw-button[aria-expanded='true'] { display: none; } }
</style>

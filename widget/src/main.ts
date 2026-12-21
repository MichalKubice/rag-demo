import { mount, unmount } from 'svelte';
import ChatWidget from './lib/components/ChatWidget.svelte';
import { getWidgetConfigFromScriptTag, findWidgetScript, validateApiUrl } from './lib/config/widget-config.js';
import { installFonts } from './lib/fonts.js';

interface WidgetOptions { tenantId: string; apiUrl?: string }
interface WidgetHandle { destroy: () => Promise<void> }
declare global { interface Window { ChatWidget: { init: (options: WidgetOptions) => WidgetHandle } } }

function initWidget(options: WidgetOptions): WidgetHandle {
  if (!/^[a-zA-Z0-9_-]{1,64}$/.test(options.tenantId)) {
    throw new Error('[ChatWidget] Invalid tenant ID');
  }
  const apiUrl = validateApiUrl(options.apiUrl ?? window.location.origin);
  installFonts();
  const container = document.createElement('div');
  container.className = 'chat-widget-root';
  const shadow = container.attachShadow({ mode: 'open' });
  const target = document.createElement('div');
  shadow.appendChild(target);
  const style = document.createElement('style');
  style.textContent = ':host{all:initial}*{box-sizing:border-box}';
  shadow.appendChild(style);
  document.body.appendChild(container);
  const instance = mount(ChatWidget, { target, props: { tenantId: options.tenantId, apiUrl } });
  return { destroy: async () => { await unmount(instance); container.remove(); } };
}

function autoInit(): void {
  const script = findWidgetScript();
  if (!script) { return; }
  try {
    const config = getWidgetConfigFromScriptTag(script);
    const start = () => initWidget({ tenantId: config.tenantId, apiUrl: config.apiBaseUrl });
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', start, { once: true });
    } else { start(); }
  } catch (error) {
    console.error('[ChatWidget]', error instanceof Error ? error.message : 'Invalid widget configuration');
  }
}
autoInit();
window.ChatWidget = { init: initWidget };

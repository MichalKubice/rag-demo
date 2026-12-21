# Widget and demo page

Svelte 5 chat widget, built as a single script (`dist/widget.js`, Shadow DOM, styles prefixed `cw-`), plus the demo page (`dist-demo/`). The Node API serves `/demo/`, `/embed/` and `/widget.js`. The interface is in Czech.

```sh
npm ci
npm run check
npm test
npm run build
npm run dev      # Vite dev server, proxies /v1 to localhost:3000
```

## Embed

```html
<script src="/widget.js" data-tenant="demo" defer></script>
```

For another origin set `data-api` to the Node API origin (HTTPS, no path; HTTP only for localhost) and allow the host page's origin in the tenant file. Or initialise from code:

```js
const widget = window.ChatWidget.init({ tenantId: 'demo', apiUrl: window.location.origin });
widget.destroy();
```

The widget sends the text, tenant, session id and at most six messages of history to `POST /v1/chat`. History lives in memory only. Citations expand through `/v1/sources/...` and show the original passage, section and PDF page.

## Fonts

Bricolage Grotesque and Manrope are bundled as WOFF2 under the SIL Open Font License 1.1, so the widget loads nothing from the internet. Licenses and upstream links are in `src/assets/fonts/`.

import { defineConfig } from 'vite';
import { svelte } from '@sveltejs/vite-plugin-svelte';
import { fileURLToPath } from 'node:url';

export default defineConfig({
  base: '/demo/',
  plugins: [svelte()],
  build: { outDir: 'dist-demo', rollupOptions: { input: {
    index: fileURLToPath(new URL('./index.html', import.meta.url)),
    embed: fileURLToPath(new URL('./embed.html', import.meta.url)),
  } } },
});

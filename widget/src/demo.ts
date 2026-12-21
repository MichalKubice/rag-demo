import { mount } from 'svelte';
import DemoApp from './demo/DemoApp.svelte';
import { installFonts } from './lib/fonts.js';
installFonts();
const target = document.getElementById('demo-root');
if (target) {
  mount(DemoApp, { target });
}

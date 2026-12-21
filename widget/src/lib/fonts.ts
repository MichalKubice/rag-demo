import displayLatin from '../assets/fonts/bricolagegrotesque-latin.woff2?inline';
import displayExtended from '../assets/fonts/bricolagegrotesque-latin-ext.woff2?inline';
import bodyLatin from '../assets/fonts/manrope-latin.woff2?inline';
import bodyExtended from '../assets/fonts/manrope-latin-ext.woff2?inline';

export function installFonts(): void {
  if (document.getElementById('cw-font-faces')) {
    return;
  }
  const style = document.createElement('style');
  style.id = 'cw-font-faces';
  const extended = 'U+0100-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF';
  const latin = 'U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+2074,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD';
  style.textContent = [['cw Bricolage', displayLatin, latin], ['cw Bricolage', displayExtended, extended],
    ['cw Manrope', bodyLatin, latin], ['cw Manrope', bodyExtended, extended]].map(([family, source, range]) =>
      `@font-face{font-family:'${family}';font-style:normal;font-weight:400 700;font-display:swap;src:url('${source}') format('woff2');unicode-range:${range};}`).join('');
  document.head.appendChild(style);
}

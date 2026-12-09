// Build da interface: copia fontes e ECharts para static/ e compila o Tailwind (sem CDN).
//   cd web && npm run build
import { cpSync, mkdirSync } from 'node:fs';
import { execSync } from 'node:child_process';

const fonts = [
  ...[500, 600, 700].map(w => `urbanist-latin-${w}-normal.woff2`)
    .map(f => [`node_modules/@fontsource/urbanist/files/${f}`, f]),
  ...[400, 500].map(w => `jetbrains-mono-latin-${w}-normal.woff2`)
    .map(f => [`node_modules/@fontsource/jetbrains-mono/files/${f}`, f]),
  ['node_modules/material-symbols/material-symbols-outlined.woff2', 'material-symbols-outlined.woff2'],
];
mkdirSync('static/fonts', { recursive: true });
mkdirSync('static/vendor', { recursive: true });
for (const [src, name] of fonts) cpSync(src, `static/fonts/${name}`);
cpSync('node_modules/echarts/dist/echarts.min.js', 'static/vendor/echarts.min.js');
execSync('npx tailwindcss -i src/app.css -o static/app.css --minify', { stdio: 'inherit' });
console.log('Build ok: static/app.css, static/fonts/, static/vendor/echarts.min.js');

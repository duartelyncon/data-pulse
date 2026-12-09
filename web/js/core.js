// Núcleo compartilhado das telas: menu lateral em grupos, cabeçalho com breadcrumb e busca (Ctrl+K),
// chip de variação, sparkline, API e formatação.
// Cada página tem <body data-page="..." data-title="..."> e um <main> com o conteúdo próprio;
// o menu e o cabeçalho são montados aqui.

/* ------------------------------------------------------------------ API */
export async function api(path, opts = {}) {
  const o = { ...opts, headers: { ...(opts.headers || {}) } };
  if (o.method && o.method !== 'GET') o.headers['X-Dashboard'] = '1';
  if (o.json !== undefined) {
    o.headers['Content-Type'] = 'application/json';
    o.body = JSON.stringify(o.json);
    delete o.json;
  }
  const r = await fetch(path, o);
  const ct = r.headers.get('content-type') || '';
  const body = ct.includes('application/json') ? await r.json() : await r.text();
  if (!r.ok) {
    const d = body && body.detail;
    const msg = d && d.errors ? d.errors.join(' ') : (typeof d === 'string' ? d : (Array.isArray(d) ? d.map(x => x.msg).join(' ') : `Erro ${r.status}`));
    const err = new Error(msg);
    err.status = r.status;
    throw err;
  }
  return body;
}

/* ------------------------------------------------------------------ formatação (pt-BR) */
const nf0 = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 0 });
const nf1 = new Intl.NumberFormat('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const nf2 = new Intl.NumberFormat('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export const isNum = v => typeof v === 'number' && isFinite(v);
export const fmtInt = v => (isNum(v) ? nf0.format(Math.round(v)) : '—');
export function fmtCompact(v) {
  if (!isNum(v)) return '—';
  const a = Math.abs(v);
  if (a >= 1e6) return nf2.format(v / 1e6) + ' mi';
  if (a >= 1e4) return nf1.format(v / 1e3) + ' mil';
  return nf0.format(Math.round(v));
}
export const fmtMoney = v => (isNum(v) ? 'R$ ' + fmtCompact(v) : '—');
export const fmtDec = (v, d = 1) => (isNum(v) ? new Intl.NumberFormat('pt-BR', { minimumFractionDigits: d, maximumFractionDigits: d }).format(v) : '—');
export function fmtPct(v, d = 1) {
  if (!isNum(v)) return '—';
  return (v > 0 ? '+' : '') + fmtDec(v, d) + '%';
}
export function arrowPct(v, d = 1) {
  if (!isNum(v)) return '—';
  return (v >= 0 ? '↗ ' : '↘ ') + fmtPct(v, d);
}
export function parseDate(s) {
  if (!s) return null;
  const [y, m, d] = String(s).slice(0, 10).split('-').map(Number);
  return new Date(y, m - 1, d);
}
export function fmtDate(s, withYear = true) {
  const d = parseDate(s);
  if (!d) return '—';
  const dd = String(d.getDate()).padStart(2, '0'), mm = String(d.getMonth() + 1).padStart(2, '0');
  return withYear ? `${dd}/${mm}/${d.getFullYear()}` : `${dd}/${mm}`;
}
export function fmtDateTime(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  const p = n => String(n).padStart(2, '0');
  return `${p(d.getDate())}/${p(d.getMonth() + 1)} ${p(d.getHours())}:${p(d.getMinutes())}`;
}
export function fmtWhen(iso) {
  if (!iso) return 'nunca';
  const d = new Date(iso), now = new Date();
  const p = n => String(n).padStart(2, '0');
  const hm = `${p(d.getHours())}:${p(d.getMinutes())}`;
  const day = new Date(d.getFullYear(), d.getMonth(), d.getDate());
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const diff = Math.round((today - day) / 86400000);
  if (diff === 0) return `hoje ${hm}`;
  if (diff === 1) return `ontem ${hm}`;
  return `${p(d.getDate())}/${p(d.getMonth() + 1)} ${hm}`;
}
export const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const isoDate = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

/* classes de texto por sinal (design) */
export const TXT_UP = 'text-light-success-text dark:text-dark-success-text';
export const TXT_DOWN = 'text-light-error-text dark:text-dark-error-text';
export const TXT_MUTED = 'text-light-on-surface-variant dark:text-dark-on-surface-variant';
export const deltaCls = v => (!isNum(v) ? TXT_MUTED : v >= 0 ? TXT_UP : TXT_DOWN);

/* ícone por tipo de anotação (os tipos se distinguem por ícone, não por cor) */
export function noteIcon(type) {
  const t = type || '';
  if (t.startsWith('Migração')) return 'swap_horiz';
  if (t.startsWith('Troca de tema')) return 'palette';
  if (t.startsWith('Mudança no GTM')) return 'data_object';
  if (t.startsWith('Publicação')) return 'article';
  if (t.startsWith('Mudança técnica')) return 'build';
  if (t.startsWith('Campanha')) return 'campaign';
  if (t.startsWith('Problema')) return 'report';
  return 'sticky_note_2';
}

/* cores dos tipos de anotação (tela antiga; mantido por compatibilidade) */
export function noteTypeCls(type) {
  const t = type || '';
  if (t.startsWith('Migração') || t.startsWith('Problema')) return 'bg-light-error-container dark:bg-dark-error-container text-light-error-text dark:text-dark-error-text';
  if (t.startsWith('Troca de tema') || t.startsWith('Mudança técnica')) return 'bg-light-primary-container dark:bg-dark-primary-container text-light-primary-accent dark:text-dark-primary-accent';
  if (t.startsWith('Mudança no GTM') || t.startsWith('Campanha')) return 'bg-light-warning-container dark:bg-dark-warning-container text-light-warning-text dark:text-dark-warning-text';
  if (t.startsWith('Publicação')) return 'bg-light-success-container dark:bg-dark-success-container text-light-success-text dark:text-dark-success-text';
  return 'bg-light-stable-container dark:bg-dark-stable-container text-light-on-surface-variant dark:text-dark-on-surface-variant';
}

/* selos de severidade e revisão de alertas (design: alertas.html) */
export function sevBadge(sev) {
  if (sev === 'critical') return '<span class="inline-flex items-center gap-xs px-sm py-xs rounded-sm bg-light-error-container dark:bg-dark-error-container text-light-error-text dark:text-dark-error-text font-label text-label-sm whitespace-nowrap"><span class="material-symbols-outlined text-[14px]">error</span>Crítico ↘↘</span>';
  if (sev === 'attention') return '<span class="inline-flex items-center gap-xs px-sm py-xs rounded-sm bg-light-warning-container dark:bg-dark-warning-container text-light-warning-text dark:text-dark-warning-text font-label text-label-sm whitespace-nowrap"><span class="material-symbols-outlined text-[14px]">warning</span>Atenção ↘</span>';
  return '<span class="inline-flex items-center gap-xs px-sm py-xs rounded-sm bg-dark-success-container text-dark-success-text font-label text-label-sm whitespace-nowrap"><span class="material-symbols-outlined text-[14px]">trending_up</span>Alta ↗</span>';
}
export function reviewPill(a) {
  if (a.status === 'closed') return '<span class="px-sm py-xs rounded-sm bg-light-stable-container dark:bg-dark-stable-container text-light-on-surface-variant dark:text-dark-on-surface-variant font-label text-label-sm whitespace-nowrap" data-tip="A condição deixou de valer">Encerrado</span>';
  if (a.review === 'seen') return '<span class="px-sm py-xs rounded-sm bg-light-surface-container-high dark:bg-dark-surface-container-high text-light-on-surface-variant dark:text-dark-on-surface-variant font-label text-label-sm">Visto</span>';
  if (a.review === 'resolved') return '<span class="px-sm py-xs rounded-sm bg-light-success-container dark:bg-dark-success-container text-light-success-text dark:text-dark-success-text font-label text-label-sm">Resolvido</span>';
  return '<span class="px-sm py-xs rounded-sm bg-light-primary-container dark:bg-dark-primary-container text-light-primary-accent dark:text-dark-primary-accent font-label text-label-sm">Novo</span>';
}
/** Período do alerta: o que estiver escrito no texto (dd/mm a dd/mm) ou a semana que termina na data. */
export function alertPeriod(a) {
  const m = (a.text || '').match(/(\d{2}\/\d{2}(?:\/\d{4})?) a (\d{2}\/\d{2}(?:\/\d{4})?)/);
  if (m) return `${m[1].slice(0, 5)} a ${m[2].slice(0, 5)}`;
  if (a.group === 'performance' && a.date) {
    const end = parseDate(a.date);
    const start = new Date(end.getTime() - 6 * 86400000);
    return `${fmtDate(isoDate(start), false)} a ${fmtDate(a.date, false)}`;
  }
  return a.date ? `até ${fmtDate(a.date, false)}` : '—';
}

/* texto de insight com o número destacado num "chip" (design: carrossel de insights) */
const INSIGHT_CHIP = {
  error: 'border-error/30 text-light-error-text dark:text-dark-error-text',
  warning: 'border-warning/30 text-light-warning-text dark:text-dark-warning-text',
  success: 'border-success/30 text-light-success-text dark:text-dark-success-text',
  info: 'border-dark-outline text-light-primary-accent dark:text-dark-primary-accent',
};
export function insightHtml(i) {
  let html = esc(i.text);
  if (i.highlight) {
    const h = esc(i.highlight);
    const at = html.indexOf(h);
    if (at >= 0) html = html.slice(0, at) + `<span class="inline-flex items-center px-sm py-0.5 mx-0.5 rounded-full bg-light-surface-container dark:bg-dark-surface-container border ${INSIGHT_CHIP[i.tone] || INSIGHT_CHIP.info} font-label text-label-lg tabular-nums">${h}</span>` + html.slice(at + h.length);
  }
  return html;
}

/* segmentados (design: botões de período/agrupamento) */
export const SEG_ON = 'px-sm py-xs rounded-sm font-label text-label-sm bg-light-surface-container dark:bg-dark-surface-container-high text-light-on-surface dark:text-dark-on-surface shadow-xs';
export const SEG_OFF = 'px-sm py-xs rounded-sm font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface';
export function bindSegment(selector, attr, current, onChange) {
  const btns = document.querySelectorAll(selector);
  const paint = v => btns.forEach(b => { b.className = `${selector.slice(1)} ${b.dataset[attr] === v ? SEG_ON : SEG_OFF}`; });
  btns.forEach(b => b.addEventListener('click', () => { paint(b.dataset[attr]); onChange(b.dataset[attr]); }));
  paint(current);
  return paint;
}

/* ------------------------------------------------------------------ tema
 * Tema único; isDark() fica por compatibilidade. */
export const isDark = () => true;

/* ------------------------------------------------------------------ variação em chip (mesmo componente em todas as telas)
 * Verde ↗ = melhora, vermelho ↘ = piora, cinza — = estável/sem comparação. Com invert (posição média),
 * a seta e a cor seguem a melhora (posição menor = melhor). */
export function deltaChip(d, { invert = false, digits, flat = 0.5, empty = 'sem base', size = 'sm' } = {}) {
  const cls = size === 'md' ? 'chip chip-md' : 'chip';
  if (!isNum(d)) return `<span class="${cls} chip-flat">${esc(empty)}</span>`;
  const dg = digits ?? (Math.abs(d) >= 10 ? 0 : 1);
  const txt = `${d > 0 ? '+' : d < 0 ? '−' : ''}${fmtDec(Math.abs(d), dg)}%`;
  if (Math.abs(d) < flat) return `<span class="${cls} chip-flat"><span aria-hidden="true">—</span>${txt}</span>`;
  const good = invert ? d < 0 : d > 0;
  return `<span class="${cls} ${good ? 'chip-up' : 'chip-down'}"><span class="chip-arrow material-symbols-outlined" aria-hidden="true">${good ? 'north_east' : 'south_east'}</span>${txt}<span class="sr-only">${good ? ' (melhora)' : ' (piora)'}</span></span>`;
}

/** Sparkline em SVG: linha fina na cor da direção (verde = alta, vermelho =
 *  queda, cinza = estável) com brilho leve, sem suavização. A seta do chip ao lado dá a 2ª pista além da cor. */
export function sparkSvg(values, { w = 120, h = 32, dir = 0, cls = 'w-full h-8', area = true } = {}) {
  const v = (values || []).map(x => (isNum(x) ? x : 0));
  if (v.length < 2) return `<svg class="${cls}" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true"><line x1="0" y1="${h - 2}" x2="${w}" y2="${h - 2}" style="stroke:rgb(var(--c-outline))" stroke-dasharray="2 3"/></svg>`;
  const min = Math.min(...v), max = Math.max(...v), span = max - min || 1;
  const pts = v.map((x, i) => [2 + i * (w - 4) / (v.length - 1), 4 + (1 - (x - min) / span) * (h - 8)]);
  const line = pts.map(p => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(' ');
  const col = dir > 0 ? 'rgb(var(--c-success-text))' : dir < 0 ? 'rgb(var(--c-error-text))' : 'rgb(var(--c-faint))';
  const gid = `sg${Math.random().toString(36).slice(2, 8)}`;
  const last = pts[pts.length - 1];
  return `<svg class="${cls} spark-glow" style="color:${col}" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" fill="none" aria-hidden="true">
    ${area ? `<defs><linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" style="stop-color:${col};stop-opacity:.14"/><stop offset="1" style="stop-color:${col};stop-opacity:0"/></linearGradient></defs>
    <path d="M${pts.map(p => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(' L')} L${last[0].toFixed(1)},${h} L2,${h} Z" fill="url(#${gid})" style="filter:none"/>` : ''}
    <polyline points="${line}" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/>
  </svg>`;
}

/* ------------------------------------------------------------------ menu lateral (em grupos) + cabeçalho */
const NAV_GROUPS = [
  { label: 'Carteira', items: [
    { page: 'visao-geral', href: '/', icon: 'space_dashboard', label: 'Visão geral' },
    { page: 'alertas', href: '/alertas', icon: 'notifications', label: 'Alertas', badge: 'alerts' },
  ] },
  { label: 'Clientes', items: [
    { page: 'cliente', href: '/cliente', icon: 'monitoring', label: 'Cliente (detalhe)' },
    { page: 'clientes', href: '/clientes', icon: 'folder_shared', label: 'Cadastro', badge: 'clients' },
  ] },
  { label: 'Registro', items: [
    { page: 'anotacoes', href: '/anotacoes', icon: 'sticky_note_2', label: 'Anotações' },
  ] },
];
const GROUP_OF = Object.fromEntries(NAV_GROUPS.flatMap(g => g.items.map(i => [i.page, g.label])));
const IS_MAC = /Mac|iPhone|iPad/.test(navigator.platform || '');

function navItem(n, current, st) {
  const on = n.page === current;
  let href = n.href;
  if (n.page === 'cliente') {
    const last = localStorage.getItem('ultimo_cliente');
    if (last) href = `/cliente?c=${encodeURIComponent(last)}`;
  }
  let badge = '', label = n.label;
  if (n.badge === 'clients' && st) {
    label = `${n.label} (${st.clients.total} clientes, ${st.clients.pending} pendentes)`;
    badge = `<span class="nav-badge" data-tip="${esc(esc(`${st.clients.active} ativos · ${st.clients.pending} pendentes`))}">${st.clients.total}</span>`;
  }
  if (n.badge === 'alerts' && st && st.open_alerts.total) {
    const crit = st.open_alerts.critical || 0;
    label = `${n.label} (${st.open_alerts.total} abertos)`;
    badge = `<span class="nav-badge">${crit ? '<span class="w-1.5 h-1.5 rounded-full bg-error" aria-hidden="true"></span>' : ''}${st.open_alerts.total}</span>`;
  }
  return `<a href="${href}" ${on ? 'aria-current="page"' : ''} aria-label="${esc(label)}" data-nav="${n.page}" class="nav-item ${on ? 'nav-on' : ''}">
    <span class="material-symbols-outlined text-[18px] nav-ico" aria-hidden="true">${n.icon}</span>
    <span class="flex-1 truncate">${n.label}</span>${badge}
  </a>`;
}

function routineCard(st) {
  const s = statusLine(st);
  const c = st ? st.complete_until : null;
  // cartão no rodapé do menu: estado da rotina diária
  return `<div class="side-card rounded-xl p-md flex items-center gap-sm" ${c ? `data-tip="${esc(esc(`GSC completo até ${fmtDate(c.gsc, false)} · GA4 até ${fmtDate(c.ga4, false)}`))}"` : ''}>
    <span class="relative w-8 h-8 shrink-0 rounded-lg bg-dark-surface-container-high border border-dark-outline flex items-center justify-center text-dark-on-surface">
      <span class="material-symbols-outlined text-[17px]" aria-hidden="true">sync</span>
      <span class="absolute -top-0.5 -right-0.5 w-2 h-2 rounded-full ${s.dot} ring-2 ring-[#121212]" aria-hidden="true"></span></span>
    <span class="flex flex-col min-w-0">
      <span class="font-label text-label-lg text-dark-on-surface">${esc(s.state)}</span>
      <span class="font-label text-[12px] text-dark-on-surface-variant tabular-nums">Coleta ${esc(st ? fmtWhen(st.last_collection) : '—')}</span>
    </span>
  </div>`;
}

function asideHtml(current, st) {
  return `<aside aria-label="Menu lateral" class="side-panel ink fixed left-3 top-3 bottom-3 z-30 w-[232px] rounded-[28px] flex flex-col overflow-hidden">
    <a href="/" class="h-16 px-lg flex items-center gap-sm shrink-0" aria-label="Data Pulse, ir para a visão geral">
      <span class="w-8 h-8 rounded-md bg-dark-on-surface text-dark-surface flex items-center justify-center" aria-hidden="true">
        <svg viewBox="0 0 24 24" class="w-5 h-5" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M3 13h4l2.5-6 4 12 2.5-6H21"/></svg>
      </span>
      <span class="flex flex-col leading-none">
        <span class="font-display text-[17px] font-bold tracking-tight text-dark-on-surface">Data Pulse</span>
        <span class="font-label text-[11px] text-faint mt-1">GA4 · Search Console</span>
      </span>
    </a>
    <nav aria-label="Navegação principal" class="flex-1 overflow-y-auto px-md pt-md flex flex-col gap-md">
      ${NAV_GROUPS.map((g, i) => `${i ? '<div class="nav-sep" aria-hidden="true"></div>' : ''}<div class="flex flex-col gap-1">
        <span class="px-sm pb-xs font-label text-[12px] text-faint">${g.label}</span>
        ${g.items.map(n => navItem(n, current, st)).join('')}
      </div>`).join('')}
    </nav>
    <div class="p-md">${routineCard(st)}</div>
  </aside>`;
}

function statusLine(st) {
  if (!st) return { dot: 'bg-stable', state: 'Carregando...', text: 'Carregando...' };
  const r = st.daily_routine;
  const bad = !r.ran || r.state === 'failed' || r.state === 'stuck';
  const warn = r.stale_36h || r.state === 'running';
  const dot = bad ? 'bg-error' : warn ? 'bg-warning' : 'bg-success';
  const state = !r.ran ? 'Rotina não agendada' : r.state === 'failed' ? 'Rotina com falha' : r.state === 'stuck' ? 'Rotina travada'
    : r.state === 'running' ? 'Rotina rodando' : r.stale_36h ? 'Rotina em atraso' : 'Rotina diária ok';
  const c = st.complete_until;
  return { dot, state, text: `Última coleta: ${fmtWhen(st.last_collection)} · GSC completo até ${fmtDate(c.gsc, false)} · GA4 até ${fmtDate(c.ga4, false)}` };
}

function headerHtml(page, title, back, st) {
  const s = statusLine(st);
  const crumbs = back ? [] : [`<span class="text-faint">${esc(GROUP_OF[page] || '')}</span>`];
  if (back) crumbs.push(`<a href="${back.href}" class="text-dark-on-surface-variant hover:text-dark-on-surface transition-colors">${esc(back.label)}</a>`);
  crumbs.push(`<h1 id="page-title" class="text-dark-on-surface font-medium truncate">${esc(title)}</h1>`);
  const n = st ? st.open_alerts.total : 0;
  return `<header class="h-16 bg-[#efefed]/70 backdrop-blur-md px-xl flex items-center gap-lg sticky top-0 z-20">
    <nav aria-label="Você está em" class="flex items-center gap-sm min-w-0 font-label text-[14px] flex-1">
      ${crumbs.join('<span class="text-dark-outline" aria-hidden="true">/</span>')}
    </nav>
    <button type="button" id="cmdk-open" class="glass h-10 w-[340px] max-w-[34vw] shrink-0 pl-md pr-1.5 rounded-ctl hover:border-white/20 text-dark-on-surface-variant flex items-center gap-sm transition-colors" aria-label="Buscar cliente ou tela (${IS_MAC ? '⌘' : 'Ctrl'}+K)">
      <span class="material-symbols-outlined text-[18px]" aria-hidden="true">search</span>
      <span class="flex-1 text-left font-label text-label-lg truncate">Buscar cliente ou tela</span>
      <span class="flex items-center gap-0.5"><kbd class="kbd">${IS_MAC ? '⌘' : 'Ctrl'}</kbd><kbd class="kbd">K</kbd></span>
    </button>
    <div class="flex-1 flex items-center justify-end gap-md min-w-0">
      <span class="hidden xl:flex items-center gap-sm font-label text-label-sm text-dark-on-surface-variant tabular-nums min-w-0" data-tip="${esc(esc(s.text))}">
        <span id="status-dot" class="w-2 h-2 rounded-full shrink-0 ${s.dot}" aria-hidden="true"></span>
        <span id="status-text" class="truncate">${esc(st ? `${s.state} · coleta ${fmtWhen(st.last_collection)}` : s.text)}</span>
      </span>
      <a href="/alertas" aria-label="${n} alertas abertos" class="relative w-9 h-9 shrink-0 rounded-ctl glass flex items-center justify-center text-dark-on-surface-variant hover:text-dark-on-surface transition-colors">
        <span class="material-symbols-outlined text-[18px]" aria-hidden="true">notifications</span>
        ${n ? `<span class="absolute -top-1 -right-1 min-w-[18px] h-[18px] px-1 rounded-full bg-dark-on-surface text-dark-surface font-label text-[11px] font-semibold flex items-center justify-center tabular-nums">${n}</span>` : ''}
      </a>
    </div>
  </header>`;
}

/* ------------------------------------------------------------------ busca por comando (Ctrl+K / ⌘K) */
const PAGES = NAV_GROUPS.flatMap(g => g.items.map(i => ({ kind: 'page', label: i.label, sub: g.label, href: i.href, icon: i.icon })));
let _cmdClients = null;
const norm = s => String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

async function cmdItems() {
  if (!_cmdClients) {
    try {
      const r = await api('/api/clients');
      _cmdClients = r.clients.filter(c => c.status !== 'inactive').map(c => ({
        kind: 'client', label: c.name, sub: [c.platform, c.domain].filter(Boolean).join(' · '),
        status: c.status, icon: c.status === 'active' ? 'storefront' : 'pending',
        href: c.status === 'pending' ? `/clientes?resolver=${encodeURIComponent(c.slug)}` : `/cliente?c=${encodeURIComponent(c.slug)}`,
        search: norm(`${c.name} ${c.domain || ''} ${c.slug} ${c.platform || ''}`),
      }));
    } catch (e) { _cmdClients = []; }
  }
  return _cmdClients;
}

function setupCommand() {
  const box = document.createElement('div');
  box.id = 'cmdk';
  box.className = 'hidden fixed inset-0 z-50 bg-[rgba(14,24,32,.28)] backdrop-blur-[6px] flex items-start justify-center pt-[12vh] px-lg';
  box.innerHTML = `<div role="dialog" aria-modal="true" aria-label="Buscar cliente ou tela" class="w-full max-w-xl rounded-xl bg-dark-surface-container border border-dark-outline shadow-card-hi overflow-hidden">
    <div class="flex items-center gap-sm px-lg h-14 border-b border-dark-outline-variant">
      <span class="material-symbols-outlined text-[20px] text-dark-on-surface-variant" aria-hidden="true">search</span>
      <input id="cmdk-input" type="text" autocomplete="off" spellcheck="false" placeholder="Nome do cliente, domínio, plataforma ou tela…" class="flex-1 bg-transparent border-0 focus:ring-0 p-0 font-body text-[15px] text-dark-on-surface placeholder:text-faint" aria-controls="cmdk-list">
      <kbd class="kbd">Esc</kbd>
    </div>
    <ul id="cmdk-list" role="listbox" class="max-h-[50vh] overflow-y-auto p-sm"></ul>
    <div class="px-lg py-sm border-t border-dark-outline-variant flex items-center gap-lg font-label text-label-sm text-faint">
      <span><kbd class="kbd">↑</kbd> <kbd class="kbd">↓</kbd> navegar</span><span><kbd class="kbd">Enter</kbd> abrir</span>
    </div>
  </div>`;
  document.body.appendChild(box);
  const input = box.querySelector('#cmdk-input'), list = box.querySelector('#cmdk-list');
  let items = [], sel = 0;
  const paint = () => {
    list.innerHTML = items.length ? items.map((it, i) => `<li role="option" aria-selected="${i === sel}" data-i="${i}" class="cmdk-row ${i === sel ? 'cmdk-on' : ''}">
        <span class="material-symbols-outlined text-[18px] text-dark-on-surface-variant" aria-hidden="true">${it.icon}</span>
        <span class="flex-1 min-w-0"><span class="block truncate text-dark-on-surface">${esc(it.label)}</span>
          <span class="block truncate font-label text-label-sm text-faint">${esc(it.sub || '')}</span></span>
        <span class="font-label text-label-sm text-faint shrink-0">${it.kind === 'client' ? (it.status === 'active' ? 'Ativo' : 'Pendente') : 'Tela'}</span>
      </li>`).join('') : '<li class="px-md py-lg font-body text-body-sm text-dark-on-surface-variant">Nada encontrado.</li>';
    list.querySelector('.cmdk-on')?.scrollIntoView({ block: 'nearest' });
  };
  const update = async () => {
    const q = norm(input.value.trim());
    const clients = await cmdItems();
    const pages = PAGES.filter(p => !q || norm(p.label).includes(q));
    // nome que começa com o termo > nome que contém > domínio/plataforma; ativos antes de pendentes
    const rank = c => { const nm = norm(c.label); return !q ? 0 : nm.startsWith(q) ? 0 : nm.includes(q) ? 1 : 2; };
    const cl = clients.filter(c => !q || c.search.includes(q))
      .sort((a, b) => rank(a) - rank(b) || (a.status === 'active' ? 0 : 1) - (b.status === 'active' ? 0 : 1) || a.label.localeCompare(b.label, 'pt-BR'));
    items = q ? [...cl, ...pages] : [...pages, ...cl];
    sel = 0;
    paint();
  };
  const open = () => { box.classList.remove('hidden'); input.value = ''; update(); setTimeout(() => input.focus(), 0); };
  const close = () => box.classList.add('hidden');
  const go = it => { if (it) { close(); location.href = it.href; } };
  input.addEventListener('input', update);
  input.addEventListener('keydown', e => {
    if (e.key === 'ArrowDown') { e.preventDefault(); sel = Math.min(items.length - 1, sel + 1); paint(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); sel = Math.max(0, sel - 1); paint(); }
    else if (e.key === 'Enter') { e.preventDefault(); go(items[sel]); }
  });
  list.addEventListener('click', e => { const li = e.target.closest('[data-i]'); if (li) go(items[+li.dataset.i]); });
  box.addEventListener('click', e => { if (e.target === box) close(); });
  document.addEventListener('keydown', e => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); if (box.classList.contains('hidden')) open(); else close(); }
    else if (e.key === 'Escape' && !box.classList.contains('hidden')) close();
  });
  document.addEventListener('click', e => { if (e.target.closest('#cmdk-open')) open(); });
}

/* ------------------------------------------------------------------ balão que acompanha o mouse
 * Qualquer elemento com data-tip (HTML já escapado) mostra um balão no estilo do tooltip dos
 * gráficos, seguindo o cursor enquanto ele estiver sobre o elemento.
 */
function setupHoverTips() {
  const tip = document.createElement('div');
  tip.id = 'hover-tip';
  tip.className = 'ink hidden pointer-events-none fixed z-50 max-w-md bg-light-surface-container dark:bg-dark-surface-container-high border border-light-outline-variant dark:border-dark-outline rounded-md px-md py-sm shadow-sm font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant';
  document.body.appendChild(tip);
  let current = null;
  const place = e => {
    const pad = 14, w = tip.offsetWidth, h = tip.offsetHeight;
    let x = e.clientX + pad, y = e.clientY + pad;
    if (x + w > window.innerWidth - 8) x = e.clientX - w - pad;
    if (y + h > window.innerHeight - 8) y = e.clientY - h - pad;
    tip.style.left = `${Math.max(8, x)}px`;
    tip.style.top = `${Math.max(8, y)}px`;
  };
  document.addEventListener('mousemove', e => {
    const el = e.target.closest ? e.target.closest('[data-tip]') : null;
    if (!el || !el.dataset.tip) {
      if (current) { tip.classList.add('hidden'); current = null; }
      return;
    }
    if (el !== current) { tip.innerHTML = el.dataset.tip; tip.classList.remove('hidden'); current = el; }
    place(e);
  });
  document.addEventListener('mouseleave', () => { tip.classList.add('hidden'); current = null; });
  window.addEventListener('scroll', () => { tip.classList.add('hidden'); current = null; }, { passive: true });
}

/** Monta o conteúdo do balão: título e linhas [rótulo, valor]. */
export function tipHtml(title, rows, note) {
  return `<div class="font-title text-title-sm text-light-on-surface dark:text-dark-on-surface mb-xs">${esc(title)}</div>`
    + rows.map(([label, value, cls]) => `<div class="flex items-center justify-between gap-lg tabular-nums whitespace-nowrap"><span>${esc(label)}</span><strong class="${cls || 'text-light-on-surface dark:text-dark-on-surface'}">${esc(value)}</strong></div>`).join('')
    + (note ? `<div class="mt-xs pt-xs border-t border-light-outline-variant dark:border-dark-outline-variant">${esc(note)}</div>` : '');
}

let _status = null;
export const getStatus = () => _status;

/** Monta menu + cabeçalho em volta do <main> da página. Retorna o status geral. */
export async function initShell() {
  document.documentElement.classList.add('dark');
  localStorage.removeItem('forma'); // resto do preview quadrado (descartado)
  const page = document.body.dataset.page;
  const title = document.body.dataset.title;
  const back = document.body.dataset.back ? JSON.parse(document.body.dataset.back) : null;
  const main = document.querySelector('main');
  const wrap = document.createElement('div');
  wrap.className = 'min-h-screen flex text-dark-on-surface';
  wrap.innerHTML = `<div class="w-[256px] shrink-0" aria-hidden="true"></div><div id="rail"></div>
    <div class="flex-1 min-w-0 flex flex-col"><div id="topbar"></div></div>`;
  main.parentNode.insertBefore(wrap, main);
  wrap.lastElementChild.appendChild(main);
  setupHoverTips();
  setupCommand();
  // "Cliente (detalhe)" sempre abre o último cliente visto (lido na hora do clique)
  document.getElementById('rail').addEventListener('click', e => {
    const a = e.target.closest('a[data-nav="cliente"]');
    if (!a) return;
    const last = localStorage.getItem('ultimo_cliente');
    if (last) { e.preventDefault(); location.href = `/cliente?c=${encodeURIComponent(last)}`; }
  });
  const render = st => {
    document.getElementById('rail').innerHTML = asideHtml(page, st);
    const pt = document.getElementById('page-title');
    document.getElementById('topbar').innerHTML = headerHtml(page, pt ? pt.textContent : title, back, st);
  };
  render(null);
  try {
    _status = await api('/api/status');
  } catch (e) {
    toast(`Não foi possível falar com a API: ${e.message}`, 'error');
  }
  render(_status);
  return _status;
}

export async function refreshShell() {
  try {
    _status = await api('/api/status');
    const page = document.body.dataset.page;
    document.getElementById('rail').innerHTML = asideHtml(page, _status);
    const pt = document.getElementById('page-title');
    document.getElementById('topbar').innerHTML = headerHtml(page, pt ? pt.textContent : document.body.dataset.title,
      document.body.dataset.back ? JSON.parse(document.body.dataset.back) : null, _status);
  } catch (e) { /* mantém o que está na tela */ }
}

export function setTitle(t) {
  const el = document.getElementById('page-title');
  if (el) el.textContent = t;
  document.title = `${t} — Data Pulse`;
}

/* ------------------------------------------------------------------ painéis laterais e avisos */
export function openDrawer(id) { document.getElementById(id).classList.remove('hidden'); }
export function closeDrawer(id) { document.getElementById(id).classList.add('hidden'); }
export function bindDrawer(id, closeIds = []) {
  const el = document.getElementById(id);
  el.addEventListener('click', e => { if (e.target === el) closeDrawer(id); });
  closeIds.forEach(c => document.getElementById(c)?.addEventListener('click', () => closeDrawer(id)));
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !el.classList.contains('hidden')) closeDrawer(id); });
}

export function toast(msg, kind = 'ok') {
  let box = document.getElementById('toasts');
  if (!box) {
    box = document.createElement('div');
    box.id = 'toasts';
    box.className = 'fixed bottom-xl right-xl z-50 flex flex-col gap-sm max-w-md';
    document.body.appendChild(box);
  }
  const cls = kind === 'error'
    ? 'border-error/40 text-light-error-text dark:text-dark-error-text'
    : kind === 'warn' ? 'border-warning/40 text-light-warning-text dark:text-dark-warning-text'
      : 'border-success/40 text-light-success-text dark:text-dark-success-text';
  const icon = kind === 'error' ? 'error' : kind === 'warn' ? 'warning' : 'check_circle';
  const t = document.createElement('div');
  t.className = `ink card-enter rounded-md bg-light-surface-container dark:bg-dark-surface-container-high border ${cls} px-md py-sm shadow-sm flex items-start gap-sm font-body text-body-sm`;
  t.innerHTML = `<span class="material-symbols-outlined text-[16px] mt-0.5 shrink-0" aria-hidden="true">${icon}</span><span class="text-light-on-surface dark:text-dark-on-surface">${esc(msg)}</span>`;
  box.appendChild(t);
  setTimeout(() => t.remove(), kind === 'error' ? 9000 : 5000);
}

export const qs = new URLSearchParams(location.search);

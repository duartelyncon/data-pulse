// Cliente (detalhe): GSC e GA4 lado a lado (número principal + variação contra o
// período anterior e contra o mesmo período do ano passado), gráficos diários com anotações e
// comparação opcional, o que mudou, canais, tabela ordenável de páginas/consultas, alertas e anotações.
// E-commerce mostra transações e receita; lead-gen mostra leads (key events).
import {
  api, initShell, setTitle, esc, fmtCompact, fmtInt, fmtDec, fmtMoney, fmtPct, fmtDate, fmtWhen, isNum,
  TXT_UP, TXT_DOWN, noteIcon, openDrawer, closeDrawer, bindDrawer, toast, qs, isoDate, tipHtml, deltaChip, alertPeriod,
} from './core.js';
import { lineChart } from './charts.js';

const PERIOD_LABEL = { '28d': '28 dias', '90d': '90 dias', '6m': '6 meses', '12m': '12 meses', all: 'todo o período' };
const CUR = '#121212', CMP = '#a3a39e';
const moneyFull = v => (isNum(v) ? 'R$ ' + v.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : '—');
const pct = (a, b) => (isNum(a) && isNum(b) && b ? (a / b - 1) * 100 : null);
const rate = (num, den) => (isNum(num) && isNum(den) && den ? num / den * 100 : null);

const state = { slug: null, period: '90d', grain: 'day', compare: 'none', kind: 'page', side: 'all', sort: { key: 'diff', dir: 1 } };
let data = {};
let meta = null;
let moversRows = [];
let moversKind = 'page';

const setPressed = (attr, v) => document.querySelectorAll(`[data-${attr}]`).forEach(b => b.setAttribute('aria-pressed', String(b.dataset[attr] === v)));

/* ------------------------------------------------------------------ cabeçalho */
function renderHead(d) {
  const c = d.client;
  setTitle(c.name);
  const ov = d.overview;
  const sev = ov ? ov.severity : null;
  const sevChip = !ov ? `<span class="tag">${esc(c.status_label)}</span>`
    : sev === 'positive' ? '<span class="chip chip-md chip-up">↗ Em alta</span>'
      : (sev === 'critical' || sev === 'attention') ? `<span class="chip chip-md chip-down" data-tip="${esc(esc(ov.signal || ''))}">↘ Em queda</span>`
        : `<span class="chip chip-md chip-flat">— ${sev === 'low_volume' ? 'Volume baixo' : 'Estável'}</span>`;
  const h = ov ? ov.health : null;
  const health = h && h.state !== 'ok'
    ? `<span class="chip chip-md chip-warn" data-tip="${esc(esc(h.reasons.join(' · ')))}"><span class="material-symbols-outlined text-[14px]" aria-hidden="true">warning</span>${h.state === 'suspect' ? 'Tracking suspeito' : 'Coleta falhou'}</span>` : '';
  document.getElementById('client-badges').innerHTML = `
    <h2 class="num text-display-md break-words min-w-0">${esc(c.name)}</h2>
    ${c.platform ? `<span class="tag">${esc(c.platform)}</span>` : ''}
    <span class="tag">${c.type === 'ecommerce' ? 'E-commerce' : 'Lead-gen'}</span>
    ${sevChip}${health}`;
  const mono = t => `<span class="mono text-dark-on-surface-variant">${esc(t)}</span>`;
  const parts = [esc(c.domain)];
  parts.push(c.gsc_site ? `GSC ${mono(c.gsc_site)} (${c.gsc_type === 'domain' ? 'domínio' : 'prefixo'}${d.data_range.gsc[0] ? `, desde ${fmtDate(d.data_range.gsc[0])}` : ''})` : 'GSC: sem site vinculado');
  parts.push(c.ga4_property_id ? `GA4 ${mono(c.ga4_property_id)}${d.data_range.ga4[0] ? ` (desde ${fmtDate(d.data_range.ga4[0])})` : ''}` : 'GA4: sem propriedade vinculada');
  document.getElementById('client-sources').innerHTML = parts.join(' · ');
}

/* ------------------------------------------------------------------ KPIs */
function posChip(dAbs, empty = 'sem base') {
  if (!isNum(dAbs)) return `<span class="chip chip-flat">${empty}</span>`;
  if (Math.abs(dAbs) < 0.05) return `<span class="chip chip-flat">— ${fmtDec(Math.abs(dAbs))} pos.</span>`;
  const good = dAbs < 0; // posição menor é melhor
  return `<span class="chip ${good ? 'chip-up' : 'chip-down'}"><span aria-hidden="true">${good ? '↗' : '↘'}</span>${good ? '−' : '+'}${fmtDec(Math.abs(dAbs))} pos.<span class="sr-only">${good ? ' (melhorou)' : ' (piorou)'}</span></span>`;
}

function windows(s, src) {
  const p = s.period, y = p.yoy || {};
  const end = src === 'gsc' ? p.gsc_end : p.ga4_end;
  const span = (a, b) => `${fmtDate(a, false)} a ${fmtDate(b, false)}`;
  return {
    cur: span(p.start, end), prev: span(p.prev_start, p.prev_end),
    yoy: y[src] ? span(y[src][0], y[src][1]) : null, yoyOk: !!y[`${src}_available`],
  };
}

function kTip(label, m, w, fmt = fmtInt) {
  const rows = [[`Atual (${w.cur})`, fmt(m.current)], [`Anterior (${w.prev})`, fmt(m.previous)]];
  if (isNum(m.d_pct)) rows.push(['vs anterior', `${m.d_pct >= 0 ? '↗' : '↘'} ${fmtPct(m.d_pct)}`, m.d_pct >= 0 ? TXT_UP : TXT_DOWN]);
  if (w.yoyOk && isNum(m.yoy)) {
    rows.push([`Ano passado (${w.yoy})`, fmt(m.yoy)]);
    if (isNum(m.d_yoy)) rows.push(['vs ano passado', `${m.d_yoy >= 0 ? '↗' : '↘'} ${fmtPct(m.d_yoy)}`, m.d_yoy >= 0 ? TXT_UP : TXT_DOWN]);
  }
  return tipHtml(label, rows, w.yoyOk ? 'Ano passado = mesmas datas 52 semanas antes (mesmos dias da semana)' : 'Sem histórico do ano passado para este período');
}

function hero(label, m, w, fmt, fmtSub = fmtInt) {
  if (!m) return `<div class="flex flex-col gap-xs"><span class="lbl">${label}</span><span class="num text-display-lg text-faint">—</span><span class="lbl-faint">Fonte não vinculada</span></div>`;
  return `<div class="flex flex-wrap items-end justify-between gap-lg" data-tip="${esc(kTip(label, m, w, fmtSub))}">
    <div class="flex flex-col gap-xs min-w-0">
      <span class="lbl">${label}</span>
      <span class="num text-display-lg whitespace-nowrap">${fmt(m.current)}</span>
      <span class="lbl-faint tabular-nums">antes ${fmtSub(m.previous)}${w.yoyOk && isNum(m.yoy) ? ` · ano passado ${fmtSub(m.yoy)}` : ''}</span>
    </div>
    <div class="grid grid-cols-[auto_auto] items-center gap-x-sm gap-y-xs">
      ${deltaChip(m.d_pct, { size: 'md', empty: 'sem base' })}<span class="lbl-faint">vs período anterior</span>
      ${deltaChip(w.yoyOk ? m.d_yoy : null, { size: 'md', empty: 'sem histórico' })}<span class="lbl-faint">vs ano passado</span>
    </div>
  </div>`;
}

function mini(label, value, chipPrev, chipYoy, tip) {
  return `<div class="rounded-lg bg-dark-surface-container-low border border-dark-outline-variant p-md flex flex-col gap-xs min-w-0" ${tip ? `data-tip="${esc(tip)}"` : ''}>
    <span class="lbl truncate">${label}</span>
    <span class="num text-[20px] leading-7 font-bold whitespace-nowrap">${value}</span>
    <span class="flex flex-wrap items-center gap-x-sm gap-y-1"><span class="flex items-center gap-1">${chipPrev}<span class="lbl-faint">ant.</span></span><span class="flex items-center gap-1">${chipYoy}<span class="lbl-faint">ano</span></span></span>
  </div>`;
}

function renderKpis(s, client) {
  const k = s.kpis;
  const wg = windows(s, 'gsc'), wa = windows(s, 'ga4');
  document.getElementById('gsc-range').textContent = wg.cur;
  document.getElementById('ga4-range').textContent = wa.cur;
  const hasGsc = !!client.gsc_site, hasGa4 = !!client.ga4_property_id;

  // Search Console
  document.getElementById('gsc-hero').innerHTML = hero('Cliques orgânicos', hasGsc ? k.gsc_clicks : null, wg, fmtInt);
  const pos = k.gsc_position, ctr = k.gsc_ctr;
  const posTip = tipHtml('Posição média', [
    [`Atual (${wg.cur})`, isNum(pos.current) ? fmtDec(pos.current) : '—'], [`Anterior (${wg.prev})`, isNum(pos.previous) ? fmtDec(pos.previous) : '—'],
    ...(wg.yoyOk && isNum(pos.yoy) ? [[`Ano passado (${wg.yoy})`, fmtDec(pos.yoy)]] : [])], 'Média ponderada por impressões; posição menor é melhor');
  document.getElementById('gsc-minis').innerHTML = hasGsc ? [
    mini('Impressões', fmtCompact(k.gsc_impressions.current), deltaChip(k.gsc_impressions.d_pct), deltaChip(wg.yoyOk ? k.gsc_impressions.d_yoy : null, { empty: '—' }), kTip('Impressões', k.gsc_impressions, wg)),
    mini('CTR', isNum(ctr.current) ? fmtDec(ctr.current, 2) + '%' : '—',
      deltaChip(pct(ctr.current, rate(k.gsc_clicks.previous, k.gsc_impressions.previous))),
      deltaChip(wg.yoyOk ? pct(ctr.current, rate(k.gsc_clicks.yoy, k.gsc_impressions.yoy)) : null, { empty: '—' })),
    mini('Posição média', isNum(pos.current) ? fmtDec(pos.current) : '—', posChip(pos.d_abs), posChip(wg.yoyOk ? pos.d_abs_yoy : null, '—'), posTip),
  ].join('') : '<p class="col-span-3 lbl">Sem site do Search Console vinculado. Vincule no Cadastro.</p>';

  // GA4
  document.getElementById('ga4-hero').innerHTML = hero('Sessões orgânicas', hasGa4 ? k.ga4_sessions : null, wa, fmtInt);
  const ses = k.ga4_sessions;
  const convRate = key => mini('Taxa de conversão', isNum(rate(k[key].current, ses.current)) ? fmtDec(rate(k[key].current, ses.current), 2) + '%' : '—',
    deltaChip(pct(rate(k[key].current, ses.current), rate(k[key].previous, ses.previous))),
    deltaChip(wa.yoyOk ? pct(rate(k[key].current, ses.current), rate(k[key].yoy, ses.yoy)) : null, { empty: '—' }),
    tipHtml('Taxa de conversão orgânica', [['Fórmula', `${key === 'ga4_key_events' ? 'leads' : 'transações'} ÷ sessões`]]));
  const minis = !hasGa4 ? ['<p class="col-span-3 lbl">Sem propriedade GA4 vinculada. Vincule no Cadastro.</p>']
    : client.type === 'ecommerce' ? [
      mini('Transações', fmtInt(k.ga4_transactions.current), deltaChip(k.ga4_transactions.d_pct), deltaChip(wa.yoyOk ? k.ga4_transactions.d_yoy : null, { empty: '—' }), kTip('Transações orgânicas', k.ga4_transactions, wa)),
      mini('Receita', fmtMoney(k.ga4_revenue.current), deltaChip(k.ga4_revenue.d_pct), deltaChip(wa.yoyOk ? k.ga4_revenue.d_yoy : null, { empty: '—' }), kTip('Receita orgânica', k.ga4_revenue, wa, moneyFull)),
      convRate('ga4_transactions'),
    ] : [
      mini('Leads (key events)', fmtInt(k.ga4_key_events.current), deltaChip(k.ga4_key_events.d_pct), deltaChip(wa.yoyOk ? k.ga4_key_events.d_yoy : null, { empty: '—' }), kTip('Leads orgânicos (key events)', k.ga4_key_events, wa)),
      convRate('ga4_key_events'),
    ];
  const el = document.getElementById('ga4-minis');
  el.className = `grid ${minis.length === 2 ? 'grid-cols-2' : 'grid-cols-3'} gap-sm`;
  el.innerHTML = minis.join('');
}

/* ------------------------------------------------------------------ gráficos */
const pts = (rows, col) => (rows || []).filter(r => isNum(r[col])).map(r => [r.date, r[col]]);
const sum = (rows, c) => (rows || []).reduce((a, r) => a + (r[c] || 0), 0);

function drawCharts() {
  const s = data.series;
  if (!s) return;
  const notes = s.annotations || [];
  const cmp = s.compare;
  const leads = data.detail.client.type !== 'ecommerce';
  const cmpName = cmp ? (cmp.mode === 'yoy' ? 'Ano passado' : 'Período anterior') : '';
  const legend = document.getElementById('chart-legend');
  legend.classList.toggle('hidden', !cmp);
  if (cmp) legend.innerHTML = `<span class="flex items-center gap-xs"><span class="w-5 h-0.5 bg-[#121212] rounded" aria-hidden="true"></span>Período atual</span>
    <span class="flex items-center gap-xs"><span class="w-5 border-t-2 border-dashed border-[#8B8B94]" aria-hidden="true"></span>${cmpName} (${fmtDate(cmp.range[0], false)} a ${fmtDate(cmp.range[1], false)}, alinhado às datas atuais)</span>`;
  const draw = (id, name, rows, col, cmpRows, opts = {}) => {
    const el = document.getElementById(id);
    const cur = pts(rows, col);
    if (!cur.length) {
      if (el._chart) { el._chart.dispose(); el._chart = null; el._cfg = null; }
      el.innerHTML = '<div class="h-full flex items-center justify-center rounded-lg border border-dashed border-dark-outline-variant lbl">Sem dados no período</div>';
      return;
    }
    if (!el._chart) el.innerHTML = '';
    const series = [{ name, color: CUR, area: !opts.noArea, data: cur, fmt: opts.fmt }];
    if (cmpRows && cmpRows.length) series.push({ name: cmpName, color: CMP, dashed: true, data: pts(cmpRows, col), fmt: opts.fmt });
    lineChart(el, { grain: state.grain, annotations: notes, series, yAxes: [opts.y || {}] });
  };
  const convCol = leads ? 'key_events' : 'transactions';
  document.getElementById('conv-label').textContent = leads ? 'Leads orgânicos · key events (GA4)' : 'Transações orgânicas (GA4)';
  const label = PERIOD_LABEL[state.period] || 'período';
  document.getElementById('tot-clicks').textContent = `${fmtInt(sum(s.gsc, 'clicks'))} em ${label}`;
  document.getElementById('tot-impr').textContent = `${fmtInt(sum(s.gsc, 'impressions'))} em ${label}`;
  document.getElementById('tot-sessions').textContent = `${fmtInt(sum(s.ga4_organic, 'sessions'))} em ${label}`;
  document.getElementById('tot-conv').textContent = `${fmtInt(sum(s.ga4_organic, convCol))} em ${label}`;
  draw('chart-clicks', 'Cliques', s.gsc, 'clicks', cmp?.gsc);
  draw('chart-impr', 'Impressões', s.gsc, 'impressions', cmp?.gsc);
  draw('chart-sessions', 'Sessões orgânicas', s.ga4_organic, 'sessions', cmp?.ga4_organic);
  draw('chart-conv', leads ? 'Leads' : 'Transações', s.ga4_organic, convCol, cmp?.ga4_organic);
  draw('chart-pos', 'Posição média', s.gsc, 'position', null, { noArea: true, fmt: v => fmtDec(v), y: { inverse: true, scale: true, axisFmt: v => fmtDec(v) } });
  draw('chart-ctr', 'CTR', s.gsc, 'ctr', null, { noArea: true, fmt: v => fmtDec(v, 2) + '%', y: { scale: true, axisFmt: v => fmtDec(v, 1) + '%' } });
}

/* ------------------------------------------------------------------ o que mudou (28 x 28) */
function changeItem(x) {
  const isQuery = x.kind === 'query';
  return `<li class="py-sm border-b border-dark-outline-variant last:border-0 flex items-center justify-between gap-md min-w-0">
    <span class="min-w-0 flex-1 truncate ${isQuery ? 'font-body text-body-sm' : 'mono text-[12px]'} text-dark-on-surface" data-tip="${esc(esc(x.item))}">${isQuery ? `<span class="lbl-faint">consulta</span> ${esc(x.item)}` : esc(x.path)}</span>
    <span class="flex items-center gap-sm shrink-0"><span class="mono text-[12px] ${x.diff >= 0 ? TXT_UP : TXT_DOWN}">${x.diff > 0 ? '+' : x.diff < 0 ? '−' : ''}${fmtInt(Math.abs(x.diff))}</span>${isNum(x.diff_pct) ? deltaChip(x.diff_pct, { digits: 0 }) : '<span class="chip chip-up">novo</span>'}</span></li>`;
}

async function renderChanges() {
  const [pg, qr] = await Promise.all([
    api(`/api/clients/${state.slug}/movers?kind=page&n=5`),
    api(`/api/clients/${state.slug}/movers?kind=query&n=5`),
  ]);
  const tag = (arr, kind) => arr.map(x => ({ ...x, kind }));
  const gains = [...tag(pg.gains, 'page'), ...tag(qr.gains, 'query')].sort((a, b) => b.diff - a.diff).slice(0, 5);
  const losses = [...tag(pg.losses, 'page'), ...tag(qr.losses, 'query')].sort((a, b) => a.diff - b.diff).slice(0, 5);
  const empty = t => `<li class="py-sm lbl">${t}</li>`;
  document.getElementById('changes-gains').innerHTML = gains.map(changeItem).join('') || empty('Nenhuma página ou consulta ganhou cliques.');
  document.getElementById('changes-losses').innerHTML = losses.map(changeItem).join('') || empty('Nenhuma página ou consulta perdeu cliques.');
  document.getElementById('changes-caption').textContent = `Cliques · 28 dias (${fmtDate(pg.b[0], false)} a ${fmtDate(pg.b[1], false)}) vs 28 anteriores`;
}

async function renderClientInsights() {
  let r = { changes: null, tracking: [] };
  try { r = await api(`/api/clients/${state.slug}/insights`); } catch (e) { /* sem base: não mostra nada */ }
  const box = document.getElementById('changes-insight');
  box.classList.toggle('hidden', !r.changes);
  if (r.changes) box.textContent = r.changes.text;
  const tb = document.getElementById('tracking-boxes');
  tb.classList.toggle('hidden', !r.tracking.length);
  tb.innerHTML = r.tracking.map(t => `
    <div class="rounded-xl bg-dark-warning-container border border-warning/25 px-lg py-md flex items-start gap-md">
      <span class="material-symbols-outlined text-[18px] text-dark-warning-text mt-0.5 shrink-0" aria-hidden="true">warning</span>
      <p class="font-body text-body-md text-dark-on-surface text-pretty flex-1">${esc(t.text)}</p>
      <a href="/alertas?id=${t.alert_id}" class="btn-ghost h-8 shrink-0">Ver alerta</a>
    </div>`).join('');
}

/* ------------------------------------------------------------------ canais */
function renderChannels(ch) {
  const rows = ch.channels || [];
  const total = rows.reduce((a, c) => a + (c.sessions || 0), 0) || 1;
  const p = ch.period;
  document.getElementById('channels-caption').textContent = `vs ${p.days} dias anteriores`;
  document.getElementById('channels').innerHTML = rows.slice(0, 8).map(c => {
    const org = c.channel_group === 'Organic Search';
    const share = (c.sessions || 0) / total * 100;
    return `<li class="flex flex-col gap-1" data-tip="${esc(tipHtml(c.channel_group, [['Sessões', fmtInt(c.sessions)], ['Período anterior', fmtInt(c.sessions_prev)], ['Participação', fmtDec(share) + '%']]))}">
      <span class="flex items-center justify-between gap-sm">
        <span class="font-body text-body-sm truncate ${org ? 'text-dark-on-surface font-medium' : 'text-dark-on-surface-variant'}">${esc(c.channel_group)}${org ? ' <span class="lbl-faint">· orgânico</span>' : ''}</span>
        <span class="flex items-center gap-sm shrink-0"><span class="mono text-[12px] text-dark-on-surface">${fmtCompact(c.sessions)}</span>${deltaChip(c.d_prev, { digits: 0, empty: '—' })}</span>
      </span>
      <span class="h-1.5 rounded-full bg-dark-surface-container-high overflow-hidden" aria-hidden="true"><span class="block h-full rounded-full ${org ? 'bg-[#121212]' : 'bg-[#c8c8c3]'}" style="width:${Math.max(share, 1).toFixed(1)}%"></span></span>
    </li>`;
  }).join('') || '<li class="lbl">Sem dados do GA4 no período.</li>';
}

/* ------------------------------------------------------------------ páginas e consultas (tabela ordenável) */
const COLS = [
  { key: 'item', label: 'Item', align: 'left' },
  { key: 'clicks_a', label: 'Cliques A' },
  { key: 'clicks_b', label: 'Cliques B' },
  { key: 'diff', label: 'Δ cliques' },
  { key: 'diff_pct', label: 'Δ %' },
  { key: 'position_a', label: 'Pos. A' },
  { key: 'position_b', label: 'Pos. B' },
];

function renderMoversTable() {
  const { key, dir } = state.sort;
  const rows = moversRows.filter(r => state.side === 'all' || r.side === state.side);
  const val = r => (key === 'item' ? (moversKind === 'page' ? r.path : r.item) || '' : r[key]);
  rows.sort((a, b) => {
    const x = val(a), y = val(b);
    if (key === 'item') return dir * String(x).localeCompare(String(y), 'pt-BR');
    const nx = isNum(x), ny = isNum(y);
    if (!nx && !ny) return 0;
    if (!nx) return 1;
    if (!ny) return -1;
    return dir * (x - y);
  });
  document.getElementById('movers-head').innerHTML = COLS.map(c => {
    const on = c.key === key;
    const lab = c.key === 'item' ? (moversKind === 'page' ? 'Página (caminho)' : 'Consulta') : c.label;
    return `<th scope="col" class="px-md py-sm ${c.align === 'left' ? 'text-left' : 'text-right'}" aria-sort="${on ? (dir > 0 ? 'ascending' : 'descending') : 'none'}">
      <button type="button" data-sort="${c.key}" class="inline-flex items-center gap-1 lbl ${on ? 'text-dark-on-surface' : ''} hover:text-dark-on-surface">${lab}<span class="mono text-[10px]" aria-hidden="true">${on ? (dir > 0 ? '↑' : '↓') : '↕'}</span></button></th>`;
  }).join('');
  document.getElementById('movers-body').innerHTML = rows.map(r => `<tr class="hover:bg-dark-surface-container-high/40">
      <td class="px-md py-sm max-w-[420px] truncate ${moversKind === 'page' ? 'mono text-[12px]' : 'font-body text-body-sm'}" data-tip="${esc(esc(r.item))}">${esc(moversKind === 'page' ? r.path : r.item)}</td>
      <td class="px-md py-sm text-right mono text-[12px]">${fmtInt(r.clicks_a)}</td>
      <td class="px-md py-sm text-right mono text-[12px]">${fmtInt(r.clicks_b)}</td>
      <td class="px-md py-sm text-right mono text-[12px] ${r.diff >= 0 ? TXT_UP : TXT_DOWN}">${r.diff > 0 ? '↗ +' : r.diff < 0 ? '↘ −' : ''}${fmtInt(Math.abs(r.diff))}</td>
      <td class="px-md py-sm text-right">${isNum(r.diff_pct) ? deltaChip(r.diff_pct, { digits: 0 }) : '<span class="chip chip-up">novo</span>'}</td>
      <td class="px-md py-sm text-right mono text-[12px] text-dark-on-surface-variant">${isNum(r.position_a) ? fmtDec(r.position_a) : '—'}</td>
      <td class="px-md py-sm text-right mono text-[12px]">${isNum(r.position_b) ? fmtDec(r.position_b) : '—'}</td></tr>`).join('')
    || '<tr><td colspan="7" class="px-md py-lg lbl">Nenhum item neste filtro.</td></tr>';
  setPressed('side', state.side);
}

function coverageText(c) {
  const parts = [];
  if (c.weekly) parts.push(`semanas inteiras de ${fmtDate(c.weekly[0])} a ${fmtDate(c.weekly[1])}`);
  if (c.daily) parts.push(`diário de ${fmtDate(c.daily[0])} a ${fmtDate(c.daily[1])}`);
  return `${parts.join(' + ') || 'nada'} (${c.days} dias)`;
}

async function loadMovers() {
  const n = document.getElementById('movers-n').value;
  const a0 = document.getElementById('a-start').value, a1 = document.getElementById('a-end').value;
  const b0 = document.getElementById('b-start').value, b1 = document.getElementById('b-end').value;
  let q = `kind=${state.kind}&n=${n}`;
  if (a0 && a1 && b0 && b1) q += `&a_start=${a0}&a_end=${a1}&b_start=${b0}&b_end=${b1}`;
  setPressed('kind', state.kind);
  document.getElementById('movers-body').innerHTML = '<tr><td colspan="7" class="px-md py-lg lbl">Comparando…</td></tr>';
  try {
    const m = await api(`/api/clients/${state.slug}/movers?${q}`);
    document.getElementById('a-start').value = m.a[0]; document.getElementById('a-end').value = m.a[1];
    document.getElementById('b-start').value = m.b[0]; document.getElementById('b-end').value = m.b[1];
    document.getElementById('movers-caption').textContent = `A: ${coverageText(m.coverage.a)} · B: ${coverageText(m.coverage.b)}. Detalhe diário guardado: top ${m.detail_note.top_per_day} por dia nos últimos ${m.detail_note.daily_detail_days} dias; antes disso, agregado semanal. A soma por consulta não fecha com o total (anonimização do GSC).`;
    document.getElementById('movers-warning').classList.toggle('hidden', m.coverage.same_days);
    document.getElementById('movers-warning-text').textContent = `Os períodos cobrem quantidades diferentes de dias (${m.coverage.a.days} × ${m.coverage.b.days}). Compare com cuidado ou escolha períodos do mesmo tamanho; antes do corte do detalhe diário só entram semanas inteiras (segunda a domingo).`;
    moversKind = m.kind;
    moversRows = [...m.gains.map(r => ({ ...r, side: 'gains' })), ...m.losses.map(r => ({ ...r, side: 'losses' }))];
    renderMoversTable();
  } catch (e) {
    document.getElementById('movers-body').innerHTML = `<tr><td colspan="7" class="px-md py-lg font-body text-body-sm text-dark-warning-text">${esc(e.message)}</td></tr>`;
  }
}

/* ------------------------------------------------------------------ alertas e anotações do cliente */
function renderClientAlerts(list) {
  const open = list.filter(a => a.status === 'open').length;
  document.getElementById('alerts-title').textContent = `Alertas · ${open} ${open === 1 ? 'aberto' : 'abertos'}`;
  document.getElementById('client-alerts').innerHTML = list.slice(0, 12).map(a => {
    const track = a.group === 'tracking', up = a.severity === 'positive';
    const icon = track ? 'warning' : up ? 'trending_up' : 'trending_down';
    const iconCls = track || a.severity === 'attention' ? 'text-dark-warning-text' : up ? 'text-dark-success-text' : 'text-dark-error-text';
    const chip = !track && isNum(a.change_pct) ? deltaChip(a.change_pct, { digits: 0 }) : '<span class="chip chip-warn">tracking</span>';
    return `<li><a href="/alertas?id=${a.id}" class="flex items-start gap-md py-md border-b border-dark-outline-variant last:border-0 hover:bg-dark-surface-container-high/40 rounded-md px-xs ${a.status === 'closed' ? 'opacity-60' : ''}" data-tip="${esc(esc(a.text))}">
      <span class="w-8 h-8 shrink-0 rounded-full bg-dark-surface-container-high border border-dark-outline-variant flex items-center justify-center ${iconCls}"><span class="material-symbols-outlined text-[16px]" aria-hidden="true">${icon}</span></span>
      <span class="flex-1 min-w-0">
        <span class="flex items-center justify-between gap-sm"><span class="font-title text-title-sm truncate">${esc(track ? a.type_label : a.metric_label)}</span>${chip}</span>
        <span class="block lbl truncate">${esc(alertPeriod(a))} · ${esc(a.status === 'closed' ? 'encerrado' : a.review_label || 'novo')}</span>
        <span class="block lbl-faint tabular-nums">${esc(fmtWhen(a.first_seen))}</span>
      </span></a></li>`;
  }).join('') || '<li class="lbl py-md">Nenhum alerta para este cliente.</li>';
}

function renderClientNotes(list) {
  document.getElementById('notes-title').textContent = `Anotações · ${list.length}`;
  document.getElementById('notes-link').href = `/anotacoes?c=${encodeURIComponent(state.slug)}`;
  document.getElementById('client-notes').innerHTML = list.map(n => `
    <li class="flex items-start gap-md py-md border-b border-dark-outline-variant last:border-0">
      <span class="mono text-[12px] text-dark-on-surface-variant w-[78px] shrink-0 pt-0.5">${fmtDate(n.date)}</span>
      <span class="flex-1 min-w-0 flex flex-col gap-1"><span class="tag self-start gap-1"><span class="material-symbols-outlined text-[14px]" aria-hidden="true">${noteIcon(n.type)}</span>${esc(n.type)}</span><span class="font-body text-body-sm text-dark-on-surface break-words">${esc(n.text)}</span></span>
    </li>`).join('') || '<li class="lbl py-md">Nenhuma anotação. Use "Anotação" no topo para marcar migrações, trocas de tema, mudanças no GTM, publicações etc.</li>';
}

/* ------------------------------------------------------------------ carregamento */
async function loadSeries() {
  data.series = await api(`/api/clients/${state.slug}/series?period=${state.period}&grain=${state.grain}&compare=${state.compare}`);
  drawCharts();
}

async function loadPeriod() {
  setPressed('period', state.period);
  const q = `period=${state.period}`;
  const [summary, series, channels] = await Promise.all([
    api(`/api/clients/${state.slug}/summary?${q}`),
    api(`/api/clients/${state.slug}/series?${q}&grain=${state.grain}&compare=${state.compare}`),
    api(`/api/clients/${state.slug}/channels?${q}`),
  ]);
  Object.assign(data, { summary, series, channels });
  renderKpis(summary, data.detail.client);
  drawCharts();
  renderChannels(channels);
}

async function loadClient() {
  localStorage.setItem('ultimo_cliente', state.slug);
  history.replaceState(null, '', `/cliente?c=${encodeURIComponent(state.slug)}`);
  ['a-start', 'a-end', 'b-start', 'b-end'].forEach(id => { document.getElementById(id).value = ''; });
  try {
    const [detail, alerts, notes] = await Promise.all([
      api(`/api/clients/${state.slug}`),
      api(`/api/alerts?client=${encodeURIComponent(state.slug)}`),
      api(`/api/annotations?client=${encodeURIComponent(state.slug)}`),
    ]);
    data = { detail };
    renderHead(detail);
    renderClientAlerts(alerts.alerts);
    renderClientNotes(notes.annotations);
    await loadPeriod();
    renderClientInsights();
    if (detail.client.gsc_site) {
      renderChanges().catch(e => toast(`O que mudou: ${e.message}`, 'error'));
      loadMovers();
    } else {
      // sem site do Search Console não há páginas nem consultas para comparar
      const msg = 'Sem site do Search Console vinculado: não há páginas nem consultas para comparar.';
      document.getElementById('changes-gains').innerHTML = `<li class="py-sm lbl">${msg}</li>`;
      document.getElementById('changes-losses').innerHTML = '';
      document.getElementById('changes-caption').textContent = '';
      moversRows = [];
      document.getElementById('movers-caption').textContent = '';
      document.getElementById('movers-head').innerHTML = '';
      document.getElementById('movers-body').innerHTML = `<tr><td class="px-md py-lg lbl">${msg}</td></tr>`;
    }
  } catch (e) {
    toast(`Erro ao carregar o cliente: ${e.message}`, 'error');
  }
}

/* ------------------------------------------------------------------ anotação rápida */
function setupNoteDrawer() {
  bindDrawer('note-drawer', ['close-note-drawer', 'cancel-note-drawer']);
  document.getElementById('note-type').innerHTML = meta.annotation_types.map(t => `<option>${esc(t)}</option>`).join('');
  document.getElementById('btn-add-note').addEventListener('click', () => {
    document.getElementById('note-drawer-title').textContent = `Adicionar anotação · ${data.detail.client.name}`;
    document.getElementById('note-date').value = data.summary ? data.summary.period.end : isoDate(new Date());
    document.getElementById('note-text').value = '';
    openDrawer('note-drawer');
    document.getElementById('note-text').focus();
  });
  document.getElementById('save-note-drawer').addEventListener('click', async () => {
    const body = { client: state.slug, date: document.getElementById('note-date').value,
      type: document.getElementById('note-type').value, text: document.getElementById('note-text').value };
    if (!body.text.trim()) { toast('Escreva o texto da anotação.', 'warn'); return; }
    try {
      await api('/api/annotations', { method: 'POST', json: body });
      closeDrawer('note-drawer');
      toast('Anotação salva.');
      const notes = await api(`/api/annotations?client=${encodeURIComponent(state.slug)}`);
      renderClientNotes(notes.annotations);
      renderClientInsights();
      await loadSeries();
    } catch (e) { toast(e.message, 'error'); }
  });
}

/* ------------------------------------------------------------------ início */
(async () => {
  await initShell();
  try {
    const [cl, m] = await Promise.all([api('/api/clients'), api('/api/meta')]);
    meta = m;
    const wanted = qs.get('c') || localStorage.getItem('ultimo_cliente');
    const all = cl.clients;
    const active = all.filter(c => c.status === 'active');
    const extra = all.find(c => c.slug === wanted && c.status !== 'active');
    const options = extra ? [...active, extra] : active;
    if (!options.length) { toast('Nenhum cliente ativo.', 'warn'); return; }
    state.slug = options.some(c => c.slug === wanted) ? wanted : options[0].slug;
    const sel = document.getElementById('client-select');
    sel.innerHTML = options.map(c => `<option value="${esc(c.slug)}">${esc(c.name)}${c.status !== 'active' ? ` (${c.status_label.toLowerCase()})` : ''}</option>`).join('');
    sel.value = state.slug;
    sel.addEventListener('change', () => { state.slug = sel.value; loadClient(); });
    state.period = m.periods.includes('90d') ? '90d' : m.periods[0];
    document.querySelectorAll('[data-period]').forEach(b => b.addEventListener('click', () => { state.period = b.dataset.period; loadPeriod(); }));
    document.querySelectorAll('[data-grain]').forEach(b => b.addEventListener('click', () => { state.grain = b.dataset.grain; setPressed('grain', state.grain); loadSeries(); }));
    document.querySelectorAll('[data-compare]').forEach(b => b.addEventListener('click', () => { state.compare = b.dataset.compare; setPressed('compare', state.compare); loadSeries(); }));
    document.querySelectorAll('[data-kind]').forEach(b => b.addEventListener('click', () => { state.kind = b.dataset.kind; loadMovers(); }));
    document.querySelectorAll('[data-side]').forEach(b => b.addEventListener('click', () => { state.side = b.dataset.side; renderMoversTable(); }));
    document.getElementById('movers-head').addEventListener('click', e => {
      const b = e.target.closest('[data-sort]');
      if (!b) return;
      const k = b.dataset.sort;
      state.sort = state.sort.key === k ? { key: k, dir: -state.sort.dir } : { key: k, dir: k === 'item' ? 1 : -1 };
      renderMoversTable();
    });
    ['a-start', 'a-end', 'b-start', 'b-end', 'movers-n'].forEach(id => document.getElementById(id).addEventListener('change', loadMovers));
    setupNoteDrawer();
    await loadClient();
    const aba = qs.get('aba');
    const target = { paginas: 'sec-paginas', alertas: 'sec-alertas', anotacoes: 'sec-anotacoes' }[aba];
    // espera as seções de cima terminarem de crescer (listas e tabela chegam depois)
    if (target) setTimeout(() => document.getElementById(target).scrollIntoView({ block: 'start' }), 900);
  } catch (e) {
    toast(`Erro: ${e.message}`, 'error');
  }
})();

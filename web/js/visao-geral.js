// Visão geral: KPIs da carteira em bento, tendência (cliques e sessões em dois
// gráficos com o mesmo eixo de tempo), resumo + avisos/insights, faixa com as 3 maiores quedas e altas,
// grade de clientes (padrão: maiores quedas primeiro) com filtros, atividade recente e pendentes.
// Cores: verde ↗ = alta, vermelho ↘ = queda, âmbar = alerta; laranja só na ação principal.
import {
  api, initShell, esc, fmtCompact, fmtInt, fmtMoney, fmtPct, fmtDate, fmtDateTime, fmtWhen, isNum,
  TXT_UP, TXT_DOWN, toast, tipHtml, deltaChip, sparkSvg, alertPeriod,
} from './core.js';
import { lineChart } from './charts.js';
import { applyFixture, mountDevToggle } from './dev-fixtures.js';

const fmtMoneyFull = v => (isNum(v) ? 'R$ ' + v.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : '—');
const joinNames = names => names.length <= 1 ? (names[0] || '') : names.slice(0, -1).join(', ') + ' e ' + names[names.length - 1];
const MAX_CAROUSEL = 3;
const TONE_TXT = { error: 'text-dark-error-text', warning: 'text-dark-warning-text', success: 'text-dark-success-text', info: 'text-dark-on-surface-variant' };

let period = localStorage.getItem('periodo_carteira') || '28d';
let status = null;
let overviewData = null;
let alertSlugs = new Set();
let gridState = { filter: 'todos', platform: '', sort: 'queda' };

/* ------------------------------------------------------------------ avisos do sistema + insights (carrossel) */
function systemWarnings(st) {
  const r = st.daily_routine;
  const lastOk = r.last_ok ? `Última rotina concluída: ${fmtDateTime(r.last_ok)}` : 'Nenhuma rotina concluída com sucesso ainda';
  const items = [];
  if (!r.ran) {
    items.push({ tone: 'warning', icon: 'schedule', pill: 'Rotina não agendada', meta: lastOk,
      html: 'A rotina diária ainda não rodou. Veja no README como agendar.' });
    return items;
  }
  if (r.state === 'failed') {
    const names = [...new Set(r.errors.filter(e => e.client).map(e => e.client))];
    items.push(names.length
      ? { tone: 'warning', icon: 'sync_problem', pill: 'Falha de coleta', errors: r.errors, meta: lastOk,
        html: `A coleta diária falhou em ${names.length === 1 ? '1 cliente' : `${names.length} clientes`} (${esc(joinNames(names))}). Os números desses clientes podem estar incompletos.` }
      : { tone: 'warning', icon: 'sync_problem', pill: 'Falha na rotina', errors: r.errors, meta: lastOk,
        html: `A rotina diária de ${esc(fmtDateTime(r.started))} terminou com falha em: ${esc(r.failed_steps || 'etapa não identificada')}.` });
  }
  if (r.state === 'stuck') items.push({ tone: 'warning', icon: 'sync_problem', pill: 'Rotina travada', meta: lastOk,
    html: `A rotina diária iniciada em ${esc(fmtDateTime(r.started))} não terminou. Veja o log em data/logs/daily/.` });
  if (r.state === 'running') items.push({ tone: 'info', icon: 'sync', pill: 'Rotina em andamento', meta: lastOk,
    html: `A rotina diária está rodando desde ${esc(fmtDateTime(r.started))}.` });
  if (r.stale_36h) items.push({ tone: 'warning', icon: 'schedule', pill: 'Rotina em atraso', meta: lastOk,
    html: 'A rotina diária não termina com sucesso há mais de 36 horas. Verifique o agendamento.' });
  return items;
}

function insightItem(i) {
  const withHighlight = raw => {
    let html = esc(raw);
    if (i.highlight) {
      const h = esc(i.highlight), at = html.indexOf(h);
      if (at >= 0) html = html.slice(0, at) + `<strong class="font-semibold ${TONE_TXT[i.tone] || ''} tabular-nums">${h}</strong>` + html.slice(at + h.length);
    }
    return html;
  };
  if (i.groups && i.groups.length) {
    const body = i.groups.map(g => {
      const up = g.tone === 'success';
      return `<div class="flex flex-col gap-xs min-w-0">
        <span class="lbl flex items-center gap-1"><span class="${up ? TXT_UP : TXT_DOWN}" aria-hidden="true">${up ? '↗' : '↘'}</span>${esc(g.label)}</span>
        <ul class="flex flex-col gap-0.5">${g.items.map(x => `
          <li class="flex items-center justify-between gap-md font-body text-body-sm">
            <span class="truncate text-dark-on-surface">${esc(x.name)}</span>
            <span class="mono text-[12px] ${up ? TXT_UP : TXT_DOWN} whitespace-nowrap">${esc(x.value)} ${esc(i.unit || '')}</span>
          </li>`).join('')}</ul></div>`;
    }).join('');
    return { tone: i.tone, icon: i.icon || 'insights', pill: i.pill || 'Insight', html: withHighlight(i.headline), body, meta: i.meta || '' };
  }
  return { tone: i.tone, icon: i.icon || 'insights', pill: i.pill || 'Insight', html: withHighlight(i.text), meta: i.meta || '' };
}

const carousel = {
  items: [], idx: 0,
  set(st, insights, activeCount) {
    let items = [...systemWarnings(st), ...insights.map(insightItem)].slice(0, MAX_CAROUSEL);
    if (!items.length) {
      const r = st.daily_routine;
      items = [{ tone: 'info', icon: 'check_circle', pill: 'Operação normal', meta: r.last_ok ? `Última rotina concluída: ${fmtDateTime(r.last_ok)}` : '',
        html: activeCount
          ? `Todas as coletas da última rotina terminaram sem erro: ${activeCount} ${activeCount === 1 ? 'cliente ativo sincronizado' : 'clientes ativos sincronizados'}.`
          : 'A última rotina terminou sem erro, mas ainda não há clientes ativos para coletar.' }];
    }
    this.items = items;
    this.idx = Math.min(this.idx, items.length - 1);
    this.show();
  },
  show() {
    const it = this.items[this.idx];
    if (!it) return;
    document.getElementById('insight-pill').innerHTML = `<span class="material-symbols-outlined text-[16px] ${TONE_TXT[it.tone] || ''}" aria-hidden="true">${it.icon}</span><span class="${it.tone === 'warning' || it.tone === 'error' ? TONE_TXT[it.tone] : ''}">${esc(it.pill)}</span>`;
    document.getElementById('insight-headline').innerHTML = it.html;
    const body = document.getElementById('insight-body');
    body.innerHTML = it.body || '';
    body.classList.toggle('hidden', !it.body);
    const errs = document.getElementById('insight-errors');
    errs.innerHTML = (it.errors || []).slice(0, 6).map(e => `<div class="flex items-center justify-between gap-md font-body text-body-sm">
      <span class="truncate">${esc(e.client || '(geral)')} <span class="lbl-faint">${esc((e.source || '').toUpperCase())}</span></span>
      <span class="lbl truncate" data-tip="${esc(esc(e.detail || ''))}">${esc(e.reason || '')}</span></div>`).join('');
    errs.classList.toggle('hidden', !(it.errors || []).length);
    document.getElementById('insight-meta').textContent = it.meta || '';
    const nav = document.getElementById('insight-nav');
    nav.classList.toggle('hidden', this.items.length < 2);
    nav.classList.toggle('flex', this.items.length > 1);
    document.getElementById('insight-count').textContent = `${this.idx + 1} de ${this.items.length}`;
  },
  bind() {
    document.getElementById('insight-prev').addEventListener('click', () => { this.idx = (this.idx - 1 + this.items.length) % this.items.length; this.show(); });
    document.getElementById('insight-next').addEventListener('click', () => { this.idx = (this.idx + 1) % this.items.length; this.show(); });
  },
};

/* ------------------------------------------------------------------ KPIs da carteira */
const KPI_LABEL = {
  gsc_clicks: 'Cliques orgânicos · GSC', ga4_sessions: 'Sessões orgânicas · GA4',
  ga4_transactions: 'Transações', ga4_revenue: 'Receita', ga4_leads: 'Leads (key events)',
};
const KPI_FMT = { gsc_clicks: fmtInt, ga4_sessions: fmtInt, ga4_transactions: fmtInt, ga4_revenue: fmtMoney, ga4_leads: fmtInt };

function kpiTip(key, m, t) {
  const full = key === 'ga4_revenue' ? fmtMoneyFull : fmtInt;
  const w = t.windows[key.startsWith('gsc') ? 'gsc' : 'ga4'];
  const scope = key === 'ga4_transactions' || key === 'ga4_revenue' ? ' orgânica (só e-commerce)' : key === 'ga4_leads' ? ' orgânicos (só lead-gen)' : '';
  if (!isNum(m.previous) || !w) return tipHtml(KPI_LABEL[key] + scope, [['Atual', full(m.current_all ?? m.current)]], 'Sem período anterior comparável');
  return tipHtml(KPI_LABEL[key] + scope, [
    [`Atual (${fmtDate(w.cur[0], false)} a ${fmtDate(w.cur[1], false)})`, full(m.current)],
    [`Anterior (${fmtDate(w.prev[0], false)} a ${fmtDate(w.prev[1], false)})`, full(m.previous)],
    ['Variação', `${m.d_pct >= 0 ? '↗' : '↘'} ${fmtPct(m.d_pct)}`, m.d_pct >= 0 ? TXT_UP : TXT_DOWN],
  ], `${m.clients} ${m.clients === 1 ? 'cliente comparável' : 'clientes comparáveis'}`);
}

function kpiValue(key, m) {
  return KPI_FMT[key](isNum(m.previous) ? m.current : (m.current_all ?? m.current));
}

const KPI_ICON = { ga4_sessions: 'group', ga4_transactions: 'shopping_bag', ga4_revenue: 'payments', ga4_leads: 'contact_mail' };
const TILE_LABEL = { ga4_sessions: 'Sessões orgânicas', ga4_transactions: 'Transações', ga4_revenue: 'Receita', ga4_leads: 'Leads' };

const HERO_ICON = { gsc_clicks: 'ads_click', ga4_sessions: 'group' };
const HERO_LABEL = { gsc_clicks: 'Cliques orgânicos', ga4_sessions: 'Sessões orgânicas' };
const HERO_SRC = { gsc_clicks: 'Search Console', ga4_sessions: 'GA4' };

function renderKpis(t, hasLeads) {
  const w = t.windows;
  const per = `${t.days} dias`;
  document.getElementById('hero-period').textContent = `últimos ${per}`;
  // os dois números principais: ícone + rótulo, número grande + chip, sparkline na cor da direção
  for (const key of ['gsc_clicks', 'ga4_sessions']) {
    const m = t.metrics[key], el = document.getElementById(`hero-${key}`);
    if (!m) { el.innerHTML = ''; continue; }
    el.dataset.tip = kpiTip(key, m, t);
    el.innerHTML = `<div class="flex flex-col gap-md min-w-0">
      <span class="flex items-center gap-sm"><span class="icon-dot"><span class="material-symbols-outlined text-[16px]" aria-hidden="true">${HERO_ICON[key]}</span></span>
        <span class="font-label text-label-lg text-dark-on-surface">${HERO_LABEL[key]}</span><span class="lbl">${HERO_SRC[key]}</span></span>
      <div class="flex items-end justify-between gap-lg">
        <div class="flex flex-col gap-sm min-w-0">
          <span class="num text-display-xl whitespace-nowrap">${kpiValue(key, m)}</span>
          <span class="flex items-center gap-sm">${deltaChip(m.d_pct, { size: 'md', empty: 'sem comparação' })}<span class="lbl whitespace-nowrap">${isNum(m.previous) ? `antes ${fmtInt(m.previous)}` : 'sem período anterior'}</span></span>
        </div>
        <div class="w-44 xl:w-56 shrink-0 pb-sm">${sparkSvg(m.spark, { w: 220, h: 64, dir: Math.sign(m.d_pct || 0), cls: 'w-full h-16' })}</div>
      </div>
    </div>`;
  }
  const c = t.metrics.gsc_clicks;
  const item = (icon, text, tip) => `<span class="inline-flex items-center gap-xs"${tip ? ` data-tip="${esc(esc(tip))}"` : ''}><span class="material-symbols-outlined text-[15px]" aria-hidden="true">${icon}</span>${text}</span>`;
  document.getElementById('hero-meta').innerHTML = [
    c ? item('group', `<span class="text-dark-on-surface">${c.clients}</span> ${c.clients === 1 ? 'cliente comparável' : 'clientes comparáveis'}`,
      t.excluded.length ? `Fora da comparação (histórico curto ou coleta parada): ${t.excluded.join(', ')}` : '') : '',
    item('event', `GSC até ${fmtDate(w.gsc?.cur[1], false)} · GA4 até ${fmtDate(w.ga4?.cur[1], false)}`),
    item('compare_arrows', `contra os ${per} anteriores · tráfego orgânico`),
  ].join('');
  // cards compactos: transações, receita e leads
  const keys = ['ga4_transactions', 'ga4_revenue', ...(hasLeads ? ['ga4_leads'] : [])];
  const row = document.getElementById('kpi-row');
  row.className = `grid grid-cols-1 sm:grid-cols-2 ${keys.length > 2 ? 'xl:grid-cols-3' : ''} gap-lg`;
  row.innerHTML = keys.map(key => {
    const k = t.metrics[key];
    if (!k) return '';
    const scope = key === 'ga4_leads' ? 'lead-gen' : 'e-commerce';
    const tone = { ga4_transactions: 'tone-white', ga4_revenue: 'tone-gray', ga4_leads: 'tone-gray-2' }[key] || '';
    return `<article class="card kpi-tile ${tone} p-lg flex flex-col gap-lg min-w-0" data-tip="${esc(kpiTip(key, k, t))}">
      <span class="flex items-center gap-sm min-w-0">
        <span class="icon-dot"><span class="material-symbols-outlined text-[16px]" aria-hidden="true">${KPI_ICON[key]}</span></span>
        <span class="font-label text-label-lg text-dark-on-surface truncate">${TILE_LABEL[key]}</span><span class="lbl shrink-0">${scope}</span>
      </span>
      <div class="flex flex-col gap-xs">
        <div class="flex items-center justify-between gap-md">
          <span class="num text-[28px] leading-8 font-bold whitespace-nowrap">${kpiValue(key, k)}</span>
          <div class="w-32 shrink-0">${sparkSvg(k.spark, { w: 128, h: 34, dir: Math.sign(k.d_pct || 0), cls: 'w-full h-[34px]', area: false })}</div>
        </div>
        <span class="flex items-center gap-sm">${deltaChip(k.d_pct, { empty: 'sem comparação' })}<span class="lbl whitespace-nowrap">vs ${per} antes</span></span>
      </div>
    </article>`;
  }).join('');
}

/* ------------------------------------------------------------------ tendência */
function renderTrend(p) {
  const tr = p.trend;
  document.getElementById('trend-title').textContent = `Tendência da carteira · ${tr.days} dias`;
  const tot = arr => (arr && arr.length ? arr.reduce((a, x) => a + (x[1] || 0), 0) : null);
  document.getElementById('trend-total-gsc').textContent = fmtCompact(tot(tr.gsc));
  document.getElementById('trend-total-ga4').textContent = fmtCompact(tot(tr.ga4));
  const draw = (id, name, data) => {
    const el = document.getElementById(id);
    if (!data || !data.length) {
      if (el._chart) { el._chart.dispose(); el._chart = null; el._cfg = null; }
      el.innerHTML = '<div class="h-full flex items-center justify-center rounded-lg border border-dashed border-dark-outline-variant lbl">Sem dados no período</div>';
      return;
    }
    if (!el._chart) el.innerHTML = '';
    lineChart(el, { series: [{ name, color: '#121212', area: true, data }] });
  };
  draw('trend-gsc', 'Cliques GSC', tr.gsc);
  draw('trend-ga4', 'Sessões orgânicas', tr.ga4);
}

/* ------------------------------------------------------------------ resumo */
function renderSummary(p) {
  const c = p.status_counts, total = p.monitored || 1;
  document.getElementById('sum-monitored').textContent = `${p.monitored} ${p.monitored === 1 ? 'monitorado' : 'monitorados'}`;
  document.getElementById('sum-up').textContent = c.up;
  document.getElementById('sum-down').textContent = c.down;
  document.getElementById('sum-alert').textContent = alertSlugs.size;
  document.getElementById('bar-up').style.width = `${c.up / total * 100}%`;
  document.getElementById('bar-stable').style.width = `${c.stable / total * 100}%`;
  document.getElementById('bar-down').style.width = `${c.down / total * 100}%`;
  document.getElementById('sum-caption').textContent = `${c.stable} ${c.stable === 1 ? 'estável' : 'estáveis'} · semana atual contra as 4 anteriores · ${p.open_alerts} ${p.open_alerts === 1 ? 'alerta aberto' : 'alertas abertos'}`;
}

/* ------------------------------------------------------------------ faixa: maiores quedas e altas */
function renderMovers(m) {
  const cmp = m.comparison === 'base' ? 'última semana vs média de 4' : 'vs semana anterior';
  document.querySelectorAll('[data-movers-cmp]').forEach(el => { el.textContent = `${m.metric_label} · ${cmp}`; });
  const win = overviewData?.windows?.[m.metric.startsWith('gsc') ? 'gsc' : 'ga4'];
  const span = r => (r ? `${fmtDate(r[0], false)} a ${fmtDate(r[1], false)}` : '');
  const item = (x, i) => `<li><a href="/cliente?c=${encodeURIComponent(x.slug)}" class="card-link flex items-center gap-md rounded-lg px-md py-sm bg-dark-surface-container-low border border-dark-outline-variant hover:border-dark-outline min-w-0"
      data-tip="${esc(tipHtml(x.name, [
        [`Última semana${win ? ` (${span(win.cur)})` : ''}`, fmtInt(x.current)],
        [m.comparison === 'base' ? `Média de 4 semanas${win ? ` (${span(win.base)})` : ''}` : `Semana anterior${win ? ` (${span(win.prev)})` : ''}`, `${fmtInt(x.reference)} por semana`],
        ['Variação', `${x.delta >= 0 ? '↗' : '↘'} ${fmtPct(x.delta)}`, x.delta >= 0 ? TXT_UP : TXT_DOWN]], 'Clique para abrir o cliente'))}">
      <span class="flex-1 min-w-0 flex flex-col gap-1">
        <span class="font-title text-title-sm truncate">${esc(x.name)}</span>
        <span class="flex items-center gap-sm flex-wrap">${deltaChip(x.delta)}<span class="mono text-[11px] text-faint whitespace-nowrap">${fmtCompact(x.current)} vs ${fmtCompact(x.reference)}</span></span>
      </span></a></li>`;
  const empty = t => `<li class="sm:col-span-3 lbl py-sm">${t}</li>`;
  document.getElementById('movers-down').innerHTML = m.losses.map(item).join('') || empty('Nenhuma queda com volume suficiente.');
  document.getElementById('movers-up').innerHTML = m.gains.map(item).join('') || empty('Nenhuma alta com volume suficiente.');
}

async function loadPeriod() {
  document.querySelectorAll('[data-period]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.period === period)));
  try {
    const ctx = { overview: overviewData };
    const [p, ins] = (await Promise.all([api(`/api/portfolio?period=${period}`), api(`/api/insights/overview?period=${period}`)]))
      .map((r, i) => applyFixture(i ? '/api/insights/overview' : '/api/portfolio', r, ctx));
    const hasLeads = (overviewData?.clients || []).some(c => c.type === 'leads');
    renderKpis(p.totals, hasLeads);
    renderSummary(p);
    renderTrend(p);
    renderMovers(p.movers);
    if (status) carousel.set(status, ins.insights, overviewData ? overviewData.active : p.monitored);
  } catch (e) { toast(`Erro ao carregar os números da carteira: ${e.message}`, 'error'); }
}

/* ------------------------------------------------------------------ atividade recente */
function renderActivity(alerts, st) {
  const rows = [];
  const r = st?.daily_routine;
  if (r && r.state === 'failed') {
    for (const e of r.errors || []) rows.push({ when: r.started, sort: r.started, icon: 'sync_problem', iconCls: 'text-dark-warning-text',
      title: e.client || 'Rotina diária', line: `Coleta ${(e.source || '').toUpperCase()} falhou · ${e.reason || ''}`, chip: '<span class="chip chip-warn">falha</span>',
      tip: e.detail, href: e.slug ? `/cliente?c=${encodeURIComponent(e.slug)}` : '/alertas' });
  }
  for (const a of alerts) {
    const track = a.group === 'tracking';
    const up = a.severity === 'positive';
    rows.push({
      when: a.first_seen, sort: a.first_seen || '',
      icon: track ? 'warning' : up ? 'trending_up' : 'trending_down',
      iconCls: track || a.severity === 'attention' ? 'text-dark-warning-text' : up ? 'text-dark-success-text' : 'text-dark-error-text',
      title: a.client, line: `${track ? a.type_label : a.metric_label} · ${alertPeriod(a)}`,
      chip: !track && isNum(a.change_pct) ? deltaChip(a.change_pct, { digits: 0, invert: a.metric === 'gsc_position' }) : '<span class="chip chip-warn">tracking</span>',
      tip: a.text, href: `/alertas?id=${a.id}`, sev: a.severity,
    });
  }
  rows.sort((x, y) => String(y.sort).localeCompare(String(x.sort)));
  document.getElementById('activity').innerHTML = rows.slice(0, 10).map(x => `<li>
    <a href="${x.href}" class="flex items-start gap-md px-xs py-md border-b border-dark-outline-variant last:border-0 hover:bg-dark-surface-container-high/40 rounded-md transition-colors" data-tip="${esc(esc(x.tip || ''))}">
      <span class="w-8 h-8 shrink-0 rounded-full bg-dark-surface-container-high border border-dark-outline-variant flex items-center justify-center ${x.iconCls}">
        <span class="material-symbols-outlined text-[16px]" aria-hidden="true">${x.icon}</span></span>
      <span class="flex-1 min-w-0">
        <span class="flex items-center justify-between gap-sm"><span class="font-title text-title-sm truncate">${esc(x.title)}</span>${x.chip}</span>
        <span class="block lbl truncate">${esc(x.line)}</span>
        <span class="block lbl-faint tabular-nums">${esc(fmtWhen(x.when))}</span>
      </span></a></li>`).join('') || '<li class="lbl px-xs py-md">Nenhum alerta aberto. Tudo dentro do esperado.</li>';
}

/* ------------------------------------------------------------------ cards dos clientes */
const BUCKET = { critical: 'queda', attention: 'queda', positive: 'alta', normal: 'estavel', low_volume: 'estavel' };

/** Balão do card: todos os números do cliente (o card mostra só o principal). */
function cardTip(c) {
  const m = c.metrics, leads = c.type === 'leads';
  const row = (label, x, fmt = fmtInt) => [label, x ? `${fmt(x.current)}${isNum(x.d_base) ? `  ${x.d_base >= 0 ? '↗' : '↘'} ${fmtPct(x.d_base)}` : ''}` : '—',
    x && isNum(x.d_base) ? (x.d_base >= 0 ? TXT_UP : TXT_DOWN) : undefined];
  const rows = [row('Cliques (GSC)', m.gsc_clicks), row('Sessões orgânicas', m.ga4_sessions)];
  if (leads) rows.push(row('Leads (key events)', m.ga4_key_events));
  else rows.push(row('Transações', m.ga4_transactions), row('Receita', m.ga4_revenue, fmtMoney));
  return tipHtml(c.name, rows, `${[c.platform, c.domain].filter(Boolean).join(' · ')} · semana atual vs média das 4 anteriores`);
}

function metricRow(label, x, spark) {
  if (!x) return `<div class="flex items-center justify-between gap-md min-h-[44px]"><span class="flex flex-col"><span class="lbl">${label}</span><span class="font-label text-label-lg text-faint">Sem ${label === 'Cliques' ? 'GSC' : 'GA4'}</span></span></div>`;
  // rótulo + chip na primeira linha; número + sparkline na segunda (cabe com 3 cards por linha)
  return `<div class="flex flex-col gap-1.5">
    <div class="flex items-center justify-between gap-sm"><span class="lbl">${label}</span>${deltaChip(x.d_base)}</div>
    <div class="flex items-end justify-between gap-md">
      <span class="num text-[22px] leading-7 font-bold whitespace-nowrap">${fmtCompact(x.current)}</span>
      <div class="flex-1 max-w-[120px] min-w-[64px] pb-0.5">${sparkSvg(spark, { w: 120, h: 28, dir: Math.sign(x.d_base || 0), cls: 'w-full h-7', area: false })}</div>
    </div>
  </div>`;
}

function card(c) {
  const m = c.metrics;
  const noData = !m.gsc_clicks && !m.ga4_sessions && !m.ga4_key_events;
  const alert = alertSlugs.has(c.slug)
    ? `<span class="chip chip-warn shrink-0" data-tip="${esc(esc(c._alertText || 'Alerta aberto'))}"><span class="material-symbols-outlined text-[13px]" aria-hidden="true">warning</span>${(c._alerts || 0) > 1 ? c._alerts : ''}<span class="sr-only">alerta</span></span>` : '';
  const href = noData ? `/clientes?resolver=${encodeURIComponent(c.slug)}` : `/cliente?c=${encodeURIComponent(c.slug)}`;
  const body = noData
    ? '<div class="flex flex-col gap-xs py-sm"><span class="font-label text-label-lg text-dark-on-surface-variant">Sem dados ainda</span><span class="lbl-faint">Nenhum dado de GA4 ou Search Console coletado · ver no cadastro</span></div>'
    : `<div class="flex flex-col gap-md">${metricRow('Cliques', m.gsc_clicks, c.spark_clicks)}<div class="h-px bg-black/[0.07]"></div>${metricRow('Sessões', m.ga4_sessions, c.spark_sessions)}</div>`;
  return `<a href="${href}" class="card client-card p-lg flex flex-col gap-md min-w-0" data-tip="${noData ? '' : esc(cardTip(c))}">
    <header class="flex items-start justify-between gap-sm min-w-0">
      <span class="min-w-0 flex flex-col">
        <span class="font-label text-[15px] leading-5 font-semibold text-dark-on-surface truncate">${esc(c.name)}</span>
        <span class="lbl-faint truncate">${esc(c.platform || '—')}${c.type === 'leads' ? ' · lead-gen' : ''}</span>
      </span>${alert}
    </header>
    ${body}
  </a>`;
}

const addCard = () => `<a href="/clientes?novo=1" class="card-dashed min-h-[180px] p-lg flex flex-col items-center justify-center gap-sm text-center">
  <span class="w-10 h-10 rounded-md border border-dark-outline flex items-center justify-center"><span class="material-symbols-outlined text-[20px]" aria-hidden="true">add</span></span>
  <span class="font-title text-title-sm">Adicionar cliente</span>
  <span class="lbl-faint max-w-[220px]">Domínio + propriedade GA4 e GSC</span></a>`;

function renderGrid() {
  const rows = overviewData.clients;
  const { filter, platform, sort } = gridState;
  const list = rows.filter(r => (!platform || r.platform === platform) && (
    filter === 'todos' || (filter === 'alerta' ? alertSlugs.has(r.slug) : BUCKET[r.severity] === filter)));
  // ordena pelas mesmas variações que aparecem nos chips do card (cliques e sessões vs média de 4 semanas)
  const ds = r => [r.metrics.gsc_clicks?.d_base, r.metrics.ga4_sessions?.d_base].filter(isNum);
  const worst = r => (ds(r).length ? Math.min(...ds(r)) : Infinity);
  const best = r => (ds(r).length ? Math.max(...ds(r)) : -Infinity);
  if (sort === 'queda') list.sort((a, b) => worst(a) - worst(b));
  else if (sort === 'alta') list.sort((a, b) => best(b) - best(a));
  else if (sort === 'cliques') list.sort((a, b) => (b.metrics.gsc_clicks?.current || 0) - (a.metrics.gsc_clicks?.current || 0));
  else list.sort((a, b) => a.name.localeCompare(b.name, 'pt-BR'));
  document.getElementById('all-title').textContent = `Clientes · ${list.length}${list.length !== rows.length ? ` de ${rows.length}` : ''}`;
  document.getElementById('clients-grid').innerHTML = list.map(card).join('')
    + (list.length ? '' : `<p class="lbl col-span-full py-lg">${rows.length ? 'Nenhum cliente neste filtro.' : 'Nenhum cliente ativo ainda. Cadastre um cliente ou resolva um pendente em "Para configurar".'}</p>`) + addCard();
  document.querySelectorAll('[data-filter]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.filter === filter)));
}

function setupGrid() {
  const sel = document.getElementById('platform-filter');
  const plats = [...new Set(overviewData.clients.map(c => c.platform).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'pt-BR'));
  sel.innerHTML = '<option value="">Todas as plataformas</option>' + plats.map(p => `<option>${esc(p)}</option>`).join('');
  sel.addEventListener('change', () => { gridState.platform = sel.value; renderGrid(); });
  document.getElementById('sort-clients').addEventListener('change', e => { gridState.sort = e.target.value; renderGrid(); });
  document.querySelectorAll('[data-filter]').forEach(b => b.addEventListener('click', () => { gridState.filter = b.dataset.filter; renderGrid(); }));
  document.querySelectorAll('[data-goto]').forEach(b => b.addEventListener('click', () => {
    gridState.filter = b.dataset.goto;
    renderGrid();
    document.getElementById('all-title').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }));
  renderGrid();
  const w = overviewData.windows;
  document.getElementById('grid-caption').textContent = w.gsc && w.ga4
    ? `Cards: semana atual (GSC ${w.gsc.cur.map(d => fmtDate(d, false)).join(' a ')}, GA4 ${w.ga4.cur.map(d => fmtDate(d, false)).join(' a ')}) contra a média das 4 semanas anteriores. Sparklines: últimos dias de cada fonte, em verde quando sobe e vermelho quando cai.`
    : '';
}

/* ------------------------------------------------------------------ pendentes */
function renderPending(clients) {
  const pend = clients.filter(c => c.status === 'pending');
  document.getElementById('pending-wrap').classList.toggle('hidden', !pend.length);
  document.getElementById('pending-title').textContent = `Para configurar · ${pend.length}`;
  document.getElementById('pending-grid').innerHTML = pend.map(c => `<article class="rounded-lg bg-dark-surface-container-low border border-dark-outline-variant p-md flex flex-col gap-sm min-w-0">
      <div class="flex items-start justify-between gap-sm min-w-0">
        <h3 class="font-title text-title-sm truncate" data-tip="${esc(esc(c.name))}">${esc(c.name)}</h3>
        ${c.platform ? `<span class="tag shrink-0 max-w-[50%] truncate">${esc(c.platform)}</span>` : ''}
      </div>
      <p class="lbl line-clamp-2" data-tip="${esc(esc(c.pending_reason_text || ''))}">${esc((c.pending_reason_text || 'Sem motivo registrado').replaceAll('; ', ' · '))}</p>
      <a href="/clientes?resolver=${encodeURIComponent(c.slug)}" class="btn-ghost h-8 self-start">Resolver</a>
    </article>`).join('');
}

/* ------------------------------------------------------------------ início */
(async () => {
  status = await initShell();
  mountDevToggle();
  carousel.bind();
  document.querySelectorAll('[data-period]').forEach(b => b.addEventListener('click', () => {
    period = b.dataset.period;
    localStorage.setItem('periodo_carteira', period);
    loadPeriod();
  }));
  try {
    const [ov0, al0, cl] = await Promise.all([api('/api/overview'), api('/api/alerts?status=open'), api('/api/clients')]);
    // dados de teste (?data=pior|vazio|um) entram aqui, na fronteira dos dados; sem o parâmetro nada muda
    const ov = applyFixture('/api/overview', ov0, { clients: cl.clients });
    const al = applyFixture('/api/alerts', al0, { overview: ov });
    overviewData = ov;
    // "Em alerta": alerta crítico/atenção aberto (desempenho ou tracking), coleta com falha ou dado suspeito
    const active = new Set(ov.clients.map(c => c.slug));
    const bySlug = Object.fromEntries(ov.clients.map(c => [c.slug, c]));
    alertSlugs = new Set();
    for (const a of al.alerts) {
      if ((a.severity === 'critical' || a.severity === 'attention') && active.has(a.slug)) {
        alertSlugs.add(a.slug);
        const c = bySlug[a.slug];
        c._alerts = (c._alerts || 0) + 1;
        c._alertText = [c._alertText, a.text].filter(Boolean).join(' · ');
      }
    }
    for (const c of ov.clients) if (c.health.state !== 'ok') { alertSlugs.add(c.slug); c._alertText = [c._alertText, ...c.health.reasons].filter(Boolean).join(' · '); }
    setupGrid();
    renderActivity(al.alerts.filter(a => active.has(a.slug)), status);
    renderPending(cl.clients);
  } catch (e) {
    toast(`Erro ao carregar a visão geral: ${e.message}`, 'error');
  }
  await loadPeriod();
})();

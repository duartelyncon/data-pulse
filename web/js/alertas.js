// Alertas: lista estilo "atividade recente" agrupada por dia (o que mudou, quando e
// quanto), falhas de coleta da rotina diária no topo, resumo e insights na lateral, revisão com nota.
// Âmbar = alerta/atenção; ↘ vermelho = queda; ↗ verde = alta. Nada sai do dashboard.
import {
  api, initShell, refreshShell, getStatus, esc, fmtInt, fmtMoney, fmtDate, fmtDateTime, fmtWhen, isNum, parseDate,
  isoDate, alertPeriod, insightHtml, deltaChip, openDrawer, closeDrawer, bindDrawer, toast, qs,
} from './core.js';

let all = [];
let current = null;
let stFilter = 'open';

const fmtVal = (metric, v) => (!isNum(v) ? '—' : metric === 'ga4_revenue' ? fmtMoney(v) : fmtInt(v));

function sevMeta(a) {
  if (a.group === 'tracking') return { icon: 'warning', cls: 'text-dark-warning-text', label: 'Tracking' };
  if (a.severity === 'positive') return { icon: 'trending_up', cls: 'text-dark-success-text', label: 'Alta' };
  if (a.severity === 'critical') return { icon: 'trending_down', cls: 'text-dark-error-text', label: 'Queda crítica' };
  return { icon: 'trending_down', cls: 'text-dark-warning-text', label: 'Queda · atenção' };
}

function reviewTag(a) {
  if (a.status === 'closed') return '<span class="tag text-faint" data-tip="A condição deixou de valer">Encerrado</span>';
  if (a.review === 'resolved') return '<span class="tag">Resolvido</span>';
  if (a.review === 'seen') return '<span class="tag">Visto</span>';
  return '<span class="tag bg-dark-on-surface text-dark-surface border-transparent font-semibold">Novo</span>';
}

/* ------------------------------------------------------------------ falhas de coleta (rotina diária) */
function collectionRows(st) {
  if (!st) return [];
  const r = st.daily_routine;
  const rows = [];
  if (r.state === 'failed') {
    for (const e of r.errors || []) rows.push({ kind: 'coleta', slug: e.slug || '', client: e.client || 'Rotina diária', when: r.started,
      title: `Coleta ${(e.source || '').toUpperCase()} falhou`.trim(), text: e.reason || '', detail: e.detail || '' });
    if (!(r.errors || []).length) rows.push({ kind: 'coleta', slug: '', client: 'Rotina diária', when: r.started, title: 'Rotina com falha', text: r.failed_steps || '', detail: '' });
  }
  if (r.state === 'stuck') rows.push({ kind: 'coleta', slug: '', client: 'Rotina diária', when: r.started, title: 'Rotina travada', text: 'Iniciou e não terminou. Veja o log em data/logs/daily/.', detail: '' });
  if (r.stale_36h) rows.push({ kind: 'coleta', slug: '', client: 'Rotina diária', when: r.last_ok, title: 'Rotina em atraso', text: 'Não termina com sucesso há mais de 36 horas. Verifique o agendamento.', detail: '' });
  return rows;
}

/* ------------------------------------------------------------------ lista */
function filtered() {
  const fc = document.getElementById('filter-client').value;
  const fs = document.getElementById('filter-sev').value;
  const ft = document.getElementById('filter-type').value;
  if (ft === 'coleta') return [];
  return all.filter(a => (!fc || a.slug === fc) && (!fs || a.severity === fs) && (!ft || a.group === ft)
    && (stFilter === 'closed' ? a.status === 'closed' : a.status === 'open' && (stFilter === 'open' || a.review === stFilter)));
}

function dayLabel(iso) {
  if (!iso) return 'Sem data';
  const d = new Date(iso), now = new Date();
  const day = isoDate(d), today = isoDate(now), yest = isoDate(new Date(now.getTime() - 86400000));
  return day === today ? 'Hoje' : day === yest ? 'Ontem' : fmtDate(day);
}

function alertRow(a) {
  const m = sevMeta(a);
  const track = a.group === 'tracking';
  const what = track ? a.type_label : `${a.metric_label} ${a.severity === 'positive' ? 'subiu' : 'caiu'}`;
  const how = !track && isNum(a.change_pct)
    ? `<span class="flex items-center gap-sm justify-end">${deltaChip(a.change_pct, { digits: 0 })}</span>
       <span class="mono text-[11px] text-faint whitespace-nowrap">${fmtVal(a.metric, a.current_value)} vs ${fmtVal(a.metric, a.reference_value)}</span>`
    : '<span class="chip chip-warn">tracking</span>';
  return `<button type="button" data-id="${a.id}" class="alert-row w-full text-left flex items-start gap-md px-sm py-md rounded-lg hover:bg-dark-surface-container-high/40 transition-colors ${a.status === 'closed' ? 'opacity-60' : ''}">
    <span class="w-9 h-9 shrink-0 rounded-full bg-dark-surface-container-high border border-dark-outline-variant flex items-center justify-center ${m.cls}" data-tip="${esc(esc(m.label))}"><span class="material-symbols-outlined text-[18px]" aria-hidden="true">${m.icon}</span></span>
    <span class="flex-1 min-w-0 flex flex-col gap-0.5">
      <span class="flex items-center gap-sm min-w-0"><span class="font-title text-title-sm truncate">${esc(a.client)}</span>${reviewTag(a)}</span>
      <span class="font-body text-body-sm text-dark-on-surface truncate">${esc(what)}</span>
      <span class="lbl truncate" data-tip="${esc(esc(a.text))}">${esc(a.text)}</span>
      <span class="lbl-faint tabular-nums">${esc(alertPeriod(a))} · ${a.status === 'closed' ? `encerrado ${esc(fmtWhen(a.closed_at))}` : `desde ${esc(fmtWhen(a.first_seen))}`}</span>
    </span>
    <span class="shrink-0 flex flex-col items-end gap-xs pt-0.5">${how}</span>
  </button>`;
}

function collectionRow(c) {
  return `<a href="${c.slug ? `/cliente?c=${encodeURIComponent(c.slug)}` : '/'}" class="w-full flex items-start gap-md px-sm py-md rounded-lg hover:bg-dark-surface-container-high/40 transition-colors" data-tip="${esc(esc(c.detail || c.text))}">
    <span class="w-9 h-9 shrink-0 rounded-full bg-dark-warning-container border border-warning/25 flex items-center justify-center text-dark-warning-text"><span class="material-symbols-outlined text-[18px]" aria-hidden="true">sync_problem</span></span>
    <span class="flex-1 min-w-0 flex flex-col gap-0.5">
      <span class="font-title text-title-sm truncate">${esc(c.client)}</span>
      <span class="font-body text-body-sm text-dark-on-surface">${esc(c.title)}</span>
      ${c.text ? `<span class="lbl truncate">${esc(c.text)}</span>` : ''}
      <span class="lbl-faint tabular-nums">${esc(fmtWhen(c.when))}</span>
    </span>
    <span class="chip chip-warn shrink-0">falha de coleta</span>
  </a>`;
}

function render() {
  document.querySelectorAll('[data-st]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.st === stFilter)));
  const items = filtered();
  const ft = document.getElementById('filter-type').value, fc = document.getElementById('filter-client').value;
  const coll = stFilter === 'closed' || (ft && ft !== 'coleta') ? [] : collectionRows(getStatus()).filter(c => !fc || c.slug === fc);
  // agrupa por dia em que apareceu (ou encerrou)
  const key = a => (stFilter === 'closed' ? a.closed_at : a.first_seen) || '';
  items.sort((x, y) => String(key(y)).localeCompare(String(key(x))));
  const groups = [];
  for (const a of items) {
    const lab = dayLabel(key(a));
    if (!groups.length || groups[groups.length - 1].label !== lab) groups.push({ label: lab, items: [] });
    groups[groups.length - 1].items.push(a);
  }
  const head = t => `<h3 class="px-sm pt-md pb-xs lbl uppercase tracking-[0.08em] text-[11px]">${t}</h3>`;
  let html = '';
  if (coll.length) html += head('Coleta') + coll.map(collectionRow).join('');
  html += groups.map(g => head(esc(g.label)) + g.items.map(alertRow).join('')).join('');
  document.getElementById('alerts-list').innerHTML = html
    || `<p class="px-sm py-xl lbl">${stFilter === 'open' && !ft && !fc ? 'Nenhum alerta aberto. Tudo dentro do esperado.' : 'Nenhum alerta neste filtro.'}</p>`;
  const n = items.length + coll.length;
  document.getElementById('alerts-count').textContent = `${n} ${n === 1 ? 'item' : 'itens'}${coll.length ? ` · ${coll.length} ${coll.length === 1 ? 'falha de coleta' : 'falhas de coleta'}` : ''}`;
  document.querySelectorAll('.alert-row').forEach(row => row.addEventListener('click', () => openAlert(+row.dataset.id)));
}

function renderSummary() {
  const open = all.filter(a => a.status === 'open');
  const c = {
    critical: open.filter(a => a.severity === 'critical' && a.group !== 'tracking').length,
    attention: open.filter(a => a.severity === 'attention' && a.group !== 'tracking').length,
    tracking: open.filter(a => a.group === 'tracking').length,
    positive: open.filter(a => a.severity === 'positive').length,
    trackCrit: open.filter(a => a.group === 'tracking' && a.severity === 'critical').length,
  };
  const coll = collectionRows(getStatus()).length;
  const box = (label, n, icon, cls, set) => `<button type="button" data-quick="${set}" class="text-left rounded-lg p-md bg-dark-surface-container-low border border-dark-outline-variant hover:border-dark-outline transition-colors">
    <span class="lbl flex items-center gap-1"><span class="material-symbols-outlined text-[15px] ${cls}" aria-hidden="true">${icon}</span>${label}</span>
    <span class="block num text-display-md mt-xs">${n}</span></button>`;
  document.getElementById('summary').innerHTML = [
    box('Quedas críticas', c.critical, 'trending_down', 'text-dark-error-text', 'critical'),
    box('Quedas em atenção', c.attention, 'trending_down', 'text-dark-warning-text', 'attention'),
    box(`Tracking${c.trackCrit ? ` · ${c.trackCrit} ${c.trackCrit === 1 ? 'crítico' : 'críticos'}` : ''}`, c.tracking, 'warning', 'text-dark-warning-text', 'tracking'),
    box('Altas', c.positive, 'trending_up', 'text-dark-success-text', 'positive'),
  ].join('') + (coll ? `<button type="button" data-quick="coleta" class="col-span-2 text-left rounded-lg px-md py-sm bg-dark-warning-container border border-warning/25 flex items-center gap-sm font-body text-body-sm text-dark-on-surface"><span class="material-symbols-outlined text-[16px] text-dark-warning-text" aria-hidden="true">sync_problem</span>${coll} ${coll === 1 ? 'falha de coleta na última rotina' : 'falhas de coleta na última rotina'}</button>` : '');
  document.querySelectorAll('[data-quick]').forEach(b => b.addEventListener('click', () => {
    const q = b.dataset.quick;
    stFilter = 'open';
    document.getElementById('filter-sev').value = ['critical', 'attention', 'positive'].includes(q) ? q : '';
    document.getElementById('filter-type').value = q === 'tracking' ? 'tracking' : q === 'coleta' ? 'coleta' : (q === 'positive' ? '' : 'performance');
    render();
  }));
}

/* ------------------------------------------------------------------ revisão */
function openAlert(id) {
  const a = all.find(x => x.id === id);
  if (!a) return;
  current = a;
  const m = sevMeta(a);
  document.getElementById('ad-client').textContent = a.client;
  document.getElementById('ad-type').innerHTML = `<span class="${m.cls}">${esc(m.label)}</span> · ${esc(a.type_label)} · ${esc(a.status === 'closed' ? 'Encerrado' : a.review_label)}`;
  const track = a.group === 'tracking';
  document.getElementById('ad-numbers').innerHTML = track ? '' : [
    ['Agora', fmtVal(a.metric, a.current_value)], ['Referência', fmtVal(a.metric, a.reference_value)],
  ].map(([l, v]) => `<div class="rounded-lg bg-dark-surface-container-low border border-dark-outline-variant p-md"><span class="lbl">${l}</span><span class="block num text-[20px] leading-7 font-bold mt-xs">${v}</span></div>`).join('')
    + `<div class="rounded-lg bg-dark-surface-container-low border border-dark-outline-variant p-md"><span class="lbl">Variação</span><span class="block mt-sm">${deltaChip(a.change_pct, { size: 'md', digits: 0 })}</span></div>`;
  document.getElementById('ad-numbers').classList.toggle('hidden', track);
  document.getElementById('ad-desc').textContent = a.text;
  document.getElementById('ad-period').textContent = `Período: ${alertPeriod(a)}`;
  document.getElementById('ad-dates').textContent = `Apareceu em ${fmtDateTime(a.first_seen)} · última confirmação em ${fmtDateTime(a.last_seen)}${a.closed_at ? ` · encerrado em ${fmtDateTime(a.closed_at)}` : ''}${a.reviewed_at ? ` · revisado em ${fmtDateTime(a.reviewed_at)}` : ''}`;
  document.getElementById('ad-link').href = `/cliente?c=${encodeURIComponent(a.slug)}`;
  document.getElementById('ad-note').value = a.review_note || '';
  openDrawer('alert-drawer');
}

async function load() {
  const r = await api('/api/alerts');
  all = r.alerts;
  const sel = document.getElementById('filter-client');
  const keep = sel.value || qs.get('c') || '';
  const names = [...new Map(all.map(a => [a.slug, a.client])).entries()].sort((a, b) => a[1].localeCompare(b[1], 'pt-BR'));
  sel.innerHTML = '<option value="">Todos os clientes</option>' + names.map(([s, n]) => `<option value="${esc(s)}">${esc(n)}</option>`).join('');
  sel.value = names.some(([s]) => s === keep) ? keep : '';
  renderSummary();
  render();
}

/* ------------------------------------------------------------------ insights (por regra) */
async function loadInsights() {
  const wrap = document.getElementById('alert-insight');
  let items = [];
  try { items = (await api('/api/insights/alerts')).insights; } catch (e) { /* sem insight */ }
  wrap.classList.toggle('hidden', !items.length);
  if (!items.length) return;
  let idx = 0;
  const show = () => {
    document.getElementById('alert-insight-count').textContent = items.length > 1 ? `${idx + 1} de ${items.length}` : '';
    document.getElementById('alert-insight-nav').classList.toggle('hidden', items.length < 2);
    const it = items[idx];
    const facts = document.getElementById('alert-insight-facts');
    if (it.headline) {
      document.getElementById('alert-insight-text').innerHTML = `${esc(it.client)} <span class="text-faint">·</span> ` + insightHtml({ ...it, text: it.headline });
      facts.innerHTML = (it.facts || []).map(f => `<li class="flex items-baseline justify-between gap-md font-body text-body-sm border-b border-dark-outline-variant last:border-0 py-xs">
          <span class="text-dark-on-surface-variant">${esc(f.label)}</span>
          <strong class="font-medium text-dark-on-surface tabular-nums text-right">${esc(f.value)}</strong></li>`).join('')
        + `<li class="pt-sm"><a href="/cliente?c=${encodeURIComponent(it.slug)}" class="btn-ghost h-8">Abrir o cliente</a></li>`;
      facts.classList.remove('hidden');
    } else {
      document.getElementById('alert-insight-text').innerHTML = insightHtml(it);
      facts.classList.add('hidden');
    }
  };
  document.getElementById('alert-insight-prev').onclick = () => { idx = (idx - 1 + items.length) % items.length; show(); };
  document.getElementById('alert-insight-next').onclick = () => { idx = (idx + 1) % items.length; show(); };
  show();
}

(async () => {
  await initShell();
  loadInsights();
  bindDrawer('alert-drawer', ['close-alert-drawer']);
  ['filter-client', 'filter-sev', 'filter-type'].forEach(id => document.getElementById(id).addEventListener('change', render));
  document.querySelectorAll('[data-st]').forEach(b => b.addEventListener('click', () => { stFilter = b.dataset.st; render(); }));
  document.querySelectorAll('.status-action').forEach(btn => btn.addEventListener('click', async () => {
    if (!current) return;
    btn.disabled = true;
    try {
      await api(`/api/alerts/${current.id}/review`, { method: 'POST', json: { review: btn.dataset.review, note: document.getElementById('ad-note').value } });
      toast(`Alerta de ${current.client} marcado como ${btn.textContent.trim().toLowerCase().replace('voltar a ', '')}.`);
      closeDrawer('alert-drawer');
      await Promise.all([load(), refreshShell(), loadInsights()]);
    } catch (e) { toast(e.message, 'error'); } finally { btn.disabled = false; }
  }));
  try {
    await load();
    const id = +qs.get('id');
    if (id) {
      const a = all.find(x => x.id === id);
      if (a && a.status === 'closed') stFilter = 'closed';
      render();
      openAlert(id);
    }
  } catch (e) { toast(`Erro ao carregar os alertas: ${e.message}`, 'error'); }
})();

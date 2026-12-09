// Tela Cadastro: carteira, resolver pendência/editar, novo cliente, importar/exportar,
// recarregar propriedades do Google, coletas em andamento e propriedades ignoradas.
import { api, initShell, refreshShell, esc, fmtInt, fmtDate, fmtDateTime, fmtWhen, openDrawer, closeDrawer, bindDrawer, toast, qs } from './core.js';

// Estilos: âmbar = pendência/atenção; nada de verde/vermelho fora de alta/queda.
const INPUT = 'w-full h-10 px-md rounded-lg bg-dark-surface-container-low border border-dark-outline-variant text-dark-on-surface font-body text-body-sm placeholder:text-faint focus:border-dark-outline focus:ring-0';
const LABEL = 'block lbl mb-xs';
const BTN = 'btn-ghost';
const BTN_PRIMARY = 'btn-primary';
const BTN_DANGER = 'btn bg-dark-warning-container border border-warning/30 text-dark-warning-text hover:border-warning/60';
const MUTED = 'text-dark-on-surface-variant';
const TH = 'px-sm py-sm lbl font-medium';
const shortDate = d => (String(d).slice(0, 4) === String(new Date().getFullYear()) ? fmtDate(d, false) : fmtDate(d));

let clients = [];
let filter = null;
let meta = null;

/* ------------------------------------------------------------------ tabela da carteira */
function statusHtml(s) {
  if (s === 'pending') return '<span class="chip chip-md chip-warn"><span class="material-symbols-outlined text-[14px]" aria-hidden="true">pending</span>Pendente</span>';
  if (s === 'active') return '<span class="inline-flex items-center gap-xs font-label text-label-sm text-dark-on-surface"><span class="w-2 h-2 rounded-full bg-dark-on-surface" aria-hidden="true"></span>Ativo</span>';
  return `<span class="inline-flex items-center gap-xs font-label text-label-sm text-faint"><span class="material-symbols-outlined text-[15px]" aria-hidden="true">pause_circle</span>Inativo</span>`;
}

function renderChips() {
  const n = s => clients.filter(c => c.status === s).length;
  const labels = { pending: `Pendentes · ${n('pending')}`, active: `Ativos · ${n('active')}`, inactive: `Inativos · ${n('inactive')}`, all: `Todos · ${clients.length}` };
  document.querySelectorAll('[data-status]').forEach(b => {
    b.textContent = labels[b.dataset.status];
    b.setAttribute('aria-pressed', String(b.dataset.status === filter));
  });
  document.getElementById('portfolio-caption').textContent =
    `${clients.length} clientes · ${n('active')} ativos · ${n('pending')} pendentes${n('inactive') ? ` · ${n('inactive')} inativos` : ''}`;
}

const sourceCell = (val, empty, extra = '') => (val
  ? `<span class="flex items-center gap-sm min-w-0"><span class="mono text-[12px] text-dark-on-surface truncate max-w-[200px]" data-tip="${esc(esc(val))}">${esc(val)}</span>${extra}</span>`
  : `<span class="lbl-faint whitespace-nowrap">${empty}</span>`);

function renderTable() {
  renderChips();
  const q = document.getElementById('search-table').value.toLowerCase().trim();
  const rows = clients.filter(c => (filter === 'all' || c.status === filter)
    && (!q || [c.name, c.domain, c.platform].join(' ').toLowerCase().includes(q)));
  const tbody = document.getElementById('clients-tbody');
  tbody.innerHTML = rows.map(c => {
    const pend = c.status === 'pending';
    const gscType = c.gsc_type === 'domain' ? '<span class="tag">domínio</span>' : c.gsc_type === 'prefix' ? '<span class="tag">prefixo</span>' : '';
    return `<tr class="hover:bg-dark-surface-container-high/40 transition-colors cursor-pointer client-row" data-slug="${esc(c.slug)}">
      <td class="px-md py-md min-w-[220px]"><span class="block font-title text-title-sm text-dark-on-surface">${esc(c.name)}</span><span class="block lbl-faint">${esc(c.domain)}${c.type === 'leads' ? ' · lead-gen' : ''}</span></td>
      <td class="px-md py-md whitespace-nowrap">${statusHtml(c.status)}</td>
      <td class="px-md py-md whitespace-nowrap">${c.platform ? `<span class="tag">${esc(c.platform)}</span>` : '<span class="lbl-faint">—</span>'}</td>
      <td class="px-md py-md">${sourceCell(c.ga4_property_id, 'não vinculado')}</td>
      <td class="px-md py-md">${sourceCell(c.gsc_site, 'não vinculado', gscType)}</td>
      <td class="px-md py-md font-body text-body-sm min-w-[160px] max-w-[240px] ${pend ? 'text-dark-warning-text' : 'text-faint'}">${pend ? (c.pending_reason_text || 'sem motivo registrado').split('; ').map(t => `<span class="block">${esc(t)}</span>`).join('') : '—'}</td>
      <td class="px-md py-md text-right whitespace-nowrap"><span class="${pend ? 'btn-ghost h-8' : 'lbl'}">${pend ? 'Resolver' : 'Editar'}</span></td>
    </tr>`;
  }).join('') || `<tr><td colspan="7" class="px-lg py-lg lbl">Nenhum cliente neste filtro.</td></tr>`;
  tbody.querySelectorAll('.client-row').forEach(tr => tr.addEventListener('click', () => openClient(tr.dataset.slug)));
}

async function loadClients() {
  const r = await api('/api/clients');
  clients = r.clients;
  if (filter === null) filter = clients.some(c => c.status === 'pending') ? 'pending' : 'all';
  document.getElementById('props-refreshed').textContent = `Propriedades lidas do Google: ${r.properties_refreshed_at ? fmtDateTime(r.properties_refreshed_at) : 'nunca'}`;
  renderTable();
}

/* ------------------------------------------------------------------ seletores de propriedade (GA4 e GSC)
 * picker = { source, prefix, cands, value, current, client (ou null), onChange }
 * Renderiza a seção num elemento e mantém picker.value com a chave escolhida.
 */
const volume = r => (r.sessions_28d !== undefined ? r.sessions_28d : r.clicks_28d);

/** Recomendada: entre as compatíveis com o domínio e livres, a com mais volume nos últimos 28 dias. */
function recommendedKey(pk) {
  const ok = pk.cands.rows.filter(r => r.suggested && !r.linked_to.length && volume(r) > 0);
  ok.sort((a, b) => (volume(b) || 0) - (volume(a) || 0) || String(b.last_data_date || '').localeCompare(String(a.last_data_date || '')));
  return ok.length ? ok[0].key : null;
}

function linkCell(r, pk) {
  if (r.linked_to.length) return `<span class="tag" data-tip="${esc(esc(r.linked_to.map(x => x.name).join(', ')))}">Já é de ${esc(r.linked_to[0].name)}${r.linked_to.length > 1 ? ` +${r.linked_to.length - 1}` : ''}</span>`;
  const tags = [];
  if (pk.current && r.key === pk.current) tags.push('<span class="tag text-dark-on-surface">Atual</span>');
  if (r.key === pk.recommended) tags.push('<span class="tag bg-dark-on-surface text-dark-surface border-transparent font-semibold">Recomendada</span>');
  if (!volume(r)) tags.push('<span class="chip chip-warn" data-tip="Sem dados nos últimos 28 dias: provavelmente abandonada ou duplicada">Sem dados 28d</span>');
  return tags.join(' ') || '<span class="lbl-faint">Disponível</span>';
}

const ignoreBtn = r => `<button type="button" data-ignore="${esc(r.key)}" data-tip="Marcar como ignorar/abandonada: deixa de ser sugerida e some da lista (dá para restaurar no fim da página)" aria-label="Marcar como ignorar/abandonada" class="w-7 h-7 rounded-full flex items-center justify-center ${MUTED} hover:text-dark-warning-text hover:bg-dark-surface-container-high"><span class="material-symbols-outlined text-[16px]" aria-hidden="true">block</span></button>`;

const rowCls = (r, pk, linked) => `${linked ? 'opacity-60' : 'hover:bg-dark-surface-container-high/40 cursor-pointer'} ${r.key === pk.value ? 'bg-dark-surface-container-high/60' : ''}`;
const compat = r => (r.suggested ? '<span class="tag mr-xs" data-tip="Compatível com o domínio do cliente">domínio</span>' : '');

function ga4RowHtml(r, pk) {
  const linked = r.linked_to.length > 0;
  const stream = (r.streams || [])[0] || '';
  return `<tr class="${rowCls(r, pk, linked)}" data-key="${esc(r.key)}">
    <td class="px-sm py-sm"><input type="radio" name="${pk.prefix}-ga4" value="${esc(r.key)}" ${r.key === pk.value ? 'checked' : ''} ${linked ? 'disabled' : ''}></td>
    <td class="px-sm py-sm min-w-[200px]"><span class="block font-title text-title-sm ${linked ? MUTED : 'text-dark-on-surface'}">${compat(r)}${esc(r.name)}</span>
      <span class="block lbl-faint truncate max-w-[260px]" data-tip="${esc(esc((r.streams || []).join(' ')))}">${esc(r.account || '')}${stream ? ' · ' + esc(stream) : ''}</span></td>
    <td class="px-sm py-sm mono text-[12px]">${esc(r.key)}</td>
    <td class="px-sm py-sm text-right mono text-[12px]">${r.sessions_28d == null ? '?' : fmtInt(r.sessions_28d)}</td>
    <td class="px-sm py-sm text-right mono text-[12px]">${r.transactions_28d == null ? '?' : fmtInt(r.transactions_28d)}</td>
    <td class="px-sm py-sm mono text-[12px] whitespace-nowrap">${r.last_data_date ? shortDate(r.last_data_date) : '<span class="lbl-faint">sem dados</span>'}</td>
    <td class="px-sm py-sm">${linkCell(r, pk)}</td>
    <td class="px-xs py-sm">${ignoreBtn(r)}</td></tr>`;
}

function gscRowHtml(r, pk) {
  const linked = r.linked_to.length > 0;
  return `<tr class="${rowCls(r, pk, linked)}" data-key="${esc(r.key)}">
    <td class="px-sm py-sm"><input type="radio" name="${pk.prefix}-gsc" value="${esc(r.key)}" ${r.key === pk.value ? 'checked' : ''} ${linked ? 'disabled' : ''}></td>
    <td class="px-sm py-sm"><span class="flex items-center min-w-0">${compat(r)}<span class="mono text-[12px] ${linked ? MUTED : 'text-dark-on-surface'} max-w-[300px] truncate" data-tip="${esc(esc(r.key))}">${esc(r.key)}</span></span></td>
    <td class="px-sm py-sm"><span class="tag">${r.gsc_type === 'domain' ? 'domínio' : 'prefixo'}</span></td>
    <td class="px-sm py-sm text-right mono text-[12px]">${r.clicks_28d == null ? '?' : fmtInt(r.clicks_28d)}</td>
    <td class="px-sm py-sm lbl">${esc(permLabel(r.permission))}</td>
    <td class="px-sm py-sm">${linkCell(r, pk)}</td>
    <td class="px-xs py-sm">${ignoreBtn(r)}</td></tr>`;
}

const PERMS = { siteOwner: 'Proprietário', siteFullUser: 'Usuário completo', siteRestrictedUser: 'Usuário restrito', siteUnverifiedUser: 'Não verificado' };
const permLabel = p => PERMS[p] || p || '—';

function pickerSectionHtml(pk, n) {
  const isGa4 = pk.source === 'ga4';
  const head = isGa4
    ? `<th class="${TH}"></th><th class="${TH}">Nome</th><th class="${TH}">ID</th><th class="${TH} text-right">Sessões 28d</th><th class="${TH} text-right">Transações 28d</th><th class="${TH}">Último dado</th><th class="${TH}">Situação</th><th class="${TH}"></th>`
    : `<th class="${TH}"></th><th class="${TH}">Site</th><th class="${TH}">Tipo</th><th class="${TH} text-right">Cliques 28d</th><th class="${TH}">Permissão</th><th class="${TH}">Situação</th><th class="${TH}"></th>`;
  return `<section class="flex flex-col gap-md">
    <div class="flex flex-wrap items-end justify-between gap-sm">
      <div class="flex flex-col gap-xs"><h3 class="font-headline text-headline-md"><span class="mono text-faint mr-xs">${n}</span>${isGa4 ? 'Propriedade GA4' : 'Site do Search Console'}</h3>
        <p id="${pk.prefix}-${pk.source}-hint" class="lbl"></p></div>
      <div class="relative"><span class="material-symbols-outlined text-[16px] text-dark-on-surface-variant absolute left-3 top-1/2 -translate-y-1/2" aria-hidden="true">search</span>
        <input type="search" id="${pk.prefix}-${pk.source}-search" placeholder="Buscar entre todas" class="field pl-9 pr-md w-60 placeholder:text-faint"></div>
    </div>
    <div class="border border-dark-outline-variant rounded-lg overflow-x-auto">
      <table class="w-full text-left border-collapse">
        <thead class="bg-dark-surface-container-low"><tr>${head}</tr></thead>
        <tbody id="${pk.prefix}-${pk.source}-tbody" class="divide-y divide-dark-outline-variant"></tbody>
      </table>
    </div>
    <p id="${pk.prefix}-${pk.source}-warn" class="hidden rounded-lg bg-dark-warning-container border border-warning/25 px-md py-sm font-body text-body-sm text-dark-on-surface"></p>
  </section>`;
}

function renderPicker(pk) {
  const tbody = document.getElementById(`${pk.prefix}-${pk.source}-tbody`);
  if (!tbody) return;
  const q = (document.getElementById(`${pk.prefix}-${pk.source}-search`)?.value || '').toLowerCase().trim();
  const rows = pk.cands.rows;
  pk.recommended = recommendedKey(pk);
  const hint = document.getElementById(`${pk.prefix}-${pk.source}-hint`);
  if (hint) {
    const comp = rows.filter(r => r.suggested);
    const noun = pk.source === 'ga4' ? ['propriedade compatível', 'propriedades compatíveis'] : ['site compatível', 'sites compatíveis'];
    hint.textContent = !comp.length ? 'Nenhuma opção compatível com o domínio. Busque por nome, ID ou URL.'
      : comp.length === 1 ? `1 ${noun[0]} com o domínio.`
        : `${comp.length} ${noun[1]} com o domínio (duplicadas ou abandonadas são comuns). A recomendada é a com mais ${pk.source === 'ga4' ? 'sessões' : 'cliques'} nos últimos 28 dias.`;
  }
  const list = q
    ? rows.filter(r => [r.name, r.key, r.account, ...(r.streams || [])].join(' ').toLowerCase().includes(q)).slice(0, 50)
    : rows.filter(r => r.suggested || r.key === pk.value || r.key === pk.current);
  const rowHtml = pk.source === 'ga4' ? ga4RowHtml : gscRowHtml;
  const cols = pk.source === 'ga4' ? 8 : 7;
  let html = list.map(r => rowHtml(r, pk)).join('');
  if (pk.current && !rows.some(r => r.key === pk.current)) {
    html += `<tr data-key="${esc(pk.current)}"><td class="px-md py-sm"><input type="radio" name="${pk.prefix}-${pk.source}" value="${esc(pk.current)}" ${pk.value === pk.current ? 'checked' : ''}></td><td class="px-md py-sm lbl" colspan="${cols - 2}"><span class="mono text-[12px] text-dark-on-surface">${esc(pk.current)}</span> (fora do cache: ignorada ou sem acesso)</td><td class="px-md py-sm"><span class="tag text-dark-on-surface">Atual</span></td></tr>`;
  }
  if (!list.length && !q) {
    html = `<tr><td colspan="${cols}" class="px-md py-md lbl">${pk.domain ? `Nenhum${pk.source === 'ga4' ? 'a propriedade' : ' site'} com o domínio ${esc(pk.domain)} na conta logada. Busque acima por nome, ID ou URL, ou recarregue as propriedades do Google.` : 'Informe o domínio para ver as sugestões, ou busque acima.'}</td></tr>` + html;
  }
  html += `<tr class="hover:bg-dark-surface-container-high/40 cursor-pointer" data-key=""><td class="px-sm py-sm"><input type="radio" name="${pk.prefix}-${pk.source}" value="" ${!pk.value ? 'checked' : ''}></td><td class="px-sm py-sm lbl" colspan="${cols - 1}">${pk.source === 'ga4' ? 'Nenhuma propriedade GA4' : 'Nenhum site do Search Console'}</td></tr>`;
  tbody.innerHTML = html;
  tbody.querySelectorAll('tr[data-key]').forEach(tr => tr.addEventListener('click', e => {
    if (e.target.closest('button[data-ignore]')) return;
    const radio = tr.querySelector('input[type=radio]');
    if (!radio || radio.disabled) return;
    radio.checked = true;
    pk.value = radio.value || null;
    renderPicker(pk);
    pk.onChange && pk.onChange();
  }));
  tbody.querySelectorAll('button[data-ignore]').forEach(b => b.addEventListener('click', () => ignoreProperty(pk, b.dataset.ignore)));
  pickerWarn(pk);
}

function pickerWarn(pk) {
  const el = document.getElementById(`${pk.prefix}-${pk.source}-warn`);
  if (!el) return;
  const r = pk.cands.rows.find(x => x.key === pk.value);
  let msg = '';
  if (r && pk.source === 'ga4' && !r.sessions_28d) msg = 'Esta propriedade não teve sessões nos últimos 28 dias: pode ser uma duplicada ou abandonada.';
  if (r && pk.source === 'gsc' && !r.clicks_28d) msg = 'Este site não teve cliques nos últimos 28 dias: pode ser um duplicado ou abandonado.';
  if (!msg && r && pk.recommended && r.key !== pk.recommended && r.suggested) {
    const rec = pk.cands.rows.find(x => x.key === pk.recommended);
    if (rec && (volume(rec) || 0) > (volume(r) || 0) * 3) msg = `Há outra opção compatível com bem mais ${pk.source === 'ga4' ? 'sessões' : 'cliques'} (${pk.source === 'ga4' ? rec.name : rec.key}: ${fmtInt(volume(rec))}). Confira se esta é a certa.`;
  }
  el.textContent = msg;
  el.classList.toggle('hidden', !msg);
}

async function ignoreProperty(pk, key) {
  const r = pk.cands.rows.find(x => x.key === key);
  const label = r ? (r.name && r.name !== key ? `${r.name} (${key})` : key) : key;
  try {
    await api('/api/properties/ignore', { method: 'POST', json: { source: pk.source, key, reason: 'marcada na tela Clientes' } });
    toast(`${label} marcada como ignorar/abandonada. Para desfazer, use "Propriedades ignoradas" no fim da página.`);
    pk.cands.rows = pk.cands.rows.filter(x => x.key !== key);
    if (pk.value === key) pk.value = pk.current && pk.current !== key ? pk.current : null;
    renderPicker(pk);
    pk.onChange && pk.onChange();
    loadIgnored();
  } catch (e) { toast(e.message, 'error'); }
}

function bindPickerSearch(pk) {
  document.getElementById(`${pk.prefix}-${pk.source}-search`).addEventListener('input', () => renderPicker(pk));
}

/* ------------------------------------------------------------------ campos do cliente */
function fieldsGridHtml(prefix, c) {
  const platforms = meta.platforms;
  const known = !c.platform || platforms.includes(c.platform);
  const v = x => esc(x || '');
  return `
      <div><label class="${LABEL}" for="${prefix}-name">Nome</label><input id="${prefix}-name" class="${INPUT}" value="${v(c.name)}" maxlength="200" placeholder="Nome do cliente"></div>
      <div><label class="${LABEL}" for="${prefix}-domain">Domínio (sem protocolo e sem www)</label><input id="${prefix}-domain" class="${INPUT}" value="${v(c.domain)}" placeholder="lojaomega.com.br"></div>
      <div><label class="${LABEL}" for="${prefix}-url">URL principal</label><input id="${prefix}-url" class="${INPUT}" value="${v(c.main_url)}" placeholder="https://www.exemplo.com.br/"></div>
      <div><label class="${LABEL}" for="${prefix}-platform">Plataforma</label>
        <select id="${prefix}-platform" class="${INPUT}"><option value="">— escolha —</option>${platforms.map(p => `<option ${p === c.platform ? 'selected' : ''}>${esc(p)}</option>`).join('')}<option value="__outra" ${known ? '' : 'selected'}>Outra…</option></select>
        <input id="${prefix}-platform-other" class="${INPUT} mt-xs ${known ? 'hidden' : ''}" placeholder="Qual plataforma?" value="${known ? '' : v(c.platform)}"></div>
      <div><label class="${LABEL}" for="${prefix}-type">Tipo</label>
        <select id="${prefix}-type" class="${INPUT}"><option value="ecommerce" ${c.type !== 'leads' ? 'selected' : ''}>E-commerce</option><option value="leads" ${c.type === 'leads' ? 'selected' : ''}>Leads</option></select></div>
      <div><label class="${LABEL}" for="${prefix}-event">Evento de conversão</label><input id="${prefix}-event" class="${INPUT}" value="${v(c.conversion_event)}"></div>
      <div class="sm:col-span-2"><label class="${LABEL}" for="${prefix}-notes">Observações</label><input id="${prefix}-notes" class="${INPUT}" value="${v(c.notes)}"></div>`;
}

function bindFields(prefix) {
  document.getElementById(`${prefix}-platform`).addEventListener('change', e => document.getElementById(`${prefix}-platform-other`).classList.toggle('hidden', e.target.value !== '__outra'));
  // evento padrão acompanha o tipo enquanto o usuário não escreveu outro
  const type = document.getElementById(`${prefix}-type`), ev = document.getElementById(`${prefix}-event`);
  type.addEventListener('change', () => {
    if (type.value === 'ecommerce' && !ev.value) ev.value = 'purchase';
    if (type.value === 'leads' && ev.value === 'purchase') ev.value = '';
  });
}

function readFields(prefix) {
  const v = id => document.getElementById(`${prefix}-${id}`).value;
  const plat = v('platform') === '__outra' ? v('platform-other') : v('platform');
  return { name: v('name'), domain: v('domain'), main_url: v('url'), platform: plat, type: v('type'),
    conversion_event: v('event'), notes: v('notes') };
}

/* ------------------------------------------------------------------ painel do cliente (resolver/editar) */
let cur = null; // { client, ga4: picker, gsc: picker }

async function checkHistory() {
  const box = document.getElementById('history-box');
  if (!box || !cur) return;
  const c = cur.client, ga4 = cur.ga4.value || null, gsc = cur.gsc.value || null;
  if (ga4 === (c.ga4_property_id || null) && gsc === (c.gsc_site || null)) { box.classList.add('hidden'); return; }
  try {
    const r = await api(`/api/clients/${c.slug}/history-check?ga4=${encodeURIComponent(ga4 || '')}&gsc=${encodeURIComponent(gsc || '')}`);
    const parts = Object.entries(r.to_clear).map(([s, n]) => `${s.toUpperCase()} (${fmtInt(n)} linhas)`);
    box.classList.toggle('hidden', !parts.length);
    if (parts.length) document.getElementById('history-text').textContent = `Apagar o histórico já coletado de ${parts.join(' e ')}, que veio da propriedade anterior (recomendado, para não misturar dados de propriedades diferentes)`;
  } catch (e) { box.classList.add('hidden'); }
}

function footerHtml(status) {
  const del = `<button type="button" data-act="delete" class="${BTN_DANGER}">Excluir</button>`;
  if (status === 'pending') {
    return `<div class="flex gap-sm">${del}<button type="button" data-act="inactivate" class="${BTN}">Inativar</button></div>
      <div class="flex gap-sm"><button type="button" data-act="save-pending" class="${BTN}">Salvar sem ativar</button>
      <button type="button" data-act="resolve" class="${BTN_PRIMARY}">Resolver pendência</button></div>`;
  }
  if (status === 'active') {
    return `<div class="flex gap-sm">${del}<button type="button" data-act="inactivate" class="${BTN}">Inativar</button></div>
      <div class="flex gap-sm"><button type="button" data-act="save" class="${BTN_PRIMARY}">Salvar alterações</button></div>`;
  }
  return `<div class="flex gap-sm">${del}</div>
    <div class="flex gap-sm"><button type="button" data-act="save" class="${BTN}">Salvar</button>
    <button type="button" data-act="reactivate" class="${BTN_PRIMARY}">Reativar</button></div>`;
}

const ACT_LABEL = { resolve: 'Resolver pendência', 'save-pending': 'Salvar sem ativar', save: 'Salvar', inactivate: 'Inativar', reactivate: 'Reativar' };

async function openClient(slug) {
  const c = clients.find(x => x.slug === slug);
  if (!c) { toast(`Cliente não encontrado: ${slug}`, 'error'); return; }
  const title = c.status === 'pending' ? 'Resolver pendência' : c.status === 'active' ? 'Editar' : 'Cliente inativo';
  document.getElementById('drawer-client-name').textContent = `${title} · ${c.name}`;
  const reason = document.getElementById('drawer-reason');
  reason.classList.toggle('hidden', c.status !== 'pending');
  reason.textContent = c.pending_reason_text || 'sem motivo registrado';
  document.getElementById('drawer-meta').textContent = [c.domain, c.platform, c.type === 'ecommerce' ? 'e-commerce' : 'leads'].filter(Boolean).join(' · ');
  const body = document.getElementById('drawer-body');
  body.innerHTML = '<p class="lbl">Carregando propriedades…</p>';
  document.getElementById('drawer-footer').innerHTML = footerHtml(c.status);
  document.getElementById('drawer-footer').querySelectorAll('button[data-act]').forEach(b => b.addEventListener('click', () => act(b.dataset.act, b)));
  cur = null;
  openDrawer('resolve-drawer');
  try {
    const cands = await api(`/api/clients/${slug}/candidates`);
    const mk = (source, current) => ({ source, prefix: 'rd', cands: cands[source], current: current || null, domain: c.domain,
      value: current || cands[source].auto_select || null, onChange: checkHistory });
    cur = { client: c, ga4: mk('ga4', c.ga4_property_id), gsc: mk('gsc', c.gsc_site) };
    body.innerHTML = `${pickerSectionHtml(cur.ga4, 1)}${pickerSectionHtml(cur.gsc, 2)}
      <label id="history-box" class="hidden rounded-lg bg-dark-warning-container border border-warning/25 px-md py-sm flex items-start gap-sm font-body text-body-sm text-dark-on-surface">
        <input type="checkbox" id="history-clear" checked class="mt-0.5 rounded"><span id="history-text"></span></label>
      <details class="rounded-lg border border-dark-outline-variant overflow-hidden group/dados">
        <summary class="px-lg py-md cursor-pointer flex items-center justify-between list-none hover:bg-dark-surface-container-high/40 transition-colors">
          <span class="font-title text-title-sm">Dados do cliente</span>
          <span class="flex items-center gap-xs lbl">Editar<span class="material-symbols-outlined text-[18px] group-open/dados:rotate-180 transition-transform" aria-hidden="true">expand_more</span></span>
        </summary>
        <div class="p-lg border-t border-dark-outline-variant grid grid-cols-1 sm:grid-cols-2 gap-md">${fieldsGridHtml('rd', c)}</div>
      </details>
      <section id="delete-box" class="hidden rounded-lg border border-warning/30 bg-dark-warning-container p-lg flex flex-col gap-sm"></section>`;
    bindFields('rd');
    bindPickerSearch(cur.ga4); bindPickerSearch(cur.gsc);
    renderPicker(cur.ga4); renderPicker(cur.gsc);
    checkHistory();
  } catch (e) {
    body.innerHTML = `<p class="font-body text-body-sm text-dark-warning-text">${esc(e.message)}</p>`;
  }
}

async function act(action, btn) {
  if (!cur) return;
  const c = cur.client;
  if (action === 'delete') { showDelete(); return; }
  const histBox = document.getElementById('history-box');
  const payload = { ...readFields('rd'), ga4_property_id: cur.ga4.value || null, gsc_site: cur.gsc.value || null,
    clear_history: histBox && !histBox.classList.contains('hidden') ? document.getElementById('history-clear').checked : true };
  const path = action === 'save' ? `/api/clients/${c.slug}` : `/api/clients/${c.slug}/${action}`;
  btn.disabled = true;
  try {
    const r = await api(path, { method: action === 'save' ? 'PUT' : 'POST', json: payload });
    let msg = `${ACT_LABEL[action]}: ${r.client.name} agora está ${r.client.status_label.toLowerCase()}`;
    if (r.reason_text) msg += ` (${r.reason_text})`;
    if (r.cleared && r.cleared.length) msg += `. Histórico antigo apagado: ${r.cleared.join(', ').toUpperCase()}`;
    if (r.job_log) msg += '. Coleta do histórico iniciada em segundo plano';
    toast(msg + '.', r.client.status === 'pending' && action === 'resolve' ? 'warn' : 'ok');
    closeDrawer('resolve-drawer');
    await Promise.all([loadClients(), loadJobs(), refreshShell()]);
  } catch (e) {
    toast(e.message, 'error');
  } finally { btn.disabled = false; }
}

async function showDelete() {
  const c = cur.client;
  const box = document.getElementById('delete-box');
  box.classList.remove('hidden');
  box.innerHTML = '<p class="lbl">Contando o histórico…</p>';
  box.scrollIntoView({ behavior: 'smooth', block: 'center' });
  let rows = 0;
  try { const d = await api(`/api/clients/${c.slug}`); rows = Object.values(d.row_counts).reduce((a, b) => a + b, 0); } catch (e) { /* segue */ }
  box.innerHTML = `
    <h3 class="font-title text-title-sm text-dark-warning-text flex items-center gap-xs"><span class="material-symbols-outlined text-[18px]" aria-hidden="true">warning</span>Excluir ${esc(c.name)}</h3>
    <p class="font-body text-body-sm text-dark-on-surface">Excluir apaga o cliente e <strong>todo o histórico coletado</strong> dele: <strong>${fmtInt(rows)} linhas</strong> de GSC e GA4. Não dá para desfazer. Para só pausar a coleta, use Inativar.</p>
    <label class="${LABEL}" for="del-confirm">Para confirmar, digite o identificador do cliente: <span class="mono text-dark-on-surface">${esc(c.slug)}</span></label>
    <div class="flex gap-sm"><input id="del-confirm" class="${INPUT}" autocomplete="off">
      <button type="button" id="del-go" disabled class="${BTN_DANGER} whitespace-nowrap disabled:opacity-50">Excluir definitivamente</button></div>`;
  const input = document.getElementById('del-confirm'), go = document.getElementById('del-go');
  input.addEventListener('input', () => { go.disabled = input.value !== c.slug; });
  input.focus();
  go.addEventListener('click', async () => {
    go.disabled = true;
    try {
      const r = await api(`/api/clients/${encodeURIComponent(c.slug)}?confirm=${encodeURIComponent(input.value)}`, { method: 'DELETE' });
      toast(`${c.name} excluído, com ${fmtInt(r.rows_deleted)} linhas de histórico.`);
      closeDrawer('resolve-drawer');
      await Promise.all([loadClients(), refreshShell()]);
    } catch (e) { toast(e.message, 'error'); go.disabled = false; }
  });
}

/* ------------------------------------------------------------------ novo cliente */
let fresh = null; // { ga4: picker, gsc: picker, domain }

async function loadNewCandidates() {
  const domain = document.getElementById('nc-domain').value.trim();
  const box = document.getElementById('new-props');
  if (!fresh) return;
  if (domain === fresh.domain && fresh.ga4) return;
  fresh.domain = domain;
  try {
    const cands = await api(`/api/candidates?domain=${encodeURIComponent(domain || '-')}`);
    const prev = { ga4: fresh.ga4?.value, gsc: fresh.gsc?.value };
    const mk = source => {
      const keep = prev[source] && cands[source].rows.some(r => r.key === prev[source]) ? prev[source] : null;
      return { source, prefix: 'nc', cands: cands[source], current: null, domain, value: keep || cands[source].auto_select || null };
    };
    fresh.ga4 = mk('ga4'); fresh.gsc = mk('gsc');
    box.innerHTML = pickerSectionHtml(fresh.ga4, 1) + pickerSectionHtml(fresh.gsc, 2);
    bindPickerSearch(fresh.ga4); bindPickerSearch(fresh.gsc);
    renderPicker(fresh.ga4); renderPicker(fresh.gsc);
  } catch (e) { box.innerHTML = `<p class="font-body text-body-sm text-dark-warning-text">${esc(e.message)}</p>`; }
}

function setupNew() {
  bindDrawer('new-client-drawer', ['close-new-drawer', 'cancel-new-drawer']);
  let timer = null;
  document.getElementById('btn-new-client').addEventListener('click', () => {
    fresh = { domain: null };
    document.getElementById('new-fields').innerHTML = fieldsGridHtml('nc', { type: 'ecommerce', conversion_event: 'purchase' });
    bindFields('nc');
    document.getElementById('new-props').innerHTML = '';
    document.getElementById('new-errors').classList.add('hidden');
    document.getElementById('nc-domain').addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(loadNewCandidates, 400); });
    openDrawer('new-client-drawer');
    loadNewCandidates();
    document.getElementById('nc-name').focus();
  });
  document.getElementById('save-new-drawer').addEventListener('click', async e => {
    const btn = e.currentTarget;
    const errBox = document.getElementById('new-errors');
    btn.disabled = true;
    try {
      const r = await api('/api/clients', { method: 'POST', json: {
        ...readFields('nc'), ga4_property_id: fresh.ga4?.value || null, gsc_site: fresh.gsc?.value || null } });
      closeDrawer('new-client-drawer');
      if (r.client.status === 'active') toast(`${r.client.name} cadastrado como ativo. Coleta do histórico iniciada em segundo plano; acompanhe em "Coletas em andamento".`);
      else toast(`${r.client.name} cadastrado como pendente: ${r.reason_text}. Resolva quando tiver as propriedades.`, 'warn');
      await Promise.all([loadClients(), loadJobs(), refreshShell()]);
    } catch (err) {
      errBox.textContent = err.message;
      errBox.classList.remove('hidden');
      errBox.scrollIntoView({ behavior: 'smooth', block: 'center' });
    } finally { btn.disabled = false; }
  });
}

/* ------------------------------------------------------------------ importar CSV */
function setupImport() {
  const file = document.getElementById('import-file');
  document.getElementById('btn-import').addEventListener('click', () => file.click());
  file.addEventListener('change', async () => {
    if (!file.files.length) return;
    const fd = new FormData();
    fd.append('file', file.files[0]);
    try {
      const r = await api('/api/clients/import', { method: 'POST', body: fd });
      toast(r.inserted ? `${r.inserted} cliente(s) novo(s) importado(s): ${r.clients.map(c => c.name).join(', ')}. Clientes já existentes não foram alterados.`
        : 'Nenhum cliente novo no arquivo (clientes já existentes nunca são alterados).', r.inserted ? 'ok' : 'warn');
      await Promise.all([loadClients(), refreshShell()]);
    } catch (e) { toast(e.message, 'error'); }
    file.value = '';
  });
}

/* ------------------------------------------------------------------ recarregar propriedades */
async function pollRefresh(started) {
  const box = document.getElementById('reload-progress');
  const r = await api('/api/properties/refresh');
  if (r.state === 'running') {
    box.classList.remove('hidden');
    document.getElementById('reload-pct').textContent = `${Math.round(r.progress * 100)}% · leva alguns minutos`;
    document.getElementById('reload-bar').style.width = `${Math.max(2, r.progress * 100)}%`;
    document.getElementById('reload-msg').textContent = r.message || '';
    setTimeout(() => pollRefresh(true), 2000);
    return;
  }
  box.classList.add('hidden');
  if (!started) return;
  if (r.state === 'ok') toast(`Propriedades recarregadas: ${r.result.ga4} GA4 e ${r.result.gsc} sites do Search Console.`);
  else if (r.state === 'error') toast(`Falha ao recarregar: ${r.error}`, 'error');
  await loadClients();
}

function setupRefresh() {
  document.getElementById('btn-reload-google').addEventListener('click', async () => {
    try {
      await api('/api/properties/refresh', { method: 'POST' });
      pollRefresh(true);
    } catch (e) { toast(e.message, 'error'); }
  });
  pollRefresh(false);
}

/* ------------------------------------------------------------------ coletas */
let jobsTimer = null;
async function loadJobs() {
  clearTimeout(jobsTimer);
  let r;
  try { r = await api('/api/jobs?limit=10'); } catch (e) { return; }
  const recent = r.jobs.filter(j => j.status === 'running' || Date.now() - new Date(j.updated).getTime() < 2 * 3600 * 1000);
  const wrap = document.getElementById('jobs-wrap');
  wrap.classList.toggle('hidden', !recent.length);
  document.getElementById('jobs-title').textContent = `Coletas em andamento (${r.running})`;
  const names = Object.fromEntries(clients.map(c => [c.slug, c.name]));
  document.getElementById('jobs-grid').innerHTML = recent.map(j => {
    const stage = [...j.tail].reverse().find(l => /^Etapa \d\/\d/.test(l));
    const kind = j.kind === 'backfill' ? 'histórico' : 'atualização';
    let right, bar;
    if (j.status === 'running') {
      right = `<span class="lbl tabular-nums">${stage ? esc(stage.slice(0, 9)) : 'iniciando'} · ${kind}</span>`;
      bar = '<div class="h-full w-2/5 bg-dark-on-surface rounded-full bar-indeterminate"></div>';
    } else if (j.status === 'ok') {
      right = `<span class="font-label text-label-sm text-dark-on-surface-variant">Concluída ${esc(fmtWhen(j.updated))}</span>`;
      bar = '<div class="h-full w-full bg-dark-on-surface-variant rounded-full"></div>';
    } else {
      right = `<span class="font-label text-label-sm text-dark-warning-text" data-tip="${esc(esc(j.errors.join(' | ')))}">Erro · ${esc(fmtWhen(j.updated))}</span>`;
      bar = '<div class="h-full w-1/2 bg-warning rounded-full"></div>';
    }
    return `<div class="rounded-lg bg-dark-surface-container-low border border-dark-outline-variant p-md" data-tip="${esc(esc(j.tail.slice(-4).join('\n')))}">
      <div class="flex items-center justify-between mb-xs gap-sm"><span class="font-title text-title-sm truncate">${esc(names[j.slug] || j.slug)}</span>${right}</div>
      <div class="w-full h-1.5 rounded-full bg-dark-surface-container-high overflow-hidden">${bar}</div>
      ${j.status === 'error' && j.errors.length ? `<p class="mt-xs mono text-[12px] text-dark-warning-text truncate">${esc(j.errors[0])}</p>` : ''}</div>`;
  }).join('');
  if (r.running) jobsTimer = setTimeout(loadJobs, 4000);
}

/* ------------------------------------------------------------------ ignoradas */
async function loadIgnored() {
  const r = await api('/api/properties/ignored');
  const wrap = document.getElementById('ignored-wrap');
  wrap.classList.toggle('hidden', !r.ignored.length);
  document.getElementById('ignored-title').textContent = `Propriedades ignoradas (${r.ignored.length})`;
  const list = document.getElementById('ignored-list');
  list.innerHTML = r.ignored.map(p => `<div class="py-sm flex items-center justify-between gap-md">
      <div class="min-w-0"><span class="font-title text-title-sm">${esc(p.name)}</span><span class="ml-sm tag">${p.source.toUpperCase()}</span><span class="ml-sm mono text-[12px] ${MUTED}">${esc(p.key)}</span></div>
      <button type="button" data-source="${p.source}" data-key="${esc(p.key)}" class="btn-ghost h-8 shrink-0">Restaurar</button></div>`).join('');
  list.querySelectorAll('button').forEach(b => b.addEventListener('click', async () => {
    try {
      await api('/api/properties/unignore', { method: 'POST', json: { source: b.dataset.source, key: b.dataset.key } });
      toast('Propriedade restaurada.');
      loadIgnored();
    } catch (e) { toast(e.message, 'error'); }
  }));
}

/* ------------------------------------------------------------------ início */
(async () => {
  await initShell();
  bindDrawer('resolve-drawer', ['close-resolve-drawer']);
  document.querySelectorAll('[data-status]').forEach(b => b.addEventListener('click', () => { filter = b.dataset.status; renderTable(); }));
  document.getElementById('search-table').addEventListener('input', renderTable);
  try {
    meta = await api('/api/meta');
    await loadClients();
    setupNew();
    setupImport();
    setupRefresh();
    loadJobs();
    loadIgnored();
    const open = qs.get('resolver');
    if (open) openClient(open);
    else if (qs.get('novo')) document.getElementById('btn-new-client').click();
  } catch (e) {
    toast(`Erro ao carregar a carteira: ${e.message}`, 'error');
  }
})();

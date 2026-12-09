// Anotações: linha do tempo por mês, contagem por tipo, criar, editar e remover.
// Os tipos se distinguem por ícone + texto (sem cor): cor fica reservada para alta/queda/alerta.
import { api, initShell, esc, fmtDate, noteIcon, openDrawer, closeDrawer, bindDrawer, toast, qs, isoDate, parseDate } from './core.js';

const MONTHS = ['Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho', 'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro'];
let notes = [];
let types = [];
let editing = null;
let confirmId = null;

const typeTag = t => `<span class="tag gap-1"><span class="material-symbols-outlined text-[14px]" aria-hidden="true">${noteIcon(t)}</span>${esc(t)}</span>`;

function noteRow(n) {
  const asking = confirmId === n.id;
  return `<li class="relative pl-xl pb-lg last:pb-0">
    <span class="absolute -left-[6px] top-6 w-2.5 h-2.5 rounded-full bg-dark-on-surface ring-4 ring-dark-surface-container" aria-hidden="true"></span>
    <div class="rounded-lg border border-dark-outline-variant bg-dark-surface-container-low hover:border-dark-outline transition-colors p-lg flex items-start justify-between gap-md">
      <div class="flex flex-col gap-sm min-w-0">
        <div class="flex flex-wrap items-center gap-sm">
          <span class="mono text-[12px] text-dark-on-surface-variant">${fmtDate(n.date)}</span>
          <a href="/cliente?c=${encodeURIComponent(n.slug)}" class="font-title text-title-sm hover:underline underline-offset-2">${esc(n.client)}</a>
          ${typeTag(n.type)}
        </div>
        <p class="font-body text-body-md text-dark-on-surface break-words">${esc(n.text)}</p>
        ${asking ? `<div class="flex flex-wrap items-center gap-sm rounded-lg bg-dark-warning-container border border-warning/25 px-md py-sm">
          <span class="font-body text-body-sm text-dark-on-surface flex-1">Remover esta anotação? Ela some dos gráficos do cliente.</span>
          <button type="button" data-cancel class="btn-ghost h-8">Cancelar</button>
          <button type="button" data-confirm="${n.id}" class="btn h-8 bg-dark-warning-container border border-warning/40 text-dark-warning-text hover:border-warning/70">Remover</button></div>` : ''}
      </div>
      <div class="flex items-center gap-xs shrink-0">
        <button type="button" data-edit="${n.id}" class="w-8 h-8 rounded-full flex items-center justify-center text-dark-on-surface-variant hover:text-dark-on-surface hover:bg-dark-surface-container-high" aria-label="Editar anotação" data-tip="Editar"><span class="material-symbols-outlined text-[16px]" aria-hidden="true">edit</span></button>
        <button type="button" data-del="${n.id}" class="w-8 h-8 rounded-full flex items-center justify-center text-dark-on-surface-variant hover:text-dark-warning-text hover:bg-dark-surface-container-high" aria-label="Remover anotação" data-tip="Remover"><span class="material-symbols-outlined text-[16px]" aria-hidden="true">delete</span></button>
      </div>
    </div>
  </li>`;
}

function render() {
  const fc = document.getElementById('filter-note-client').value;
  const ft = document.getElementById('filter-note-type').value;
  const list = notes.filter(n => (!fc || n.slug === fc) && (!ft || n.type === ft));
  document.getElementById('notes-count').textContent = `${list.length} ${list.length === 1 ? 'anotação' : 'anotações'}${list.length !== notes.length ? ` de ${notes.length}` : ''}`;
  const groups = new Map();
  for (const n of list) {
    const d = parseDate(n.date);
    const key = `${MONTHS[d.getMonth()]} ${d.getFullYear()}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(n);
  }
  const wrap = document.getElementById('timeline-wrap');
  wrap.innerHTML = [...groups.entries()].map(([month, items]) => `
    <div class="flex flex-col gap-md">
      <h2 class="flex items-baseline gap-sm"><span class="font-headline text-headline-md">${month}</span><span class="lbl-faint">${items.length} ${items.length === 1 ? 'anotação' : 'anotações'}</span></h2>
      <ol class="relative border-l border-dark-outline-variant ml-[5px] pl-0">${items.map(noteRow).join('')}</ol>
    </div>`).join('')
    || `<div class="py-2xl flex flex-col items-center gap-md text-center">
      <span class="w-12 h-12 rounded-full border border-dark-outline flex items-center justify-center text-dark-on-surface-variant"><span class="material-symbols-outlined text-[22px]" aria-hidden="true">sticky_note_2</span></span>
      <p class="font-title text-title-sm">${notes.length ? 'Nenhuma anotação neste filtro.' : 'Nenhuma anotação ainda'}</p>
      ${notes.length ? '' : '<p class="lbl max-w-md">Use "Nova anotação" para marcar migrações, trocas de tema, mudanças no GTM, publicações etc. Elas aparecem como marcadores nos gráficos do cliente.</p>'}
    </div>`;
  wrap.querySelectorAll('[data-edit]').forEach(b => b.addEventListener('click', () => openForm(notes.find(n => n.id === +b.dataset.edit))));
  wrap.querySelectorAll('[data-del]').forEach(b => b.addEventListener('click', () => { confirmId = +b.dataset.del; render(); }));
  wrap.querySelectorAll('[data-cancel]').forEach(b => b.addEventListener('click', () => { confirmId = null; render(); }));
  wrap.querySelectorAll('[data-confirm]').forEach(b => b.addEventListener('click', () => remove(notes.find(n => n.id === +b.dataset.confirm))));
  renderByType();
}

function renderByType() {
  const counts = Object.fromEntries(types.map(t => [t, 0]));
  for (const n of notes) counts[n.type] = (counts[n.type] || 0) + 1;
  const ft = document.getElementById('filter-note-type').value;
  document.getElementById('by-type').innerHTML = Object.entries(counts).map(([t, c]) => `<li>
    <button type="button" data-type="${esc(t)}" class="w-full flex items-center justify-between gap-md py-sm border-b border-dark-outline-variant last:border-0 text-left ${ft === t ? 'text-dark-on-surface' : 'text-dark-on-surface-variant'} hover:text-dark-on-surface">
      <span class="flex items-center gap-sm font-body text-body-sm"><span class="material-symbols-outlined text-[16px]" aria-hidden="true">${noteIcon(t)}</span>${esc(t)}</span>
      <span class="mono text-[12px]">${c}</span></button></li>`).join('');
  document.querySelectorAll('#by-type [data-type]').forEach(b => b.addEventListener('click', () => {
    const sel = document.getElementById('filter-note-type');
    sel.value = sel.value === b.dataset.type ? '' : b.dataset.type;
    render();
  }));
}

function paintTypeGrid(value) {
  document.getElementById('nf-type').value = value;
  document.querySelectorAll('#nf-type-grid [data-t]').forEach(b => {
    const on = b.dataset.t === value;
    b.setAttribute('aria-checked', String(on));
    b.className = `flex items-center gap-sm h-10 px-md rounded-lg border font-body text-body-sm text-left transition-colors ${on ? 'border-primary bg-dark-surface-container-high text-dark-on-surface' : 'border-dark-outline-variant text-dark-on-surface-variant hover:border-dark-outline hover:text-dark-on-surface'}`;
  });
}

function openForm(n) {
  editing = n || null;
  document.getElementById('nf-title').textContent = n ? 'Editar anotação' : 'Nova anotação';
  const fc = document.getElementById('filter-note-client').value;
  document.getElementById('nf-client').value = n ? n.slug : (fc || document.getElementById('nf-client').options[0]?.value || '');
  document.getElementById('nf-date').value = n ? n.date : isoDate(new Date());
  paintTypeGrid(n ? n.type : types[0]);
  document.getElementById('nf-text').value = n ? n.text : '';
  openDrawer('note-form-drawer');
  document.getElementById('nf-text').focus();
}

async function remove(n) {
  if (!n) return;
  try {
    await api(`/api/annotations/${n.id}`, { method: 'DELETE' });
    confirmId = null;
    toast('Anotação removida.');
    await load();
  } catch (e) { toast(e.message, 'error'); }
}

async function load() {
  const r = await api('/api/annotations');
  notes = r.annotations;
  render();
}

(async () => {
  await initShell();
  bindDrawer('note-form-drawer', ['close-nf', 'cancel-nf']);
  try {
    const [cl, meta] = await Promise.all([api('/api/clients'), api('/api/meta')]);
    const clients = cl.clients;
    const opts = clients.map(c => `<option value="${esc(c.slug)}">${esc(c.name)}${c.status !== 'active' ? ` (${c.status_label.toLowerCase()})` : ''}</option>`).join('');
    document.getElementById('nf-client').innerHTML = opts;
    const fClient = document.getElementById('filter-note-client');
    fClient.innerHTML = '<option value="">Todos os clientes</option>' + opts;
    if (qs.get('c')) fClient.value = qs.get('c');
    types = meta.annotation_types;
    document.getElementById('filter-note-type').innerHTML = '<option value="">Todos os tipos</option>' + types.map(t => `<option value="${esc(t)}">${esc(t)}</option>`).join('');
    document.getElementById('nf-type-grid').innerHTML = types.map(t => `<button type="button" role="radio" data-t="${esc(t)}"><span class="material-symbols-outlined text-[16px] shrink-0" aria-hidden="true">${noteIcon(t)}</span><span class="truncate">${esc(t)}</span></button>`).join('');
    document.querySelectorAll('#nf-type-grid [data-t]').forEach(b => b.addEventListener('click', () => paintTypeGrid(b.dataset.t)));
    ['filter-note-client', 'filter-note-type'].forEach(id => document.getElementById(id).addEventListener('change', render));
    document.getElementById('btn-new-note').addEventListener('click', () => openForm(null));
    document.getElementById('save-nf').addEventListener('click', async () => {
      const body = { client: document.getElementById('nf-client').value, date: document.getElementById('nf-date').value,
        type: document.getElementById('nf-type').value, text: document.getElementById('nf-text').value };
      if (!body.text.trim()) { toast('Escreva o texto da anotação.', 'warn'); return; }
      try {
        if (editing) await api(`/api/annotations/${editing.id}`, { method: 'PUT', json: body });
        else await api('/api/annotations', { method: 'POST', json: body });
        toast(editing ? 'Anotação atualizada.' : 'Anotação salva.');
        closeDrawer('note-form-drawer');
        await load();
      } catch (e) { toast(e.message, 'error'); }
    });
    await load();
  } catch (e) { toast(`Erro ao carregar as anotações: ${e.message}`, 'error'); }
})();

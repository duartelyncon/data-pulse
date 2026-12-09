// Só para teste visual (break-ui). Ativo apenas com ?data=real|pior|vazio|um na URL; sem o parâmetro,
// nada aqui roda. Troca os dados na entrada (respostas da API), nunca o HTML/CSS, e não grava nada.
//   pior  = os 25 clientes reais na grade (pendentes viram cards sem dados) + casos extremos
//   vazio = carteira sem clientes ativos e sem alertas
//   um    = um único cliente (contagens no singular)
export const DEV_MODE = new URLSearchParams(location.search).get('data');
const MODES = [['real', 'Dados reais'], ['pior', 'Pior caso'], ['vazio', 'Vazio'], ['um', 'Um']];

const zeros = n => Array.from({ length: n }, () => 0);
const ramp = (n, a, b) => Array.from({ length: n }, (_, i) => Math.round(a + (b - a) * i / (n - 1)));

function worstOverview(ov, allClients) {
  const rows = ov.clients.map(r => JSON.parse(JSON.stringify(r)));
  const L = rows.length;
  // 1) nome longo plausível (coluna aceita 200) + domínio longo + plataforma longa
  if (L > 0) Object.assign(rows[0], { name: 'Empório Horizonte — Ferragens, Tintas e Utilidades Domésticas', domain: 'emporiohorizonte-ferragens-e-utilidades.example', platform: 'LINX Commerce (Microvix)' });
  // 2) queda de −100%: coleta zerada na semana
  if (L > 1) {
    const r = rows[1];
    r.metrics.gsc_clicks = { current: 0, d_prev: -100, d_base: -100 };
    r.metrics.ga4_sessions = { current: 0, d_prev: -100, d_base: -100 };
    if (r.metrics.ga4_transactions) r.metrics.ga4_transactions = { current: 0, d_base: -100 };
    if (r.metrics.ga4_revenue) r.metrics.ga4_revenue = { current: 0, d_base: -100 };
    r.spark_clicks = [...ramp(21, 180, 160), ...zeros(7)];
    r.spark_sessions = [...ramp(21, 240, 230), ...zeros(7)];
    Object.assign(r, { severity: 'critical', worst_delta: -100, best_delta: -100 });
  }
  // 3) sem GSC
  if (L > 2) { delete rows[2].metrics.gsc_clicks; rows[2].spark_clicks = []; }
  // 4) números enormes e alta de +1.250%
  if (L > 3) {
    const r = rows[3];
    r.metrics.gsc_clicks = { current: 1284310, d_base: 1250 };
    r.metrics.ga4_sessions = { current: 2093117, d_base: 987.4 };
    r.metrics.ga4_transactions = { current: 48211, d_base: 12 };
    r.metrics.ga4_revenue = { current: 12345678.9, d_base: 30 };
    Object.assign(r, { severity: 'positive', best_delta: 1250 });
  }
  // 5) coleta com falha e motivo longo
  if (L > 4) rows[4].health = { state: 'failed', reasons: ['Coleta GA4 falhou: 403 PERMISSION_DENIED — a conta de serviço perdeu acesso à propriedade 464196287 em 29/11/2026'] };
  // 6) sem GA4 (só GSC)
  if (L > 5) { delete rows[5].metrics.ga4_sessions; rows[5].spark_sessions = []; delete rows[5].metrics.ga4_transactions; delete rows[5].metrics.ga4_revenue; }
  // 7) valor exatamente 0% e 1 transação
  if (L > 6) { rows[6].metrics.gsc_clicks.d_base = 0; rows[6].metrics.ga4_transactions = { current: 1, d_base: null }; }
  // pendentes reais entram como cards sem dados; o cliente de leads com leads
  for (const c of allClients.filter(c => c.status === 'pending')) {
    const leads = c.type === 'leads';
    rows.push({ slug: c.slug, name: c.name, domain: c.domain, platform: c.platform, type: c.type, severity: 'low_volume',
      severity_label: 'Volume baixo', signal: 'Sem dados', worst_delta: null, best_delta: null,
      health: { state: 'ok', reasons: [] }, spark_clicks: [], spark_sessions: leads ? ramp(28, 40, 25) : [],
      metrics: leads ? { ga4_sessions: { current: 812, d_base: -18.2 }, ga4_key_events: { current: 37, d_base: -28.8 } } : {} });
  }
  return { ...ov, clients: rows, active: rows.length };
}

export function applyFixture(path, data, ctx) {
  if (!DEV_MODE || DEV_MODE === 'real') return data;
  const d = JSON.parse(JSON.stringify(data));
  if (path.startsWith('/api/overview')) {
    if (DEV_MODE === 'vazio') return { ...d, clients: [], active: 0 };
    if (DEV_MODE === 'um') return { ...d, clients: d.clients.slice(0, 1), active: 1 };
    return worstOverview(d, ctx.clients || []);
  }
  if (path.startsWith('/api/alerts')) {
    if (DEV_MODE === 'vazio') return { ...d, alerts: [] };
    if (DEV_MODE === 'um') return { ...d, alerts: d.alerts.slice(0, 1) };
    const ov = ctx.overview;
    const r = ov && ov.clients[1];
    if (r) d.alerts.unshift({ id: 999999, slug: r.slug, client: r.name, type: 'performance_drop', type_label: 'Queda de desempenho',
      group: 'performance', metric: 'gsc_clicks', metric_label: 'Cliques GSC', severity: 'critical', status: 'open', review: 'new',
      date: '2026-11-27', change_pct: -100, first_seen: new Date().toISOString(),
      text: `Cliques GSC caíram 100% na semana 21/11/2026 a 27/11/2026 (0 vs média de 172 nas 4 semanas anteriores); sessões orgânicas também zeraram.` });
    return d;
  }
  if (path.startsWith('/api/portfolio')) {
    const t = d.totals;
    if (DEV_MODE === 'vazio') {
      for (const k of Object.keys(t.metrics)) t.metrics[k] = { current: 0, previous: null, d_pct: null, spark: [], clients: 0 };
      return { ...d, trend: { ...d.trend, gsc: [], ga4: [] }, movers: { ...d.movers, gains: [], losses: [] },
        status_counts: { up: 0, stable: 0, down: 0 }, monitored: 0, open_alerts: 0 };
    }
    if (DEV_MODE === 'um') {
      for (const k of Object.keys(t.metrics)) if (t.metrics[k].clients) t.metrics[k].clients = 1;
      return { ...d, movers: { ...d.movers, gains: d.movers.gains.slice(0, 1), losses: [] },
        status_counts: { up: 0, stable: 1, down: 0 }, monitored: 1, open_alerts: 1 };
    }
    t.metrics.ga4_leads = { current: 37, previous: 52, d_pct: -28.8, spark: ramp(28, 2, 1), clients: 1, current_all: 37 };
    const r = ctx.overview && ctx.overview.clients[1];
    const long = ctx.overview && ctx.overview.clients[0];
    d.movers.losses = [{ slug: r?.slug, name: r?.name, delta: -100, current: 0, reference: 172 },
      { slug: long?.slug, name: long?.name, delta: -42.7, current: 412, reference: 719 }, ...d.movers.losses].slice(0, 3);
    d.movers.gains = [{ slug: 'x', name: ctx.overview?.clients[3]?.name, delta: 1250, current: 1284310, reference: 95134 }, ...d.movers.gains].slice(0, 3);
    d.status_counts = { up: 6, stable: 3, down: 4 };
    return d;
  }
  if (path.startsWith('/api/insights/overview') && DEV_MODE === 'vazio') return { insights: [] };
  return d;
}

export function mountDevToggle() {
  if (!DEV_MODE) return;
  const bar = document.createElement('div');
  bar.setAttribute('style', 'position:fixed;left:50%;bottom:16px;transform:translateX(-50%);z-index:60;display:flex;gap:2px;padding:3px;border-radius:999px;background:#3f3f46;font:12px system-ui,sans-serif');
  bar.innerHTML = MODES.map(([k, l]) => `<a href="?data=${k}" style="padding:6px 12px;border-radius:999px;text-decoration:none;${k === DEV_MODE ? 'background:#fff;color:#111' : 'color:#e4e4e7'}">${l}</a>`).join('');
  document.body.appendChild(bar);
}

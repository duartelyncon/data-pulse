// Gráficos com ECharts (local em /static/vendor), nas cores do design, com tooltip e
// marcadores verticais de anotação. Curva leve e monotônica: não inventa picos nem vales entre os dias.
import { fmtDate, fmtInt, fmtDec, esc, parseDate } from './core.js';

const charts = new Set();

function palette() {
  // eixos cinza, grade tracejada leve, balão preto
  return {
    axis: '#636360',
    grid: 'rgba(17,17,17,0.08)',
    base: 'rgba(17,17,17,0.16)',
    ttBg: '#121212',
    ttBorder: '#121212',
    ttText: '#f6f6f4',
    ttMuted: '#a9a9a5',
    noteLine: 'rgba(17,17,17,0.45)',
    noteBg: '#121212',
    noteText: '#f6f6f4',
    dotBorder: '#ffffff',
  };
}

/** Hachura diagonal para a área sob a linha. */
let _hatch = null;
function hatch() {
  if (_hatch) return _hatch;
  const c = document.createElement('canvas');
  c.width = c.height = 8;
  const g = c.getContext('2d');
  g.strokeStyle = 'rgba(17,17,17,0.13)';
  g.lineWidth = 1.2;
  g.beginPath(); g.moveTo(-2, 10); g.lineTo(10, -2); g.moveTo(-2, 2); g.lineTo(2, -2); g.moveTo(6, 10); g.lineTo(10, 6); g.stroke();
  _hatch = { image: c, repeat: 'repeat' };
  return _hatch;
}

const hexA = (hex, a) => {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`;
};

function sameBucket(noteDate, pointDate, grain) {
  const n = parseDate(noteDate), p = parseDate(pointDate);
  if (grain === 'month') return n.getFullYear() === p.getFullYear() && n.getMonth() === p.getMonth();
  if (grain === 'week') return n >= p && n < new Date(p.getTime() + 7 * 86400000);
  return n.getTime() === p.getTime();
}

/**
 * Gráfico de linhas/área sobre eixo de datas.
 * cfg: { series: [{ name, color, data: [[isoDate, valor], ...], area, yAxis, fmt, dashed }],
 *        annotations: [{ date, type, text }], grain, yAxes: [{ fmt, inverse, min }], height }
 */
export function lineChart(el, cfg) {
  if (!el) return null;
  if (el._chart) { el._chart.dispose(); charts.delete(el._chart); }
  const p = palette();
  const chart = window.echarts.init(el, null, { renderer: 'canvas' });
  el._chart = chart;
  el._cfg = cfg;
  charts.add(chart);
  const grain = cfg.grain || 'day';
  const notes = cfg.annotations || [];
  const yAxes = cfg.yAxes || [{}];
  const fmtOf = s => s.fmt || (yAxes[s.yAxis || 0] || {}).fmt || (v => fmtInt(v));

  const series = cfg.series.map((s, i) => ({
    name: s.name, type: 'line', data: s.data, yAxisIndex: s.yAxis || 0,
    // curva leve e monotônica: não cria picos nem vales que não existem
    showSymbol: false, symbolSize: 9, smooth: 0.25, smoothMonotone: 'x',
    lineStyle: { width: s.dashed ? 1.4 : 1.6, color: s.color, type: s.dashed ? [4, 4] : 'solid' },
    // ponto do dia sob o mouse: miolo branco com aro na cor da série
    itemStyle: { color: '#ffffff', borderColor: s.color, borderWidth: 2.5 },
    emphasis: { focus: 'none', lineStyle: { width: s.dashed ? 1.4 : 2 } },
    endLabel: s.endLabel ? { show: true, formatter: () => s.endLabel, color: s.color, fontWeight: 600, fontSize: 11, fontFamily: 'Urbanist', distance: 6 } : undefined,
    areaStyle: s.area ? { color: hatch(), opacity: 1 } : undefined,
    markLine: i === 0 && notes.length ? {
      symbol: ['none', 'none'], silent: false,
      lineStyle: { color: p.noteLine, width: 1.2, type: [4, 3] },
      label: {
        show: true, position: 'end', align: 'left', offset: [4, 18], rotate: 0, color: p.noteText, fontSize: 10, fontFamily: 'Urbanist',
        backgroundColor: p.noteBg, borderColor: '#121212', borderWidth: 1, borderRadius: 999, padding: [3, 8],
        formatter: prm => {
          const n = prm.data.note;
          const t = n.text.length > 34 ? n.text.slice(0, 33) + '…' : n.text;
          return `${fmtDate(n.date, false)} · ${t}`;
        },
      },
      emphasis: { lineStyle: { width: 2 } },
      tooltip: {
        formatter: prm => {
          const n = prm.data.note;
          return `<div style="font-weight:600">${fmtDate(n.date)} · ${esc(n.type)}</div><div style="max-width:280px;white-space:normal">${esc(n.text)}</div>`;
        },
      },
      data: notes.map(n => ({ xAxis: n.date, note: n })),
    } : undefined,
  }));

  chart.setOption({
    animationDuration: 600,
    textStyle: { fontFamily: 'Urbanist' },
    grid: { left: 8, right: cfg.series.some(s => s.endLabel) ? 52 : (yAxes.length > 1 ? 8 : 16), top: 30, bottom: 8, containLabel: true },
    tooltip: {
      trigger: 'axis', backgroundColor: p.ttBg, borderColor: p.ttBorder, borderWidth: 0, padding: [10, 12],
      textStyle: { color: p.ttText, fontSize: 12, fontFamily: 'Urbanist' }, extraCssText: 'border-radius:12px;box-shadow:0 24px 60px -18px rgba(20,40,56,.34),0 2px 6px rgba(20,40,56,.08)',
      axisPointer: { type: 'line', lineStyle: { color: 'rgba(17,17,17,0.35)', type: [3, 3], width: 1 } },
      formatter: params => {
        if (!params.length) return '';
        const d = params[0].value[0];
        const label = grain === 'month' ? fmtDate(d).slice(3) : grain === 'week' ? `Semana de ${fmtDate(d)}` : fmtDate(d);
        let html = `<div style="font-size:11px;color:${p.ttMuted};margin-bottom:4px">${label}</div>`;
        for (const prm of params) {
          const s = cfg.series[prm.seriesIndex];
          html += `<div style="display:flex;align-items:center;gap:8px;color:${p.ttMuted}"><span style="width:8px;height:8px;border-radius:9999px;background:${s.color}"></span>${esc(s.name)}: <strong style="color:${p.ttText}">${fmtOf(s)(prm.value[1])}</strong></div>`;
        }
        const here = notes.filter(n => sameBucket(n.date, d, grain));
        for (const n of here) {
          html += `<div style="margin-top:6px;padding-top:6px;border-top:1px solid ${p.ttBorder};max-width:280px;white-space:normal;color:${p.noteText}">◆ ${fmtDate(n.date)} · ${esc(n.type)}: ${esc(n.text)}</div>`;
        }
        return html;
      },
    },
    xAxis: {
      type: 'time', boundaryGap: false,
      axisLine: { lineStyle: { color: p.base } }, axisTick: { show: false },
      // datas em pílulas
      axisLabel: { color: '#4f4f4c', fontSize: 11, hideOverlap: true, margin: 12, backgroundColor: 'rgba(17,17,17,0.05)',
        borderColor: 'rgba(17,17,17,0)', borderWidth: 0, borderRadius: 999, padding: [3, 8],
        formatter: v => { const d = new Date(v); return grain === 'month' ? `${String(d.getMonth() + 1).padStart(2, '0')}/${String(d.getFullYear()).slice(2)}` : `${String(d.getDate()).padStart(2, '0')}/${String(d.getMonth() + 1).padStart(2, '0')}`; } },
      splitLine: { show: false },
    },
    yAxis: yAxes.map((y, i) => ({
      type: 'value', position: i === 0 ? 'left' : 'right', inverse: !!y.inverse, min: y.min, scale: !!y.scale,
      axisLabel: { color: p.axis, fontSize: 11, formatter: v => (y.axisFmt || compactAxis)(v) },
      splitLine: { show: i === 0, lineStyle: { color: 'rgba(17,17,17,0.14)', type: [4, 4] } },
      axisLine: { show: false }, axisTick: { show: false },
    })),
    series,
  });
  return chart;
}

export function compactAxis(v) {
  const a = Math.abs(v);
  if (a >= 1e6) return fmtDec(v / 1e6, a % 1e6 ? 1 : 0) + ' mi';
  if (a >= 1e3) return fmtDec(v / 1e3, a % 1e3 ? 1 : 0) + ' mil';
  return fmtInt(v);
}

window.addEventListener('resize', () => charts.forEach(c => c.resize()));

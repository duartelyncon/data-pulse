"""Gera e mantém os alertas (tabela alerts). Só clientes ativos.

    python src/alerts.py            # avalia todos os clientes ativos e sincroniza a tabela
    python src/alerts.py --dry-run  # só mostra o que seria aberto/atualizado/encerrado

Ciclo de vida, identificado por (cliente, tipo, métrica):
- condição nova           -> abre um alerta (status open, review new)
- condição continua       -> atualiza o MESMO alerta (valores, severidade, last_seen); se a
                             severidade piorar, a revisão volta para "new"
- condição deixou de valer -> encerra (status closed, closed_at)
Alertas abertos de clientes que deixaram de ser ativos também são encerrados.

Tipos:
- performance_drop / performance_gain: semana atual x semana anterior e x média das 4 semanas
  (mesmos dias da semana), pelas mesmas regras do semáforo (metrics.signals)
- tracking_zero_transactions, tracking_conversion_drop, tracking_ga4_missing_day,
  tracking_gsc_stale, tracking_unassigned: saúde do tracking (limites em config.yaml > tracking)
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone

import pandas as pd
from sqlalchemy import select, text, update

import db
import metrics
from config import settings

ALERT_TYPES = {
    "performance_drop": "Queda de desempenho",
    "performance_gain": "Destaque positivo",
    "tracking_zero_transactions": "Tracking: zero transações",
    "tracking_conversion_drop": "Tracking: conversões caindo mais que sessões",
    "tracking_ga4_missing_day": "Tracking: dia sem dados no GA4",
    "tracking_gsc_stale": "Tracking: GSC sem dados novos",
    "tracking_unassigned": "Tracking: sessões sem origem (Unassigned)",
}
SEVERITY_ORDER = {"critical": 0, "attention": 1, "positive": 2}
SEVERITY_LABEL = {"critical": "🔴 Crítico ▼▼", "attention": "🟠 Atenção ▼", "positive": "🔵 Alta ▲"}


def tcfg() -> dict:
    return settings().get("tracking", {})


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _fmt(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _num(v: float) -> str:
    return f"{v:,.0f}".replace(",", ".")


def _dec(v: float) -> str:
    return f"{v:.1f}".replace(".", ",")


def _pct(v: float) -> str:
    return f"{v:+.1f}%".replace(".", ",")


# ---------------------------------------------------------------- desempenho
def performance_alerts(overview: pd.DataFrame, ends: dict, clients: dict) -> list[dict]:
    out = []
    for _, row in overview.iterrows():
        client = clients[row["_client_id"]]
        by_metric: dict[str, list[dict]] = {}
        for s in metrics.signals(row["_changes"]):
            by_metric.setdefault(s["metric"], []).append(s)
        for metric, sigs in by_metric.items():
            end = ends["gsc"] if metric.startswith("gsc_") else ends["ga4"]
            worst = min(sigs, key=lambda x: x["delta"])
            best = max(sigs, key=lambda x: x["delta"])
            sev_w, sev_b = metrics.classify(worst["delta"]), metrics.classify(best["delta"])
            parts = "; ".join(f"{s['label']}: {_num(s['current'])} x {_num(s['reference'])} ({_pct(s['delta'])})"
                              for s in sigs)
            name = metrics.METRIC_LABELS[metric]
            w = metrics.windows(end)
            period = f"semana {_fmt(w['cur'][0])} a {_fmt(w['cur'][1])}"
            if sev_w in ("critical", "attention"):
                out.append({"client_id": client["id"], "type": "performance_drop", "metric": metric,
                            "severity": sev_w, "date": end, "current_value": worst["current"],
                            "reference_value": worst["reference"], "change_pct": worst["delta"],
                            "text": f"{name} em queda na {period}. {parts}.", "command": None})
            elif sev_b == "positive":
                out.append({"client_id": client["id"], "type": "performance_gain", "metric": metric,
                            "severity": "positive", "date": end, "current_value": best["current"],
                            "reference_value": best["reference"], "change_pct": best["delta"],
                            "text": f"{name} em alta na {period}. {parts}.", "command": None})
    return out


# ---------------------------------------------------------------- saúde do tracking
def _ga4_all_channels(ids: list[int], start: date, end: date) -> pd.DataFrame:
    if not ids:
        return pd.DataFrame(columns=["client_id", "date", "sessions", "transactions", "key_events", "unassigned"])
    return metrics._read(
        f"select client_id, date, sum(sessions) sessions, sum(transactions) transactions, "
        f"sum(key_events) key_events, "
        f"sum(case when channel_group = 'Unassigned' then sessions else 0 end) unassigned from ga4_daily where client_id in ({','.join(map(str, ids))}) "
        f"and date between :s and :e group by client_id, date", s=start, e=end)


def tracking_alerts(clients: list[dict], ends: dict, today: date | None = None) -> list[dict]:
    cfg = tcfg()
    today = today or date.today()
    out = []
    ga4_clients = [c for c in clients if c["ga4_property_id"]]
    end = ends["ga4"]
    if end and ga4_clients:
        data = _ga4_all_channels([c["id"] for c in ga4_clients], end - timedelta(days=41), end)
        firsts = metrics._read("select client_id, min(date) date from ga4_daily group by client_id")
        first = dict(zip(firsts.client_id, firsts.date))
        w = metrics.windows(end)
        for c in ga4_clients:
            d = data[data.client_id == c["id"]].set_index("date")
            ecommerce = c["type"] == "ecommerce"
            conv_col, conv_name = ("transactions", "transações") if ecommerce else ("key_events", "key events")
            base = d[(d.index >= w["base"][0]) & (d.index <= w["base"][1])]
            cur = d[(d.index >= w["cur"][0]) & (d.index <= w["cur"][1])]

            # (c) dia sem nenhum dado de GA4
            lookback = int(cfg.get("ga4_missing_lookback_days", 14))
            start_c = end - timedelta(days=lookback - 1)
            if first.get(c["id"]):
                start_c = max(start_c, first[c["id"]])
            missing = [day for day in (start_c + timedelta(days=i) for i in range((end - start_c).days + 1))
                       if day not in d.index]
            if missing:
                out.append({"client_id": c["id"], "type": "tracking_ga4_missing_day", "metric": "ga4_days",
                            "severity": "critical", "date": end, "current_value": len(missing),
                            "reference_value": 0, "change_pct": None, "command": None,
                            "text": f"{len(missing)} dia(s) sem nenhum dado no GA4 nos últimos {lookback} dias: "
                                    f"{', '.join(_fmt(x) for x in missing[:10])} (período {_fmt(start_c)} a {_fmt(end)})."})

            # (a) zero transações com sessões normais (e-commerce)
            if ecommerce and len(base) >= 20:
                median_sessions = float(base["sessions"].median())
                mean_tx = float(base["transactions"].sum()) / 28
                if mean_tx >= float(cfg.get("min_daily_transactions_baseline", 1)):
                    run = []
                    day = end
                    while day in d.index and d.loc[day, "transactions"] == 0 and \
                            d.loc[day, "sessions"] >= float(cfg.get("normal_sessions_ratio", 0.5)) * median_sessions:
                        run.append(day)
                        day -= timedelta(days=1)
                    if len(run) >= int(cfg.get("zero_transactions_min_days", 2)):
                        sess = float(d.loc[run, "sessions"].mean())
                        out.append({"client_id": c["id"], "type": "tracking_zero_transactions",
                                    "metric": "transactions", "severity": "critical", "date": end,
                                    "current_value": 0, "reference_value": round(mean_tx * len(run), 1),
                                    "change_pct": -100.0, "command": None,
                                    "text": f"{len(run)} dia(s) seguidos sem transações ({_fmt(run[-1])} a {_fmt(run[0])}) "
                                            f"com sessões normais ({_num(sess)}/dia; mediana de referência "
                                            f"{_num(median_sessions)}/dia). Na referência a média era "
                                            f"{_dec(mean_tx)} transações/dia ({_fmt(w['base'][0])} a {_fmt(w['base'][1])})."})

            # (b) conversões caindo muito mais que as sessões
            if len(base) >= 20 and len(cur) >= 7:
                s_base, s_cur = float(base["sessions"].sum()) / 4, float(cur["sessions"].sum())
                t_base, t_cur = float(base[conv_col].sum()) / 4, float(cur[conv_col].sum())
                if t_base >= float(cfg.get("conversion_min_weekly", 20)) and s_base > 0:
                    ds, dt = metrics.pct(s_cur, s_base), metrics.pct(t_cur, t_base)
                    if dt <= -float(cfg.get("conversion_drop_pct", 50)) and (dt - ds) <= -float(cfg.get("conversion_gap_pct", 40)):
                        out.append({"client_id": c["id"], "type": "tracking_conversion_drop", "metric": conv_col,
                                    "severity": "critical" if dt <= -70 else "attention", "date": end,
                                    "current_value": t_cur, "reference_value": t_base, "change_pct": dt,
                                    "command": None,
                                    "text": f"{conv_name.capitalize()} {_pct(dt)} enquanto as sessões variaram {_pct(ds)} "
                                            f"(semana {_fmt(w['cur'][0])} a {_fmt(w['cur'][1])} x média das 4 semanas, "
                                            f"todos os canais): {_num(t_cur)} x {_num(t_base)} {conv_name}; "
                                            f"{_num(s_cur)} x {_num(s_base)} sessões."})

            # (e) participação de sessões "Unassigned" (atribuição perdida)
            min_s = float(cfg.get("unassigned_min_weekly_sessions", 200))
            if len(cur) >= 7 and float(cur["sessions"].sum()) >= min_s:
                share = float(cur["unassigned"].sum()) / float(cur["sessions"].sum()) * 100
                base_total = float(base["sessions"].sum())
                base_share = float(base["unassigned"].sum()) / base_total * 100 if len(base) >= 20 and base_total else None
                jump = share - base_share if base_share is not None else None
                limit_pct = float(cfg.get("unassigned_max_pct", 10))
                jump_pp = float(cfg.get("unassigned_jump_pp", 10))
                over, jumped = share >= limit_pct, jump is not None and jump > jump_pp
                if over or jumped:
                    why = []
                    if over:
                        why.append(f"acima do limite de {limit_pct:.0f}%")
                    if jumped:
                        why.append(f"salto de {_dec(jump)} p.p. contra a média das 4 semanas (limite {jump_pp:.0f} p.p.)")
                    out.append({"client_id": c["id"], "type": "tracking_unassigned", "metric": "unassigned_share",
                                "severity": "critical" if share >= float(cfg.get("unassigned_critical_pct", 25)) or
                                (jump is not None and jump > 2 * jump_pp) else "attention",
                                "date": end, "current_value": round(share, 1),
                                "reference_value": round(base_share, 1) if base_share is not None else None,
                                "change_pct": round(jump, 1) if jump is not None else None, "command": None,
                                "text": (f"Sessões \"Unassigned\" em {_dec(share)}% do total na semana {_fmt(w['cur'][0])} a "
                                         f"{_fmt(w['cur'][1])} ({_num(float(cur['unassigned'].sum()))} de "
                                         f"{_num(float(cur['sessions'].sum()))} sessões)"
                                         + (f"; média das 4 semanas anteriores ({_fmt(w['base'][0])} a "
                                            f"{_fmt(w['base'][1])}): {_dec(base_share)}%" if base_share is not None else "")
                                         + f". {'; '.join(why).capitalize()}.")})

    # (d) GSC sem dados novos
    lag = int(settings().get("collection", {}).get("gsc_lag_days", 3))
    limit = today - timedelta(days=lag + int(cfg.get("gsc_stale_extra_days", 1)))
    for c in clients:
        if not c["gsc_site"]:
            continue
        last = metrics._as_date(metrics._scalar("select max(date) from gsc_daily where client_id = :c", c=c["id"]))
        if last is None or last < limit:
            days = (today - last).days if last else None
            out.append({"client_id": c["id"], "type": "tracking_gsc_stale", "metric": "gsc_days",
                        "severity": "attention", "date": today, "current_value": days, "reference_value": lag,
                        "change_pct": None, "command": None,
                        "text": (f"Search Console ({c['gsc_site']}) sem dados novos desde {_fmt(last)}: "
                                 f"{days} dias até {_fmt(today)}, para um atraso normal de {lag} dias."
                                 if last else f"Search Console sem nenhum dado para {c['gsc_site']}.")})
    return out


# ---------------------------------------------------------------- sincronização
def sync(found: list[dict], dry_run: bool = False) -> dict:
    """Abre, atualiza e encerra alertas. Retorna contagens."""
    engine = db.get_engine()
    with engine.connect() as conn:
        open_rows = [dict(r._mapping) for r in conn.execute(select(db.alerts).where(db.alerts.c.status == "open"))]
    current = {(r["client_id"], r["type"], r["metric"]): r for r in open_rows}
    seen = set()
    stats = {"opened": 0, "updated": 0, "closed": 0, "unchanged_open": 0}
    now = _now()
    ops = []
    for f in found:
        key = (f["client_id"], f["type"], f["metric"])
        if key in seen:
            continue
        seen.add(key)
        if key in current:
            old = current[key]
            values = {k: f[k] for k in ("severity", "date", "current_value", "reference_value", "change_pct",
                                        "text", "command")}
            values["last_seen"] = now
            if SEVERITY_ORDER.get(f["severity"], 9) < SEVERITY_ORDER.get(old["severity"], 9):
                values["review"] = "new"  # piorou: volta a pedir atenção
            ops.append(update(db.alerts).where(db.alerts.c.id == old["id"]).values(**values))
            stats["updated"] += 1
        else:
            ops.append(db.alerts.insert().values(**f, status="open", first_seen=now, last_seen=now, review="new"))
            stats["opened"] += 1
    for key, old in current.items():
        if key not in seen:
            ops.append(update(db.alerts).where(db.alerts.c.id == old["id"]).values(status="closed", closed_at=now))
            stats["closed"] += 1
    if not dry_run:
        with engine.begin() as conn:
            for op in ops:
                conn.execute(op)
    return stats


def run(dry_run: bool = False, verbose: bool = True) -> dict:
    db.init_db()
    active = db.list_clients(status="active")
    by_id = {c["id"]: c for c in active}
    ends = metrics.complete_dates()
    overview, _ = metrics.overview()
    found = (performance_alerts(overview, ends, by_id) if not overview.empty else []) + tracking_alerts(active, ends)
    stats = sync(found, dry_run=dry_run)
    if verbose:
        print(f"Alertas: {len(active)} clientes ativos avaliados (GSC até {ends['gsc']}, GA4 até {ends['ga4']}); "
              f"{len(found)} condições ativas -> abertos {stats['opened']}, atualizados {stats['updated']}, "
              f"encerrados {stats['closed']}{' (simulação, nada gravado)' if dry_run else ''}.")
        names = {c["id"]: c["name"] for c in db.list_clients()}
        for f in sorted(found, key=lambda x: (SEVERITY_ORDER[x["severity"]], names[x["client_id"]])):
            print(f"  {SEVERITY_LABEL[f['severity']]:<14} {names[f['client_id']]:<26} {ALERT_TYPES[f['type']]}: {f['text']}")
    return {**stats, "found": found}


# ---------------------------------------------------------------- consultas para a tela
def list_alerts() -> pd.DataFrame:
    df = metrics._read("select a.*, c.name client, c.slug from alerts a join clients c on c.id = a.client_id "
                       "order by a.status desc, a.last_seen desc")
    return df


def review(alert_id: int, state: str, note: str | None) -> None:
    with db.get_engine().begin() as conn:
        conn.execute(update(db.alerts).where(db.alerts.c.id == alert_id).values(
            review=state, review_note=note or None, reviewed_at=_now()))


def open_count() -> dict:
    with db.get_engine().connect() as conn:
        rows = conn.execute(text("select severity, count(*) from alerts a join clients c on c.id = a.client_id "
                                 "where a.status = 'open' and c.status = 'active' and a.review != 'resolved' "
                                 "group by severity")).all()
    return dict(rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    run(dry_run=a.dry_run)

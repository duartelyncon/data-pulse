"""Números da carteira (somente leitura): totais com variação, série de 90 dias, maiores altas
e quedas e contagem por status. Só clientes ativos.

Regras de comparação (iguais ao semáforo): cada fonte termina no seu último dia completo
(GSC com atraso de ~3 dias, GA4 até ontem). Na variação só entram os clientes "comparáveis":
com histórico cobrindo o período anterior inteiro e com dados até o fim do período atual.
Assim um cliente recém-cadastrado ou com coleta parada não vira alta ou queda falsa.
"""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

import db
import metrics
from config import settings

PERIODS = {"7d": 7, "28d": 28, "90d": 90}
TOTAL_METRICS = {  # métrica -> (fonte, coluna, tipo de cliente que entra; None = todos)
    "gsc_clicks": ("gsc", "clicks", None),
    "ga4_sessions": ("ga4", "sessions", None),
    # Transações e receita só de e-commerce; lead-gen entra em ga4_leads (key events),
    # para não distorcer os totais de e-commerce da carteira.
    "ga4_transactions": ("ga4", "transactions", "ecommerce"),
    "ga4_revenue": ("ga4", "revenue", "ecommerce"),
    "ga4_leads": ("ga4", "key_events", "leads"),
}


def cfg() -> dict:
    return settings().get("portfolio", {})


def _ids(clients: list[dict]) -> str:
    return ",".join(str(int(c["id"])) for c in clients) or "0"


def daily_frames(clients: list[dict], start_gsc: date, end_gsc: date, start_ga4: date, end_ga4: date):
    """Valores diários por cliente (GSC total e GA4 orgânico) nas janelas pedidas."""
    ids = _ids(clients)
    gsc = metrics._read(f"select client_id, date, clicks, impressions from gsc_daily where client_id in ({ids}) "
                        f"and date between :s and :e", s=start_gsc, e=end_gsc)
    ga4 = metrics._read(f"select client_id, date, sum(sessions) sessions, sum(transactions) transactions, "
                        f"sum(revenue) revenue, sum(key_events) key_events from ga4_daily "
                        f"where client_id in ({ids}) and channel_group = :ch and date between :s and :e "
                        f"group by client_id, date", ch=metrics.ORGANIC, s=start_ga4, e=end_ga4)
    return gsc, ga4


def _first_last(table: str, clients: list[dict]) -> tuple[dict, dict]:
    r = metrics._read(f"select client_id, min(date) a, max(date) b from {table} "
                      f"where client_id in ({_ids(clients)}) group by client_id")
    first = {int(k): metrics._as_date(v) for k, v in zip(r.client_id, r.a)}
    last = {int(k): metrics._as_date(v) for k, v in zip(r.client_id, r.b)}
    return first, last


def per_client_changes(days: int) -> dict:
    """Atual x anterior por cliente e métrica, para o período de `days` dias.

    Retorna {'windows': {...}, 'rows': [ {client, metric, cur, prev, comparable} ], 'clients': [...]}.
    """
    clients = db.list_clients(status="active")
    ends = metrics.complete_dates()
    out = {"windows": {}, "rows": [], "clients": clients}
    if not clients or not (ends["gsc"] or ends["ga4"]):
        return out
    win = {}
    for src in ("gsc", "ga4"):
        e = ends[src]
        if e:
            win[src] = {"cur": (e - timedelta(days=days - 1), e),
                        "prev": (e - timedelta(days=2 * days - 1), e - timedelta(days=days))}
    out["windows"] = win
    g = win.get("gsc", {"prev": (date.today(), date.today()), "cur": (date.today(), date.today())})
    a = win.get("ga4", {"prev": (date.today(), date.today()), "cur": (date.today(), date.today())})
    gsc, ga4 = daily_frames(clients, g["prev"][0], g["cur"][1], a["prev"][0], a["cur"][1])
    firsts = {"gsc": _first_last("gsc_daily", clients), "ga4": _first_last("ga4_daily", clients)}
    for c in clients:
        cid = int(c["id"])
        for metric, (src, col, only_type) in TOTAL_METRICS.items():
            if src not in win or (only_type and c["type"] != only_type):
                continue
            if (src == "gsc" and not c["gsc_site"]) or (src == "ga4" and not c["ga4_property_id"]):
                continue
            df = gsc if src == "gsc" else ga4
            part = df[df.client_id == cid]
            w = win[src]
            cur = float(part[(part.date >= w["cur"][0]) & (part.date <= w["cur"][1])][col].sum())
            prev = float(part[(part.date >= w["prev"][0]) & (part.date <= w["prev"][1])][col].sum())
            first, last = firsts[src][0].get(cid), firsts[src][1].get(cid)
            comparable = bool(first and last and first <= w["prev"][0] and last >= w["cur"][1])
            out["rows"].append({"client_id": cid, "slug": c["slug"], "name": c["name"], "metric": metric,
                                "cur": cur, "prev": prev, "comparable": comparable})
    out["daily"] = {"gsc": gsc, "ga4": ga4}
    return out


def totals(period: str = "28d") -> dict:
    days = PERIODS.get(period, 28)
    ch = per_client_changes(days)
    rows = pd.DataFrame(ch["rows"])
    res = {"period": period, "days": days, "windows": ch["windows"], "metrics": {}, "excluded": []}
    if rows.empty:
        return res
    comp = rows[rows.comparable]
    excluded = sorted(set(rows[~rows.comparable]["name"]))
    res["excluded"] = excluded
    comp_ids = {m: set(comp[comp.metric == m].client_id) for m in TOTAL_METRICS}
    for metric, (src, col, _) in TOTAL_METRICS.items():
        sub = comp[comp.metric == metric]
        cur_all = float(rows[rows.metric == metric]["cur"].sum())
        if sub.empty:
            res["metrics"][metric] = {"current": cur_all, "previous": None, "d_pct": None, "spark": [],
                                      "clients": 0}
            continue
        cur, prev = float(sub["cur"].sum()), float(sub["prev"].sum())
        # mini-série: total diário do período atual dos clientes comparáveis
        df = ch["daily"][src]
        w = ch["windows"][src]["cur"]
        part = df[df.client_id.isin(comp_ids[metric]) & (df.date >= w[0]) & (df.date <= w[1])]
        idx = pd.Index([w[0] + timedelta(days=i) for i in range((w[1] - w[0]).days + 1)])
        spark = part.groupby("date")[col].sum().reindex(idx, fill_value=0).astype(float).tolist()
        res["metrics"][metric] = {"current": cur, "previous": prev, "d_pct": metrics.pct(cur, prev),
                                  "spark": spark, "clients": int(len(sub)), "current_all": cur_all}
    return res


def trend(days: int = 90) -> dict:
    """Total diário da carteira (cliques GSC e sessões orgânicas) nos últimos `days` dias."""
    clients = db.list_clients(status="active")
    ends = metrics.complete_dates()
    if not clients or not ends["gsc"] or not ends["ga4"]:
        return {"gsc": [], "ga4": [], "days": days}
    gs, ge = ends["gsc"] - timedelta(days=days - 1), ends["gsc"]
    as_, ae = ends["ga4"] - timedelta(days=days - 1), ends["ga4"]
    gsc, ga4 = daily_frames(clients, gs, ge, as_, ae)
    g = gsc.groupby("date")["clicks"].sum()
    s = ga4.groupby("date")["sessions"].sum()
    return {"days": days, "gsc": [[d, float(v)] for d, v in g.items()], "ga4": [[d, float(v)] for d, v in s.items()],
            "gsc_range": [gs, ge], "ga4_range": [as_, ae]}


def movers_and_status() -> dict:
    """Maiores altas e quedas (métrica e comparação do config.yaml) e contagem por status do semáforo."""
    c = cfg()
    metric = c.get("movers_metric", "gsc_clicks")
    comparison = c.get("movers_comparison", "base")  # base = média das 4 semanas; prev = semana anterior
    n = int(c.get("movers_count", 3))
    min_ref = float(settings().get("alerts", {}).get("min_reference_volume", {}).get(metric, 0))
    df, meta = metrics.overview()
    items = []
    counts = {"up": 0, "stable": 0, "down": 0}
    if not df.empty:
        for _, r in df.iterrows():
            sev = r["severity"]
            counts["up" if sev == "positive" else "down" if sev in ("critical", "attention") else "stable"] += 1
            ch = dict(r["_changes"]).get(metric)
            if not ch or ch.get(comparison) is None or ch[comparison] < min_ref:
                continue
            d = ch["d_base" if comparison == "base" else "d_prev"]
            if d is None:
                continue
            items.append({"slug": r["slug"], "name": r["Cliente"], "delta": d, "current": ch["cur"],
                          "reference": ch[comparison]})
    gains = sorted([i for i in items if i["delta"] > 0], key=lambda i: -i["delta"])[:n]
    losses = sorted([i for i in items if i["delta"] < 0], key=lambda i: i["delta"])[:n]
    return {"metric": metric, "metric_label": metrics.METRIC_LABELS.get(metric, metric),
            "comparison": comparison, "min_reference": min_ref, "gains": gains, "losses": losses,
            "status_counts": counts, "monitored": int(len(df))}

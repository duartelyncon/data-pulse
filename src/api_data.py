"""Dados de cada tela para a API (somente leitura), montados com as funções já existentes.

Nada aqui altera cálculo: semáforo, janelas, alertas e páginas/consultas vêm de metrics.py,
alerts.py, db.py e properties.py. Este módulo só junta e converte para JSON.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

import alerts
import db
import jobs
import metrics
import properties
from config import settings

STATUS_LABEL = {"active": "Ativo", "pending": "Pendente", "inactive": "Inativo"}
SEVERITY_LABEL = {"critical": "Crítico", "attention": "Atenção", "normal": "Normal", "positive": "Alta",
                  "low_volume": "Volume baixo"}
REVIEW_LABEL = {"new": "Novo", "seen": "Visto", "resolved": "Resolvido"}
ALERT_STATUS_LABEL = {"open": "Aberto", "closed": "Encerrado"}
PERIOD_PRESETS = {"28d": 28, "90d": 90, "6m": 182, "12m": 365, "16m": 487, "all": None}


# ---------------------------------------------------------------- conversão para JSON
def clean(o):
    """Converte recursivamente para tipos JSON (NaN -> None, datas -> ISO, numpy -> python)."""
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set)):
        return [clean(v) for v in o]
    if isinstance(o, pd.DataFrame):
        return clean(o.to_dict(orient="records"))
    if isinstance(o, pd.Series):
        return clean(o.tolist())
    if isinstance(o, pd.Timestamp):
        return None if pd.isna(o) else o.isoformat()
    if isinstance(o, datetime):
        return o.isoformat()
    if isinstance(o, date):
        return o.isoformat()
    if isinstance(o, Path):
        return o.name
    if hasattr(o, "item") and not isinstance(o, (str, bytes)):  # numpy escalar
        try:
            o = o.item()
        except (ValueError, AttributeError):
            pass
    if isinstance(o, float):
        return None if math.isnan(o) or math.isinf(o) else o
    if o is pd.NaT:
        return None
    return o


def _utc_to_local(v) -> datetime | None:
    if v is None or (isinstance(v, float) and math.isnan(v)) or v is pd.NaT:
        return None
    dt = v if isinstance(v, datetime) else datetime.fromisoformat(str(v))
    return (dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt).astimezone()


def gsc_type(site: str | None) -> str | None:
    if not site:
        return None
    return "domain" if site.startswith("sc-domain:") else "prefix"


# ---------------------------------------------------------------- estado geral (cabeçalho e menu)
def daily_routine() -> dict:
    d = metrics.daily_status()
    if not d["ran"]:
        return {"ran": False, "state": "never", "errors": []}
    now = datetime.now().astimezone()
    names = {c["name"]: c["slug"] for c in db.list_clients()}
    errors = [{"client": r["client"], "slug": names.get(r["client"]), "source": r["source"],
               "reason": r["reason"], "detail": r["error_message"]} for _, r in d["errors"].iterrows()]
    if d["status"] == "running":
        state = "stuck" if d["started"] < now - timedelta(hours=6) else "running"
    elif d["status"] == "error" or errors:
        state = "failed"
    else:
        state = "ok"
    stale = d["last_ok"] is None or d["last_ok"] < now - timedelta(hours=36)
    return {"ran": True, "state": state, "started": d["started"], "finished": d["finished"],
            "status": d["status"], "steps": d["details"], "failed_steps": d["error"], "errors": errors,
            "last_ok": d["last_ok"], "stale_36h": stale}


def status() -> dict:
    """Cabeçalho e menu: contagens, última coleta, datas completas, alertas abertos, rotina."""
    all_clients = db.list_clients()
    counts = {s: sum(1 for c in all_clients if c["status"] == s) for s in db.STATUSES}
    ends = metrics.complete_dates()
    open_alerts = alerts.open_count()
    return {"clients": {**counts, "total": len(all_clients)},
            "last_collection": metrics.last_collection(),
            "complete_until": ends,
            "open_alerts": {"critical": open_alerts.get("critical", 0), "attention": open_alerts.get("attention", 0),
                            "positive": open_alerts.get("positive", 0), "total": sum(open_alerts.values())},
            "daily_routine": daily_routine(),
            "properties_refreshed_at": properties.cache_refreshed_at()}


# ---------------------------------------------------------------- visão geral
_OVERVIEW_METRICS = ("gsc_clicks", "gsc_impressions", "ga4_sessions", "ga4_transactions", "ga4_revenue",
                     "ga4_key_events")


def _health_by_client() -> dict:
    """Saúde dos dados por cliente: 'failed' (erro na última rotina), 'suspect' (alerta de tracking
    aberto) ou 'ok', com os motivos."""
    out: dict[int, dict] = {}
    routine = daily_routine()
    by_slug = {c["slug"]: c for c in db.list_clients()}
    for e in routine.get("errors", []) if routine.get("state") == "failed" else []:
        c = by_slug.get(e["slug"])
        if c:
            h = out.setdefault(c["id"], {"state": "failed", "reasons": []})
            h["state"] = "failed"
            h["reasons"].append(f"Coleta {(e['source'] or '').upper()} falhou: {e['reason']}")
    df = alerts.list_alerts()
    if not df.empty:
        t = df[(df["status"] == "open") & df["type"].str.startswith("tracking_") & (df["review"] != "resolved")]
        for _, r in t.iterrows():
            h = out.setdefault(int(r["client_id"]), {"state": "suspect", "reasons": []})
            h["reasons"].append(alerts.ALERT_TYPES.get(r["type"], r["type"]))
    return out


def overview() -> dict:
    df, meta = metrics.overview()
    clients = {c["slug"]: c for c in db.list_clients(status="active")}
    health = _health_by_client()
    rows = []
    for _, r in df.iterrows():
        c = clients[r["slug"]]
        row = {"slug": r["slug"], "name": r["Cliente"], "domain": c["domain"], "platform": c["platform"],
               "type": c["type"], "severity": r["severity"], "severity_label": SEVERITY_LABEL[r["severity"]],
               "signal": r["Principal sinal"], "worst_delta": r["Pior variação"], "best_delta": r["Melhor variação"],
               "health": health.get(c["id"], {"state": "ok", "reasons": []}),
               "spark_clicks": r.get("spark_clicks") if isinstance(r.get("spark_clicks"), list) else [],
               "spark_sessions": r.get("spark_sessions") if isinstance(r.get("spark_sessions"), list) else [],
               "metrics": {}}
        for m in _OVERVIEW_METRICS:
            if m in df.columns and not pd.isna(r.get(m)):
                row["metrics"][m] = {"current": r.get(m), "d_prev": r.get(f"{m}_dp"), "d_base": r.get(f"{m}_db")}
        rows.append(row)
    w_gsc = metrics.windows(meta["gsc_end"]) if meta["gsc_end"] else None
    w_ga4 = metrics.windows(meta["ga4_end"]) if meta["ga4_end"] else None
    cfg = metrics.alert_cfg()
    return {"clients": rows,
            "counts": {k: sum(1 for r in rows if r["severity"] == k) for k in SEVERITY_LABEL},
            "windows": {"gsc": w_gsc, "ga4": w_ga4},
            "active": meta["active"], "pending": meta["pending"],
            "thresholds": {"critical_drop_pct": cfg.get("critical_drop_pct", 30),
                           "attention_drop_pct": cfg.get("attention_drop_pct", 15),
                           "positive_gain_pct": cfg.get("positive_gain_pct", 20)}}


# ---------------------------------------------------------------- clientes (carteira)
def client_row(c: dict) -> dict:
    return {"id": c["id"], "slug": c["slug"], "name": c["name"], "domain": c["domain"], "main_url": c["main_url"],
            "platform": c["platform"], "type": c["type"], "conversion_event": c["conversion_event"],
            "notes": c["notes"], "status": c["status"], "status_label": STATUS_LABEL[c["status"]],
            "pending_reasons": db.parse_reasons(c["pending_reason"]),
            "pending_reason_text": db.reason_text(c["pending_reason"]) if c["status"] == "pending" else "",
            "ga4_property_id": c["ga4_property_id"], "gsc_site": c["gsc_site"], "gsc_type": gsc_type(c["gsc_site"]),
            "triaged_at": c["triaged_at"], "created_at": c["created_at"], "updated_at": c["updated_at"]}


def clients_list() -> dict:
    rows = [client_row(c) for c in db.list_clients()]
    return {"clients": rows, "counts": {s: sum(1 for r in rows if r["status"] == s) for s in db.STATUSES},
            "properties_refreshed_at": properties.cache_refreshed_at()}


# ---------------------------------------------------------------- detalhe do cliente
def _period(client_id: int, period: str | None, start: date | None, end: date | None) -> dict:
    ends = metrics.complete_dates()
    ranges = metrics.data_range(client_id)
    last_day = max((d for d in ends.values() if d), default=date.today())
    firsts = [r[0] for r in ranges.values() if r[0]]
    first_day = min(firsts) if firsts else last_day - timedelta(days=90)
    if start and end:
        s, e = max(start, first_day), min(end, last_day)
    else:
        key = period or f"{int(metrics.dash_cfg().get('default_period_days', 90))}d"
        days = PERIOD_PRESETS.get(key, 90)
        s, e = (first_day if days is None else max(first_day, last_day - timedelta(days=days - 1))), last_day
    span = (e - s).days + 1
    return {"start": s, "end": e, "days": span, "prev_start": s - timedelta(days=span),
            "prev_end": s - timedelta(days=1), "gsc_end": min(e, ends["gsc"]) if ends["gsc"] else e,
            "ga4_end": min(e, ends["ga4"]) if ends["ga4"] else e, "first_day": first_day, "last_day": last_day}


def client_detail(slug: str) -> dict | None:
    c = db.get_client(slug)
    if not c:
        return None
    ranges = metrics.data_range(c["id"])
    sev = None
    if c["status"] == "active":
        ov = overview()
        sev = next(({"severity": r["severity"], "label": r["severity_label"], "signal": r["signal"],
                     "health": r["health"]} for r in ov["clients"] if r["slug"] == slug), None)
    df = alerts.list_alerts()
    n_alerts = 0 if df.empty else int(((df["slug"] == slug) & (df["status"] == "open")).sum())
    return {"client": client_row(c), "overview": sev,
            "data_range": {"gsc": ranges["gsc_daily"], "ga4": ranges["ga4_daily"]},
            "row_counts": db.client_data_counts(c["id"]), "open_alerts": n_alerts,
            "annotations": len(db.list_annotations(c["id"]))}


def _organic(ga4: pd.DataFrame) -> pd.DataFrame:
    o = ga4[ga4["channel_group"] == metrics.ORGANIC]
    return o.groupby("date", as_index=False).sum(numeric_only=True)


# Mesmo período do ano passado: 52 semanas antes (364 dias), para comparar os mesmos dias da semana.
YOY_DAYS = 364


def _kpi(cur, prev) -> dict:
    cur, prev = float(cur or 0), float(prev or 0)
    return {"current": cur, "previous": prev, "d_pct": metrics.pct(cur, prev) if prev else None}


def client_summary(slug: str, period: str | None = None, start: date | None = None, end: date | None = None):
    c = db.get_client(slug)
    if not c:
        return None
    p = _period(c["id"], period, start, end)
    gsc = metrics.gsc_series(c["id"], p["start"], p["gsc_end"])
    ga4 = metrics.ga4_series(c["id"], p["start"], p["ga4_end"])
    gsc_prev = metrics.gsc_series(c["id"], p["prev_start"], p["prev_end"])
    ga4_prev = metrics.ga4_series(c["id"], p["prev_start"], p["prev_end"])
    org, org_prev = _organic(ga4), _organic(ga4_prev)

    def pos(df):
        imp = df["impressions"].sum() if not df.empty else 0
        return float((df["position"] * df["impressions"]).sum() / imp) if imp else None

    def s(df, col):
        return df[col].sum() if not df.empty else 0

    k = {"gsc_clicks": _kpi(s(gsc, "clicks"), s(gsc_prev, "clicks")),
         "gsc_impressions": _kpi(s(gsc, "impressions"), s(gsc_prev, "impressions")),
         "ga4_sessions": _kpi(s(org, "sessions"), s(org_prev, "sessions"))}
    cur_pos, prev_pos = pos(gsc), pos(gsc_prev)
    k["gsc_position"] = {"current": cur_pos, "previous": prev_pos,
                         "d_abs": (cur_pos - prev_pos) if cur_pos is not None and prev_pos is not None else None}
    imp, clk = s(gsc, "impressions"), s(gsc, "clicks")
    k["gsc_ctr"] = {"current": float(clk / imp * 100) if imp else None}
    if c["type"] == "ecommerce":
        k["ga4_transactions"] = _kpi(s(org, "transactions"), s(org_prev, "transactions"))
        k["ga4_revenue"] = _kpi(s(org, "revenue"), s(org_prev, "revenue"))
    else:
        k["ga4_key_events"] = _kpi(s(org, "key_events"), s(org_prev, "key_events"))

    # comparação com o mesmo período do ano passado (só se o histórico cobre a janela inteira)
    ranges = metrics.data_range(c["id"])
    y = timedelta(days=YOY_DAYS)
    ys, yg, ya = p["start"] - y, p["gsc_end"] - y, p["ga4_end"] - y
    gsc_ok = bool(ranges["gsc_daily"][0] and ranges["gsc_daily"][0] <= ys)
    ga4_ok = bool(ranges["ga4_daily"][0] and ranges["ga4_daily"][0] <= ys)
    gsc_y = metrics.gsc_series(c["id"], ys, yg) if gsc_ok else pd.DataFrame()
    org_y = _organic(metrics.ga4_series(c["id"], ys, ya)) if ga4_ok else pd.DataFrame()
    for key, df, col, avail in (("gsc_clicks", gsc_y, "clicks", gsc_ok), ("gsc_impressions", gsc_y, "impressions", gsc_ok),
                                ("ga4_sessions", org_y, "sessions", ga4_ok), ("ga4_transactions", org_y, "transactions", ga4_ok),
                                ("ga4_revenue", org_y, "revenue", ga4_ok), ("ga4_key_events", org_y, "key_events", ga4_ok)):
        if key not in k:
            continue
        yv = float(s(df, col)) if avail and not df.empty else None
        k[key]["yoy"] = yv
        k[key]["d_yoy"] = metrics.pct(k[key]["current"], yv) if yv else None
    yp = pos(gsc_y) if gsc_ok and not gsc_y.empty else None
    k["gsc_position"]["yoy"] = yp
    k["gsc_position"]["d_abs_yoy"] = (cur_pos - yp) if cur_pos is not None and yp is not None else None
    p["yoy"] = {"gsc": [ys, yg], "ga4": [ys, ya], "gsc_available": gsc_ok, "ga4_available": ga4_ok, "days": YOY_DAYS}
    return {"period": p, "kpis": k}


def _regroup(df: pd.DataFrame, cols: list[str], grain: str, by: list[str] | None = None) -> pd.DataFrame:
    if df.empty:
        return df
    d = df.copy()
    d["date"] = pd.to_datetime(d["date"])
    if grain == "week":
        d["date"] = d["date"] - pd.to_timedelta(d["date"].dt.weekday, unit="D")
    elif grain == "month":
        d["date"] = d["date"].dt.to_period("M").dt.to_timestamp()
    out = d.groupby(["date"] + (by or []), as_index=False)[cols].sum()
    out["date"] = out["date"].dt.date
    return out


def client_series(slug: str, period: str | None = None, start: date | None = None, end: date | None = None,
                  grain: str = "day", compare: str = "none"):
    c = db.get_client(slug)
    if not c:
        return None
    p = _period(c["id"], period, start, end)
    gsc = metrics.gsc_series(c["id"], p["start"], p["gsc_end"])
    ga4 = metrics.ga4_series(c["id"], p["start"], p["ga4_end"])
    if not gsc.empty:
        gsc = gsc.assign(pos_w=gsc["position"] * gsc["impressions"])
        g = _regroup(gsc, ["clicks", "impressions", "pos_w"], grain)
        g["ctr"] = (g["clicks"] / g["impressions"].where(g["impressions"] > 0) * 100)
        g["position"] = g["pos_w"] / g["impressions"].where(g["impressions"] > 0)
        gsc = g.drop(columns="pos_w")
    org_cols = ["sessions", "engaged_sessions", "users", "key_events", "transactions", "revenue"]
    org = _regroup(_organic(ga4), org_cols, grain) if not ga4.empty else ga4
    by_channel = _regroup(ga4, ["sessions"], grain, by=["channel_group"]) if not ga4.empty else ga4
    notes = metrics.annotations(c["id"], p["start"], p["end"])
    out = {"period": p, "grain": grain, "gsc": gsc, "ga4_organic": org, "ga4_by_channel": by_channel,
           "annotations": notes}
    if compare in ("prev", "yoy"):
        out["compare"] = _compare_series(c["id"], p, grain, compare)
    return out


def _compare_series(client_id: int, p: dict, grain: str, mode: str) -> dict:
    """Série de comparação (período anterior ou mesmo período do ano passado) com as datas
    deslocadas para cair sobre o período atual, pronta para sobrepor no gráfico."""
    shift = timedelta(days=p["days"] if mode == "prev" else YOY_DAYS)
    gsc = metrics.gsc_series(client_id, p["start"] - shift, p["gsc_end"] - shift)
    org = _organic(metrics.ga4_series(client_id, p["start"] - shift, p["ga4_end"] - shift))
    res = {"mode": mode, "shift_days": shift.days, "range": [p["start"] - shift, p["end"] - shift]}
    for key, df, cols in (("gsc", gsc, ["clicks", "impressions"]),
                          ("ga4_organic", org, ["sessions", "transactions", "revenue", "key_events"])):
        if df is None or df.empty:
            res[key] = pd.DataFrame()
            continue
        d = df.copy()
        d["date"] = pd.to_datetime(d["date"]) + shift
        d = _regroup(d, [c for c in cols if c in d.columns], grain)
        res[key] = d
    return res


def client_channels(slug: str, period: str | None = None, start: date | None = None, end: date | None = None):
    c = db.get_client(slug)
    if not c:
        return None
    p = _period(c["id"], period, start, end)
    df = metrics.channel_breakdown(c["id"], p["start"], p["ga4_end"])
    return {"period": p, "channels": df}


def _coverage(info: dict) -> dict:
    days = sum(((r[1] - r[0]).days + 1) for r in (info["weekly"], info["daily"]) if r)
    return {"weekly": info["weekly"], "daily": info["daily"], "days": days}


def client_movers(slug: str, kind: str, a: tuple[date, date] | None, b: tuple[date, date] | None, n: int | None):
    c = db.get_client(slug)
    if not c:
        return None
    ends = metrics.complete_dates()
    ref = ends["gsc"] or date.today()
    b = b or (ref - timedelta(days=27), ref)
    a = a or (b[0] - timedelta(days=(b[1] - b[0]).days + 1), b[0] - timedelta(days=1))
    n = int(n or metrics.dash_cfg().get("top_movers", 25))
    gains, losses, ia, ib = metrics.movers(c["id"], kind, a, b, n)
    if kind == "page":  # só o caminho; o domínio é sempre o do cliente
        for frame in (gains, losses):
            frame["path"] = frame["item"].str.replace(r"^https?://[^/]+", "", regex=True).replace("", "/")
    ca, cb = _coverage(ia), _coverage(ib)
    cfg = settings()
    return {"kind": kind, "a": a, "b": b, "n": n, "gains": gains, "losses": losses,
            "coverage": {"a": ca, "b": cb, "same_days": ca["days"] == cb["days"]},
            "detail_note": {"top_per_day": cfg.get("collection", {}).get(
                                "gsc_top_" + ("pages" if kind == "page" else "queries"), 500),
                            "daily_detail_days": cfg.get("retention", {}).get("page_query_daily_days", 180)}}


# ---------------------------------------------------------------- propriedades (resolver pendência)
def _linked_map(source: str) -> dict:
    col = "ga4_property_id" if source == "ga4" else "gsc_site"
    out: dict[str, list[dict]] = {}
    for c in db.list_clients():
        if c[col]:
            out.setdefault(c[col], []).append({"slug": c["slug"], "name": c["name"], "id": c["id"]})
    return out


def property_rows(source: str, domain: str | None = None, client_id: int | None = None,
                  include_ignored: bool = False) -> list[dict]:
    rows = properties.cached(source, include_ignored=include_ignored)
    sugg = set(properties.suggestions(source, domain or "", rows)) if domain else set()
    ignored = db.ignored_keys(source)
    linked = _linked_map(source)
    metric = "sessions_28d" if source == "ga4" else "clicks_28d"
    out = []
    for r in rows:
        others = [x for x in linked.get(r["property_key"], []) if x["id"] != client_id]
        item = {"key": r["property_key"], "name": r["name"], "account": r["account"],
                "suggested": r["property_key"] in sugg, "ignored": r["property_key"] in ignored,
                "linked_to": [{"slug": x["slug"], "name": x["name"]} for x in others],
                "metrics_error": r["metrics_error"]}
        if source == "ga4":
            item.update({"streams": (r["uris"] or "").split() if r["uris"] else [],
                         "sessions_28d": r["sessions_28d"], "transactions_28d": r["transactions_28d"],
                         "last_data_date": r["last_data_date"]})
        else:
            item.update({"gsc_type": gsc_type(r["property_key"]), "clicks_28d": r["clicks_28d"],
                         "permission": r["permission"]})
        out.append(item)
    out.sort(key=lambda x: (not x["suggested"], -(x.get(metric) or 0) if x["suggested"] else 0,
                            (x["name"] or x["key"]).lower()))
    return out


def candidates(domain: str, client: dict | None) -> dict:
    cid = client["id"] if client else None
    out = {}
    for source, col in (("ga4", "ga4_property_id"), ("gsc", "gsc_site")):
        rows = property_rows(source, domain, cid)
        current = client[col] if client else None
        keys = {r["key"] for r in rows}
        sugg = [r["key"] for r in rows if r["suggested"]]
        out[source] = {"current": current, "current_in_cache": current in keys if current else None,
                       "auto_select": sugg[0] if not current and len(sugg) == 1 else None,
                       "suggested": sugg, "rows": rows}
    out["refreshed_at"] = properties.cache_refreshed_at()
    return out


def ignored_properties() -> list[dict]:
    out = []
    for source in ("ga4", "gsc"):
        names = {r["property_key"]: r["name"] for r in properties.cached(source, include_ignored=True)}
        out += [{"source": source, "key": k, "name": names.get(k, k)} for k in sorted(db.ignored_keys(source))]
    return out


# ---------------------------------------------------------------- alertas
def alerts_list(status: str | None = None, client: str | None = None, severity: str | None = None,
                kind: str | None = None, review: str | None = None) -> dict:
    df = alerts.list_alerts()
    if df.empty:
        return {"alerts": [], "counts": {"open": 0, "closed": 0}, "types": alerts.ALERT_TYPES}
    total_open, total_closed = int((df.status == "open").sum()), int((df.status == "closed").sum())
    for col, val in (("status", status), ("slug", client), ("severity", severity), ("review", review)):
        if val:
            df = df[df[col].isin(val.split(","))]
    if kind:  # 'performance', 'tracking' ou o tipo exato
        df = df[df["type"].str.startswith(tuple(f"{k}_" if k in ("performance", "tracking") else k
                                                for k in kind.split(",")))]
    df = df.assign(_o=df["severity"].map(alerts.SEVERITY_ORDER))
    df = df.sort_values(["status", "_o", "last_seen"], ascending=[False, True, False])
    rows = [{"id": int(r["id"]), "slug": r["slug"], "client": r["client"], "type": r["type"],
             "type_label": alerts.ALERT_TYPES.get(r["type"], r["type"]),
             "group": "tracking" if r["type"].startswith("tracking_") else "performance",
             "metric": r["metric"], "metric_label": metrics.METRIC_LABELS.get(r["metric"], r["metric"]),
             "severity": r["severity"], "severity_label": SEVERITY_LABEL.get(r["severity"], r["severity"]),
             "status": r["status"], "status_label": ALERT_STATUS_LABEL.get(r["status"]),
             "review": r["review"], "review_label": REVIEW_LABEL.get(r["review"]), "review_note": r["review_note"],
             "reviewed_at": _utc_to_local(r["reviewed_at"]), "date": r["date"], "text": r["text"],
             "current_value": r["current_value"], "reference_value": r["reference_value"],
             "change_pct": r["change_pct"], "first_seen": _utc_to_local(r["first_seen"]),
             "last_seen": _utc_to_local(r["last_seen"]), "closed_at": _utc_to_local(r["closed_at"])}
            for _, r in df.iterrows()]
    return {"alerts": rows, "counts": {"open": total_open, "closed": total_closed, "shown": len(rows)},
            "types": alerts.ALERT_TYPES}


# ---------------------------------------------------------------- anotações
def annotations_list(client: str | None = None, type_: str | None = None) -> dict:
    cid = None
    if client:
        c = db.get_client(client)
        if not c:
            return {"annotations": [], "types": db.ANNOTATION_TYPES}
        cid = c["id"]
    slugs = {c["id"]: c["slug"] for c in db.list_clients()}
    rows = [{"id": a["id"], "client_id": a["client_id"], "slug": slugs.get(a["client_id"]), "client": a["client"],
             "date": a["date"], "type": a["type"], "text": a["text"], "created_at": a["created_at"]}
            for a in db.list_annotations(cid) if not type_ or a["type"] == type_]
    return {"annotations": rows, "types": db.ANNOTATION_TYPES}


# ---------------------------------------------------------------- coletas disparadas pela interface
def jobs_list(limit: int = 20) -> dict:
    rows = [{"slug": j["slug"], "kind": j["kind"], "log": j["log"].name, "status": j["status"],
             "started": j["started"], "updated": j["updated"], "errors": j["errors"][:5], "tail": j["tail"]}
            for j in jobs.list_jobs(limit)]
    return {"jobs": rows, "running": sum(1 for j in rows if j["status"] == "running")}


# ---------------------------------------------------------------- carteira e insights
def portfolio_data(period: str = "28d") -> dict:
    import portfolio
    ms = portfolio.movers_and_status()
    oa = alerts.open_count()
    return {"totals": portfolio.totals(period), "trend": portfolio.trend(int(portfolio.cfg().get("trend_days", 90))),
            "trend_change": portfolio.totals("90d")["metrics"].get("ga4_sessions", {}).get("d_pct"),
            "movers": {k: ms[k] for k in ("metric", "metric_label", "comparison", "gains", "losses")},
            "status_counts": ms["status_counts"], "monitored": ms["monitored"],
            "open_alerts": sum(oa.values())}


def client_insights(slug: str) -> dict | None:
    import insights
    c = db.get_client(slug)
    if not c:
        return None
    ends = metrics.complete_dates()
    out = {"changes": None, "tracking": insights.tracking_insights(slug)}
    if ends["gsc"] and c["gsc_site"]:
        b = (ends["gsc"] - timedelta(days=27), ends["gsc"])
        a = (b[0] - timedelta(days=28), b[0] - timedelta(days=1))
        out["changes"] = insights.changes_insight(c["id"], a, b)
    return out

"""Consultas e cálculos do dashboard (somente leitura).

Janelas de comparação, sempre em dias completos e alinhadas por dia da semana:
- semana atual   = 7 dias terminando no último dia completo da fonte
- semana anterior = os 7 dias antes dela
- média 4 semanas = soma dos 28 dias antes da semana atual / 4
Uma comparação só é feita se o cliente tem histórico cobrindo a janela inteira.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pandas as pd
from sqlalchemy import text

import db
from config import settings

ORGANIC = "Organic Search"

SEVERITY = {  # código -> (ícone, rótulo com forma, ordem)
    "critical": ("🔴", "Crítico ▼▼", 0),
    "attention": ("🟠", "Atenção ▼", 1),
    "normal": ("🟢", "Normal", 2),
    "positive": ("🔵", "Alta ▲", 3),
    "low_volume": ("⚪", "Volume baixo", 4),
}

METRIC_LABELS = {
    "gsc_clicks": "Cliques GSC",
    "gsc_impressions": "Impressões GSC",
    "ga4_sessions": "Sessões orgânicas",
    "ga4_key_events": "Key events orgânicos",
    "ga4_transactions": "Transações orgânicas",
    "ga4_revenue": "Receita orgânica",
}


# ---------------------------------------------------------------- utilidades
def alert_cfg() -> dict:
    return settings().get("alerts", {})


def dash_cfg() -> dict:
    return settings().get("dashboard", {})


def _read(sql: str, **params) -> pd.DataFrame:
    with db.get_engine().connect() as conn:
        df = pd.read_sql(text(sql), conn, params=params)
    for col in ("date", "week_start"):
        if col in df.columns:
            df[col] = pd.to_datetime(df[col]).dt.date
    return df


def _scalar(sql: str, **params):
    with db.get_engine().connect() as conn:
        return conn.execute(text(sql), params).scalar()


def _as_date(value) -> date | None:
    if value is None:
        return None
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


def pct(cur: float, ref: float | None) -> float | None:
    if ref is None or ref <= 0:
        return None
    return (cur - ref) / ref * 100


def _ids(clients: list[dict]) -> str:
    return ",".join(str(int(c["id"])) for c in clients) or "0"


# ---------------------------------------------------------------- datas de referência
def complete_dates() -> dict:
    """Último dia completo de cada fonte (considerando o atraso configurado)."""
    today = date.today()
    gsc_lag = int(settings().get("collection", {}).get("gsc_lag_days", 3))
    ga4_lag = int(dash_cfg().get("ga4_lag_days", 1))
    active = "select id from clients where status = 'active'"
    max_gsc = _as_date(_scalar(f"select max(date) from gsc_daily where client_id in ({active})"))
    max_ga4 = _as_date(_scalar(f"select max(date) from ga4_daily where client_id in ({active})"))
    gsc_end = min(today - timedelta(days=gsc_lag), max_gsc) if max_gsc else None
    ga4_end = min(today - timedelta(days=ga4_lag), max_ga4) if max_ga4 else None
    return {"gsc": gsc_end, "ga4": ga4_end}


def last_collection() -> datetime | None:
    """Fim da última coleta bem-sucedida (horário local)."""
    value = _scalar("select max(finished_at) from collection_log "
                    "where status = 'ok' and source in ('gsc', 'ga4')")
    if not value:
        return None
    dt = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone()


def windows(end: date) -> dict:
    return {
        "cur": (end - timedelta(days=6), end),
        "prev": (end - timedelta(days=13), end - timedelta(days=7)),
        "base": (end - timedelta(days=34), end - timedelta(days=7)),
    }


def _window_sum(s: pd.Series, start: date, end: date) -> float:
    return float(s[(s.index >= start) & (s.index <= end)].sum())


def compare(series: pd.Series, end: date, first_date: date | None) -> dict:
    """series: valores diários indexados por data (dias sem linha = 0)."""
    w = windows(end)
    cur = _window_sum(series, *w["cur"])
    prev = _window_sum(series, *w["prev"])
    base = _window_sum(series, *w["base"]) / 4
    has_prev = first_date is not None and first_date <= w["prev"][0]
    has_base = first_date is not None and first_date <= w["base"][0]
    return {
        "cur": cur,
        "prev": prev if has_prev else None,
        "base": base if has_base else None,
        "d_prev": pct(cur, prev) if has_prev else None,
        "d_base": pct(cur, base) if has_base else None,
    }


# Métricas que decidem o semáforo. Impressões só entram (e só como queda) quando os cliques
# da mesma comparação também caíram pelo menos alerts.impressions_need_clicks_drop_pct;
# receita é só informativa.
DECIDING = {"gsc_clicks", "ga4_sessions", "ga4_transactions", "ga4_key_events"}


def signals(changes: list[tuple[str, dict]]) -> list[dict]:
    """Variações que contam para o semáforo e para os alertas de desempenho.

    Cada item: métrica, comparação ('prev' ou 'base'), variação, atual, referência e texto.
    """
    cfg = alert_cfg()
    min_vol = cfg.get("min_reference_volume", {})
    need = float(cfg.get("impressions_need_clicks_drop_pct", 10))
    by_metric = dict(changes)
    out = []
    for metric, c in changes:
        if metric not in DECIDING and metric != "gsc_impressions":
            continue
        threshold = float(min_vol.get(metric, 0))
        for key, ref_key, label in (("d_prev", "prev", "vs sem. ant."), ("d_base", "base", "vs média 4 sem.")):
            if c[key] is None or c[ref_key] is None or c[ref_key] < threshold:
                continue
            if metric == "gsc_impressions":
                clicks = by_metric.get("gsc_clicks")
                if not (c[key] < 0 and clicks is not None and clicks[key] is not None and clicks[key] <= -need):
                    continue
            out.append({"metric": metric, "comparison": ref_key, "delta": c[key], "current": c["cur"],
                        "reference": c[ref_key], "label": label,
                        "text": f"{METRIC_LABELS[metric]} {c[key]:+.0f}% {label}"})
    return out


def classify(delta: float) -> str:
    cfg = alert_cfg()
    if delta <= -float(cfg.get("critical_drop_pct", 30)):
        return "critical"
    if delta <= -float(cfg.get("attention_drop_pct", 15)):
        return "attention"
    if delta >= float(cfg.get("positive_gain_pct", 20)):
        return "positive"
    return "normal"


def severity(changes: list[tuple[str, dict]]) -> tuple[str, float | None, float | None, str]:
    """Retorna (severidade, pior variação, melhor variação, sinal principal).

    Decidem: cliques GSC, sessões orgânicas e transações orgânicas (e-commerce) ou key events (leads);
    impressões só como queda e só quando os cliques também caíram (ver signals).
    """
    sig = signals(changes)
    if not sig:
        return "low_volume", None, None, "Volume abaixo do mínimo ou histórico curto"
    worst = min(sig, key=lambda x: x["delta"])
    best = max(sig, key=lambda x: x["delta"])
    sev = classify(worst["delta"])
    if sev in ("critical", "attention"):
        return sev, worst["delta"], best["delta"], worst["text"]
    if classify(best["delta"]) == "positive":
        return "positive", worst["delta"], best["delta"], best["text"]
    return "normal", worst["delta"], best["delta"], worst["text"]


# ---------------------------------------------------------------- visão geral
def overview() -> tuple[pd.DataFrame, dict]:
    clients = db.list_clients(status="active")
    ends = complete_dates()
    spark_days = int(dash_cfg().get("sparkline_days", 56))
    meta = {"gsc_end": ends["gsc"], "ga4_end": ends["ga4"], "last_collection": last_collection(),
            "pending": db.count_pending(), "active": len(clients)}
    if not clients:
        return pd.DataFrame(), meta
    ids = _ids(clients)

    def start_for(end):
        return min(end - timedelta(days=34), end - timedelta(days=spark_days - 1)) if end else date.today()

    gsc = _read(f"select client_id, date, clicks, impressions from gsc_daily "
                f"where client_id in ({ids}) and date between :s and :e",
                s=start_for(ends["gsc"]), e=ends["gsc"] or date.today())
    ga4 = _read(f"select client_id, date, sum(sessions) sessions, sum(key_events) key_events, "
                f"sum(transactions) transactions, sum(revenue) revenue from ga4_daily "
                f"where client_id in ({ids}) and channel_group = :ch and date between :s and :e "
                f"group by client_id, date",
                ch=ORGANIC, s=start_for(ends["ga4"]), e=ends["ga4"] or date.today())
    first_gsc = _read(f"select client_id, min(date) date from gsc_daily where client_id in ({ids}) group by client_id")
    first_ga4 = _read(f"select client_id, min(date) date from ga4_daily where client_id in ({ids}) group by client_id")
    first_gsc = dict(zip(first_gsc.client_id, first_gsc.date))
    first_ga4 = dict(zip(first_ga4.client_id, first_ga4.date))
    # Fonte com dados parados antes do fim da janela não é comparada (dia sem dado não é queda);
    # o alerta de tracking (GSC sem dados novos / dia sem GA4) cobre esse caso.
    last_gsc = _read(f"select client_id, max(date) date from gsc_daily where client_id in ({ids}) group by client_id")
    last_ga4 = _read(f"select client_id, max(date) date from ga4_daily where client_id in ({ids}) group by client_id")
    last_gsc = dict(zip(last_gsc.client_id, last_gsc.date))
    last_ga4 = dict(zip(last_ga4.client_id, last_ga4.date))

    def daily(df: pd.DataFrame, cid: int, col: str, end: date | None) -> pd.Series:
        if end is None:
            return pd.Series(dtype=float)
        idx = pd.Index([end - timedelta(days=i) for i in range(start_span(end), -1, -1)])
        part = df[df.client_id == cid].set_index("date")[col] if not df.empty else pd.Series(dtype=float)
        return part.reindex(idx, fill_value=0).astype(float)

    def start_span(end):
        return (end - start_for(end)).days

    rows = []
    for c in clients:
        cid, ecommerce = c["id"], c["type"] == "ecommerce"
        row = {"slug": c["slug"], "Cliente": c["name"], "tipo": c["type"]}
        changes = []
        if c["gsc_site"]:
            for metric, col in (("gsc_clicks", "clicks"), ("gsc_impressions", "impressions")):
                s = daily(gsc, cid, col, ends["gsc"])
                fresh = ends["gsc"] and last_gsc.get(cid) and last_gsc[cid] >= ends["gsc"]
                r = compare(s, ends["gsc"], first_gsc.get(cid)) if fresh else None
                if r:
                    changes.append((metric, r))
                    row[metric], row[f"{metric}_dp"], row[f"{metric}_db"] = r["cur"], r["d_prev"], r["d_base"]
            if ends["gsc"]:
                row["spark_clicks"] = daily(gsc, cid, "clicks", ends["gsc"]).tail(spark_days).tolist()
        if c["ga4_property_id"]:
            metrics_ga4 = [("ga4_sessions", "sessions")]
            metrics_ga4 += ([("ga4_transactions", "transactions"), ("ga4_revenue", "revenue")] if ecommerce
                            else [("ga4_key_events", "key_events")])
            for metric, col in metrics_ga4:
                s = daily(ga4, cid, col, ends["ga4"])
                fresh = ends["ga4"] and last_ga4.get(cid) and last_ga4[cid] >= ends["ga4"]
                r = compare(s, ends["ga4"], first_ga4.get(cid)) if fresh else None
                if r:
                    changes.append((metric, r))
                    row[metric], row[f"{metric}_dp"], row[f"{metric}_db"] = r["cur"], r["d_prev"], r["d_base"]
            if ends["ga4"]:
                row["spark_sessions"] = daily(ga4, cid, "sessions", ends["ga4"]).tail(spark_days).tolist()
        sev, worst, best, signal = severity(changes)
        icon, label, order = SEVERITY[sev]
        row.update({"severity": sev, "Semáforo": f"{icon} {label}", "sev_order": order,
                    "Pior variação": worst, "Melhor variação": best, "Principal sinal": signal,
                    "_changes": changes, "_client_id": cid})
        rows.append(row)

    df = pd.DataFrame(rows)
    num = [c for c in df.columns if c.startswith(("gsc_", "ga4_")) or c in ("Pior variação", "Melhor variação")]
    df[num] = df[num].apply(pd.to_numeric, errors="coerce")
    # Quedas primeiro (crítico, atenção; pior variação antes), depois estáveis, depois altas
    # (maior alta antes) e, no fim, volume baixo
    df["_key"] = [w if sev in ("critical", "attention", "normal") else (-b if sev == "positive" else 0)
                  for sev, w, b in zip(df["severity"], df["Pior variação"].fillna(0), df["Melhor variação"].fillna(0))]
    df = df.sort_values(["sev_order", "_key", "Cliente"]).drop(columns="_key").reset_index(drop=True)
    return df, meta


# ---------------------------------------------------------------- tela do cliente
def gsc_series(client_id: int, start: date, end: date) -> pd.DataFrame:
    return _read("select date, clicks, impressions, ctr, position from gsc_daily "
                 "where client_id = :c and date between :s and :e order by date", c=client_id, s=start, e=end)


def ga4_series(client_id: int, start: date, end: date) -> pd.DataFrame:
    return _read("select date, channel_group, sessions, engaged_sessions, users, key_events, transactions, revenue "
                 "from ga4_daily where client_id = :c and date between :s and :e order by date",
                 c=client_id, s=start, e=end)


def annotations(client_id: int, start: date, end: date) -> pd.DataFrame:
    return _read("select date, type, text from annotations where client_id = :c and date between :s and :e "
                 "order by date", c=client_id, s=start, e=end)


def data_range(client_id: int) -> dict:
    out = {}
    for t in ("gsc_daily", "ga4_daily"):
        r = _read(f"select min(date) a, max(date) b from {t} where client_id = :c", c=client_id)
        out[t] = (_as_date(r.a[0]), _as_date(r.b[0])) if not r.empty and r.a[0] is not None else (None, None)
    return out


def _detail_cutoff() -> date:
    import retention
    return retention.cutoff()


def item_totals(client_id: int, kind: str, start: date, end: date) -> tuple[pd.DataFrame, dict]:
    """Totais por página ('page') ou consulta ('query') no período.

    Usa o detalhe diário a partir do corte da retenção e, antes dele, o agregado semanal,
    contando só semanas inteiras dentro do período.
    """
    daily_t, weekly_t = f"gsc_{kind}_daily", f"gsc_{kind}_weekly"
    cut = _detail_cutoff()
    parts, info = [], {"daily": None, "weekly": None}
    d_start = max(start, cut)
    if d_start <= end:
        parts.append(_read(
            f"select {kind} item, sum(clicks) clicks, sum(impressions) impressions, "
            f"sum(position * impressions) pos_w from {daily_t} "
            f"where client_id = :c and date between :s and :e group by {kind}", c=client_id, s=d_start, e=end))
        info["daily"] = (d_start, end)
    if start < cut:
        limit = min(end, cut - timedelta(days=1))
        last_sunday = limit - timedelta(days=(limit.weekday() + 1) % 7)  # último domingo <= limit
        last_week = last_sunday - timedelta(days=6)
        first_week = start + timedelta(days=(7 - start.weekday()) % 7)  # primeira segunda-feira >= start
        if first_week <= last_week:
            parts.append(_read(
                f"select {kind} item, sum(clicks) clicks, sum(impressions) impressions, "
                f"sum(position * impressions) pos_w from {weekly_t} "
                f"where client_id = :c and week_start between :s and :e group by {kind}",
                c=client_id, s=first_week, e=last_week))
            info["weekly"] = (first_week, last_sunday)
    if not parts:
        return pd.DataFrame(columns=["item", "clicks", "impressions", "position"]), info
    df = pd.concat(parts).groupby("item", as_index=False).sum(numeric_only=True)
    df["position"] = df["pos_w"] / df["impressions"].where(df["impressions"] > 0)
    return df.drop(columns="pos_w"), info


def movers(client_id: int, kind: str, a: tuple[date, date], b: tuple[date, date], n: int):
    """Compara o período A (antes) com o B (depois). Retorna (ganhos, perdas, info_a, info_b)."""
    da, ia = item_totals(client_id, kind, *a)
    dbb, ib = item_totals(client_id, kind, *b)
    m = da.merge(dbb, on="item", how="outer", suffixes=("_a", "_b"))
    for col in ("clicks_a", "clicks_b", "impressions_a", "impressions_b"):
        m[col] = m[col].fillna(0)
    m["diff"] = m["clicks_b"] - m["clicks_a"]
    m["diff_pct"] = pd.to_numeric(pd.Series([pct(b_, a_) for b_, a_ in zip(m["clicks_b"], m["clicks_a"])],
                                             index=m.index), errors="coerce")
    for col in ("position_a", "position_b"):
        m[col] = pd.to_numeric(m[col], errors="coerce")
    cols = ["item", "clicks_a", "clicks_b", "diff", "diff_pct", "impressions_a", "impressions_b",
            "position_a", "position_b"]
    gains = m[m["diff"] > 0].sort_values("diff", ascending=False).head(n)[cols]
    losses = m[m["diff"] < 0].sort_values("diff").head(n)[cols]
    return gains, losses, ia, ib


def channel_breakdown(client_id: int, start: date, end: date) -> pd.DataFrame:
    """Sessões por canal no período e no período anterior de mesmo tamanho."""
    span = (end - start).days + 1
    p_start, p_end = start - timedelta(days=span), start - timedelta(days=1)
    cur = _read("select channel_group, sum(sessions) sessions, sum(transactions) transactions, "
                "sum(revenue) revenue from ga4_daily where client_id = :c and date between :s and :e "
                "group by channel_group", c=client_id, s=start, e=end)
    prev = _read("select channel_group, sum(sessions) sessions_prev from ga4_daily "
                 "where client_id = :c and date between :s and :e group by channel_group",
                 c=client_id, s=p_start, e=p_end)
    df = cur.merge(prev, on="channel_group", how="outer").fillna(0)
    total = df["sessions"].sum()
    df["share"] = df["sessions"] / total * 100 if total else 0
    df["d_prev"] = pd.to_numeric(pd.Series([pct(c, p) for c, p in zip(df["sessions"], df["sessions_prev"])],
                                           index=df.index), errors="coerce")
    return df.sort_values("sessions", ascending=False).reset_index(drop=True)


# ---------------------------------------------------------------- rotina diária
def friendly_error(msg: str) -> str:
    """Motivo em português para os erros mais comuns das APIs."""
    m = (msg or "").lower()
    if "refresherror" in m or "sem token" in m or "invalid_grant" in m:
        return r"Login do Google expirou ou foi revogado: rode src\auth.py para entrar de novo."
    if "403" in m or "permission" in m or "forbidden" in m:
        return "Sem permissão na propriedade: a conta logada perdeu o acesso ou a propriedade está errada."
    if "404" in m or "not found" in m:
        return "Propriedade ou site não encontrado: confira o ID/URL na tela Clientes."
    if "429" in m or "quota" in m or "resourceexhausted" in m:
        return "Limite de uso da API do Google atingido: tende a se resolver na próxima execução."
    if any(k in m for k in ("connection", "timeout", "timed out", "name resolution", "ssl")):
        return "Falha de conexão com a internet ou com o Google."
    if any(k in m for k in ("500", "502", "503", "504", "unavailable", "internal")):
        return "Instabilidade temporária no Google: tende a se resolver na próxima execução."
    return "Erro inesperado: veja o detalhe técnico e o log."


def daily_status() -> dict:
    """Última execução do run_daily e os erros de coleta/retenção dessa execução."""
    last = _read("select id, started_at, finished_at, status, details, error_message from collection_log "
                 "where source = 'daily' order by id desc limit 1")
    last_ok = _scalar("select max(finished_at) from collection_log where source = 'daily' and status = 'ok'")

    def local(v):
        if v is None or (isinstance(v, float) and v != v):
            return None
        dt = v if isinstance(v, datetime) else datetime.fromisoformat(str(v))
        return (dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt).astimezone()

    if last.empty:
        return {"ran": False}
    r = last.iloc[0]
    # Só os erros registrados enquanto esta rotina rodava: coletas disparadas pela tela (histórico de
    # cliente novo, por exemplo) depois do fim da rotina não contam como falha da rotina.
    finished = r["finished_at"]
    has_end = finished is not None and not (isinstance(finished, float) and finished != finished)
    errors = _read("select c.name client, l.source, l.error_message, l.started_at from collection_log l "
                   "left join clients c on c.id = l.client_id where l.status = 'error' "
                   "and l.source in ('gsc', 'ga4', 'retention') and l.id > :i"
                   + (" and l.started_at <= :f" if has_end else ""),
                   **({"i": int(r["id"]), "f": finished} if has_end else {"i": int(r["id"])}))
    errors["error_message"] = errors["error_message"].fillna("").str.split("\n").str[0].str.slice(0, 300)
    errors["reason"] = errors["error_message"].map(friendly_error)
    return {"ran": True, "started": local(r["started_at"]), "finished": local(r["finished_at"]),
            "status": r["status"], "details": r["details"], "error": r["error_message"],
            "last_ok": local(last_ok), "errors": errors}

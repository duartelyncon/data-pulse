"""Insights gerados por regra e texto-modelo (sem IA). Só clientes ativos.

Nunca afirmam causa: só descrevem fatos e números calculados. Limites e textos ficam em
config.yaml > insights. Um insight só é gerado quando há base suficiente; sem base, não sai nada.

    a) alerts   : prioriza os alertas abertos por severidade (visão geral e tela Alertas)
    b) balance  : contribuição de cada cliente para a variação total de cliques e de sessões
    c) changes  : páginas e consultas que mais ganharam/perderam (tela do cliente), em aritmética
    d) tracking : alertas de tracking em frase, citando anotação próxima do início como fato
"""
from __future__ import annotations

import re
from datetime import date, timedelta

import pandas as pd

import alerts
import db
import metrics
import portfolio
from config import settings


def cfg() -> dict:
    return settings().get("insights", {})


# ---------------------------------------------------------------- formatação pt-BR
def _num(v: float) -> str:
    return f"{v:,.0f}".replace(",", ".")


def _dec(v: float, d: int = 1) -> str:
    return f"{v:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _pct(v: float, d: int = 1) -> str:
    return ("+" if v > 0 else "") + _dec(v, d) + "%"


def _signed(v: float) -> str:
    return ("+" if v > 0 else "") + _num(v)


def _fmt(d: date, year: bool = True) -> str:
    return d.strftime("%d/%m/%Y" if year else "%d/%m")


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " e " + items[-1]


def _plural(n: int, pair: list[str]) -> str:
    return pair[0] if n == 1 else pair[1]


def _active_slugs() -> set[str]:
    return {c["slug"] for c in db.list_clients(status="active")}


def _open_alerts() -> pd.DataFrame:
    df = alerts.list_alerts()
    if df.empty:
        return df
    return df[(df["status"] == "open") & (df["review"] != "resolved") & df["slug"].isin(_active_slugs())]


# ---------------------------------------------------------------- dados extraídos do texto do alerta
_DATE = r"(\d{2}/\d{2}/\d{4})"


def _parse_date(s: str) -> date:
    d, m, y = map(int, s.split("/"))
    return date(y, m, d)


def alert_facts(a: dict) -> dict:
    """Números do alerta: campos gravados + o que está escrito no texto (que é gerado pelo alerts.py)."""
    t = a.get("text") or ""
    f = {"atual": a.get("current_value"), "referencia": a.get("reference_value"), "variacao": a.get("change_pct"),
         "metrica": metrics.METRIC_LABELS.get(a.get("metric"), a.get("metric"))}
    m = re.search(rf"{_DATE} a {_DATE}", t)
    if m:
        f["inicio"], f["fim"] = _parse_date(m.group(1)), _parse_date(m.group(2))
    typ = a.get("type")
    if typ == "tracking_zero_transactions":
        m = re.match(r"(\d+) dia", t)
        f["dias"] = int(m.group(1)) if m else None
    elif typ == "tracking_ga4_missing_day":
        f["dias"] = int(a.get("current_value") or 0)
        f["datas_lista"] = [_parse_date(x) for x in re.findall(_DATE, t.split("(período")[0])]
    elif typ == "tracking_gsc_stale":
        f["dias"] = int(a.get("current_value") or 0)
        m = re.search(rf"desde {_DATE}", t)
        f["desde"] = _parse_date(m.group(1)) if m else None
    elif typ == "tracking_conversion_drop":
        m = re.search(r"sessões variaram ([+-]?[\d.,]+)%", t)
        f["variacao_sessoes"] = float(m.group(1).replace(".", "").replace(",", ".")) if m else None
    return f


def short_reason(a: dict) -> str:
    """Motivo curto do alerta para a frase de prioridade."""
    tpl = cfg().get("alerts", {}).get("reasons", {})
    f = alert_facts(a)
    typ = a.get("type")
    vals = {"metrica": f["metrica"], "variacao": _pct(f["variacao"], 0) if f["variacao"] is not None else "",
            "atual": _dec(f["atual"]) if f["atual"] is not None else "?", "dias": f.get("dias") or "?"}
    template = tpl.get(typ) or tpl.get("default", "{metrica}")
    return template.format(**vals).strip()


# ---------------------------------------------------------------- (a) alertas
def alerts_insight() -> dict | None:
    c = cfg().get("alerts", {})
    df = _open_alerts()
    if df.empty:
        return None
    for sev, key, tone in (("critical", "critical", "error"), ("attention", "attention", "warning")):
        part = df[df["severity"] == sev].sort_values("last_seen", ascending=False)
        if part.empty:
            continue
        n = int(len(part))
        # um motivo por cliente (o primeiro alerta de cada um, na ordem da lista de alertas)
        per_client = []
        for slug, g in part.groupby("slug", sort=False):
            per_client.append((g.iloc[0]["client"], short_reason(g.iloc[0].to_dict())))
        maxn = int(c.get("max_clients", 3))
        names = [f"{name} ({why})" for name, why in per_client[:maxn]]
        if len(per_client) > maxn:
            names.append(c.get("more_clients", "mais {n}").format(n=len(per_client) - maxn))
        tpl = c.get(key, {})
        count_txt = _plural(n, tpl.get("count", ["{n} alerta", "{n} alertas"])).format(n=n)
        text = tpl.get("template", "{contagem} em {lista}.").format(contagem=count_txt, lista=_join(names))
        return {"id": "alerts", "kind": "alerts", "tone": tone, "pill": tpl.get("pill", "Alertas"),
                "icon": "error" if sev == "critical" else "warning", "text": text, "highlight": count_txt,
                "meta": f"{len(df)} alerta(s) aberto(s) sem revisão final"}
    return None


# ---------------------------------------------------------------- (b) saldo da carteira
def balance_insights(period: str = "28d") -> list[dict]:
    c = cfg().get("balance", {})
    days = portfolio.PERIODS.get(period, 28)
    ch = portfolio.per_client_changes(days)
    rows = pd.DataFrame(ch["rows"])
    out = []
    if rows.empty:
        return out
    verbs = c.get("verbs", {})
    for metric in c.get("metrics", ["gsc_clicks", "ga4_sessions"]):
        sub = rows[(rows.metric == metric) & rows.comparable]
        prev_total, cur_total = float(sub["prev"].sum()), float(sub["cur"].sum())
        if len(sub) < int(c.get("min_clients", 3)) or prev_total < float(c.get("min_previous", {}).get(metric, 0)):
            continue
        total_change = cur_total - prev_total
        sub = sub.assign(pp=(sub["cur"] - sub["prev"]) / prev_total * 100)
        maxn = int(c.get("max_names", 3))
        min_pp = float(c.get("min_contribution_pp", 0.1))
        pos = sub[sub.pp >= min_pp].sort_values("pp", ascending=False).head(maxn)
        neg = sub[sub.pp <= -min_pp].sort_values("pp").head(maxn)
        if pos.empty and neg.empty:
            continue
        units = c.get("units", {}).get(metric, ["", ""])
        fmt_list = lambda d: _join([f"{r['name']} ({_signed(r['cur'] - r['prev'])} {_plural(int(abs(r['cur'] - r['prev'])), units)})".replace(" )", ")")
                                    for _, r in d.iterrows()])
        total_pct = metrics.pct(cur_total, prev_total)
        up = total_change >= 0
        key = "up" if up else "down"
        if up and neg.empty:
            key = "up_no_down"
        if not up and pos.empty:
            key = "down_no_up"
        tpl = c.get("templates", {}).get(key, "{metrica} {variacao}: {positivos}; {negativos}.")
        v_pos = _plural(len(pos), verbs.get("sustain" if up else "offset", ["sustentou", "sustentaram"]))
        v_neg = _plural(len(neg), verbs.get("pull", ["puxou", "puxaram"]))
        var_txt = _pct(total_pct)
        text = tpl.format(metrica=c.get("labels", {}).get(metric, metrics.METRIC_LABELS.get(metric, metric)),
                          variacao=var_txt, periodo=c.get("period_labels", {}).get(period, period),
                          positivos=fmt_list(pos), negativos=fmt_list(neg), verbo_pos=v_pos, verbo_neg=v_neg)
        # versão estruturada para a tela: título curto + listas de contribuintes
        metric_label = c.get("labels", {}).get(metric, metrics.METRIC_LABELS.get(metric, metric))
        gl = c.get("group_labels", {})
        items = lambda d: [{"name": r["name"], "value": _signed(r["cur"] - r["prev"]), "delta": r["cur"] - r["prev"]}
                           for _, r in d.iterrows()]
        g_pos = {"label": gl.get("sustain" if up else "offset", "Sustentaram o saldo" if up else "Compensaram em parte"),
                 "tone": "success", "items": items(pos)}
        g_neg = {"label": gl.get("pull", "Puxaram para baixo"), "tone": "error", "items": items(neg)}
        groups = [g for g in ([g_pos, g_neg] if up else [g_neg, g_pos]) if g["items"]]
        headline = c.get("headline", "{metrica} {variacao} em {periodo}").format(
            metrica=metric_label, variacao=var_txt, periodo=c.get("period_labels", {}).get(period, period))
        out.append({"id": f"balance_{metric}", "kind": "balance", "tone": "success" if up else "error",
                    "pill": c.get("pill", "Saldo da carteira"), "icon": "trending_up" if up else "trending_down",
                    "text": text, "highlight": var_txt, "headline": headline, "groups": groups,
                    "unit": units[1] if len(units) > 1 else "",
                    "meta": f"{len(sub)} clientes comparáveis · {_signed(total_change)} {_plural(int(abs(total_change)), units)} no total"})
    return out


# ---------------------------------------------------------------- (c) o que mudou (cliente)
def changes_insight(client_id: int, a: tuple[date, date], b: tuple[date, date]) -> dict | None:
    c = cfg().get("changes", {})
    n = int(c.get("top_n", 5))
    labels = c.get("labels", {"page": ["página", "páginas"], "query": ["consulta", "consultas"]})
    sentences, data = [], {}
    for kind in ("page", "query"):
        gains, losses, ia, ib = metrics.movers(client_id, kind, a, b, n)
        if ia["daily"] is None and ia["weekly"] is None or ib["daily"] is None and ib["weekly"] is None:
            continue
        g, l = float(gains["diff"].sum()), float(losses["diff"].sum())
        if gains.empty and losses.empty:
            continue
        data[kind] = {"gains": len(gains), "gain": g, "losses": len(losses), "loss": l}
        tpl = c.get("template", "{ng} {itens_g} que mais ganharam somaram {ganho} cliques; {np} que mais perderam, {perda}.")
        if gains.empty:
            tpl = c.get("template_only_losses", tpl)
        elif losses.empty:
            tpl = c.get("template_only_gains", tpl)
        sentences.append(tpl.format(
            ng=len(gains), np=len(losses), itens_g=_plural(len(gains), labels[kind]),
            itens_p=_plural(len(losses), labels[kind]), artigo_g=_plural(len(gains), ["a", "as"]),
            artigo_p=_plural(len(losses), ["a", "as"]), ganho=_signed(g), perda=_signed(l), saldo=_signed(g + l)))
    if not sentences:
        return None
    return {"id": "changes", "kind": "changes", "tone": "info", "pill": c.get("pill", "O que mudou"),
            "text": " ".join(sentences), "data": data, "a": a, "b": b}


# ---------------------------------------------------------------- (d) tracking em frase
def _unassigned_start(client_id: int, end: date, limit_pct: float, lookback: int) -> date | None:
    """Primeiro dia da sequência atual de semanas (blocos de 7 dias até `end`) com Unassigned >= limite."""
    df = alerts._ga4_all_channels([client_id], end - timedelta(days=lookback), end)
    if df.empty:
        return None
    d = df.set_index("date").sort_index()
    start = None
    block_end = end
    while block_end - timedelta(days=6) >= d.index.min():
        bs = block_end - timedelta(days=6)
        blk = d[(d.index >= bs) & (d.index <= block_end)]
        tot = float(blk["sessions"].sum())
        if not tot or float(blk["unassigned"].sum()) / tot * 100 < limit_pct:
            break
        start = bs
        block_end = bs - timedelta(days=1)
    if start is None:
        return None
    # refina: a partir do último dia do bloco inicial, volta dia a dia enquanto cada dia está acima do
    # limite; o início é o primeiro dia dessa sequência contínua (um pico isolado antes não conta)
    day, first = start + timedelta(days=6), None
    while day in d.index:
        r = d.loc[day]
        if not r["sessions"] or r["unassigned"] / r["sessions"] * 100 < limit_pct:
            break
        first = day
        day -= timedelta(days=1)
    return first or start


def tracking_insights(slug: str | None = None) -> list[dict]:
    c = cfg().get("tracking", {})
    tpl = c.get("templates", {})
    df = _open_alerts()
    if df.empty:
        return []
    df = df[df["type"].str.startswith("tracking_")]
    if slug:
        df = df[df["slug"] == slug]
    df = df.assign(_o=df["severity"].map(alerts.SEVERITY_ORDER)).sort_values(["_o", "client"])
    tcfg = settings().get("tracking", {})
    window = int(c.get("annotation_window_days", 3))
    st = c.get("structured", {})
    heads, lab = st.get("headlines", {}), st.get("labels", {})
    out = []
    ends = metrics.complete_dates()
    for _, r in df.iterrows():
        a = r.to_dict()
        f = alert_facts(a)
        typ = a["type"]
        start = None
        vals = {"metrica": f["metrica"]}
        if typ == "tracking_unassigned":
            if f["atual"] is None:
                continue
            vals.update(atual=_dec(f["atual"]), referencia=_dec(f["referencia"]) if f["referencia"] is not None else None)
            key = "tracking_unassigned" if f["referencia"] is not None else "tracking_unassigned_no_ref"
            text = tpl.get(key, "").format(**vals, periodo=f"{_fmt(f['inicio'], False)} a {_fmt(f['fim'], False)}" if f.get("inicio") else "")
            limit = float(tcfg.get("unassigned_max_pct", 10))
            if f["atual"] >= limit and ends["ga4"]:
                start = _unassigned_start(int(a["client_id"]), ends["ga4"], limit, int(c.get("unassigned_lookback_days", 400)))
                if start:
                    text += tpl.get("unassigned_since", "").format(limite=_dec(limit, 0), inicio=_fmt(start))
            if start is None:
                start = f.get("inicio")
            highlight = f"{vals['atual']}%"
            headline = heads.get(typ, "").format(**vals)
            facts = []
            if f["referencia"] is not None:
                facts.append([lab.get("reference", ""), f"{vals['referencia']}%"])
            if f.get("inicio"):
                facts.append([lab.get("week", ""), f"{_fmt(f['inicio'], False)} a {_fmt(f['fim'], False)}"])
            if f["atual"] >= limit and start and start != f.get("inicio"):
                facts.append([lab.get("since", "").format(limite=_dec(limit, 0)), _fmt(start)])
        elif typ == "tracking_zero_transactions" and f.get("dias") and f.get("inicio"):
            text = tpl.get(typ, "").format(dias=f["dias"], periodo=f"{_fmt(f['inicio'], False)} a {_fmt(f['fim'], False)}")
            start, highlight = f["inicio"], f"{f['dias']} dias"
            headline = heads.get(typ, "").format(dias=f["dias"])
            facts = [[lab.get("period", ""), f"{_fmt(f['inicio'], False)} a {_fmt(f['fim'], False)}"],
                     [lab.get("sessions", ""), lab.get("sessions_normal", "")]]
        elif typ == "tracking_conversion_drop" and f["variacao"] is not None:
            text = tpl.get(typ, "").format(conversoes=f["metrica"], variacao=_pct(f["variacao"]),
                                           variacao_sessoes=_pct(f["variacao_sessoes"]) if f.get("variacao_sessoes") is not None else "?")
            start, highlight = f.get("inicio"), _pct(f["variacao"])
            headline = heads.get(typ, "").format(conversoes=f["metrica"], variacao=_pct(f["variacao"]))
            facts = [[lab.get("sessions_var", ""), _pct(f["variacao_sessoes"]) if f.get("variacao_sessoes") is not None else "?"],
                     [lab.get("comparison", ""), lab.get("comparison_base", "")]]
        elif typ == "tracking_ga4_missing_day" and f.get("datas_lista"):
            dl = f["datas_lista"]
            text = tpl.get(typ, "").format(dias=f["dias"], datas=_join([_fmt(x, False) for x in dl[:6]]) + ("…" if len(dl) > 6 else ""))
            start, highlight = min(dl), f"{f['dias']} dia"
            headline = heads.get(typ, "").format(dias=f["dias"])
            facts = [[lab.get("dates", ""), _join([_fmt(x, False) for x in dl[:6]]) + ("…" if len(dl) > 6 else "")]]
        elif typ == "tracking_gsc_stale" and f.get("desde"):
            text = tpl.get(typ, "").format(desde=_fmt(f["desde"]), dias=f["dias"])
            start, highlight = f["desde"] + timedelta(days=1), f"{f['dias']} dias"
            headline = heads.get(typ, "").format(dias=f["dias"])
            facts = [[lab.get("last_data", ""), _fmt(f["desde"])]]
        else:
            continue
        note = None
        if start:
            notes = db.list_annotations(int(a["client_id"]))
            near = [n for n in notes if abs((metrics._as_date(n["date"]) - start).days) <= window]
            if near:
                n = min(near, key=lambda x: abs((metrics._as_date(x["date"]) - start).days))
                note = {"date": metrics._as_date(n["date"]), "type": n["type"], "text": n["text"]}
                text += tpl.get("annotation", "").format(data=_fmt(note["date"]), texto=n["text"], tipo=n["type"])
                facts.append([lab.get("annotation", ""), f"{_fmt(note['date'])} · \"{n['text']}\" ({n['type']})"])
        out.append({"id": f"tracking_{a['id']}", "kind": "tracking", "alert_id": int(a["id"]), "slug": a["slug"],
                    "client": a["client"], "tone": "error" if a["severity"] == "critical" else "warning",
                    "icon": "warning", "pill": c.get("pill", "Tracking"),
                    "text": (text if slug else f"{a['client']}: {text}"), "highlight": highlight,
                    "start": start, "annotation": note, "headline": headline,
                    "facts": [{"label": l, "value": v} for l, v in facts]})
    return out


# ---------------------------------------------------------------- conjuntos por tela
def overview_insights(period: str = "28d") -> list[dict]:
    items = []
    a = alerts_insight()
    if a:
        items.append(a)
    items += balance_insights(period)
    return items


def alerts_page_insights() -> list[dict]:
    items = []
    a = alerts_insight()
    if a:
        items.append(a)
    items += tracking_insights()
    return items[: int(cfg().get("carousel_max", 3))]

"""Coleta GA4 + Search Console e grava no banco (idempotente).

    python src/collect.py                          # incremental (padrão --days 7)
    python src/collect.py --days 7                 # últimos 7 dias + preenche o que faltar
    python src/collect.py --backfill 90            # força recoleta dos últimos 90 dias
    python src/collect.py --client loja-exemplo --backfill 90
    python src/collect.py --source gsc             # só uma fonte
    python src/collect.py --full-history           # GSC 16 meses + GA4 desde collection.ga4_earliest_date

Janela de cada cliente/fonte: começa no mais antigo entre (hoje - days) e
(última data no banco - dias de reprocessamento). Cliente sem dado nenhum recebe
o backfill inicial do config.yaml. Assim, dias perdidos com o PC desligado são
preenchidos na próxima execução.
"""
from __future__ import annotations

import argparse
import sys
import time
import traceback
from datetime import date, datetime, timedelta

from google.api_core import exceptions as gexc
from googleapiclient.errors import HttpError

import db
from auth import ga4_data_client, get_credentials, gsc_service
from config import settings

CFG = settings().get("collection", {})
PAUSE = float(CFG.get("pause_seconds", 0.2))
GSC_RETENTION_MONTHS = 16  # retenção do Search Console
PROGRESS_EVERY_DAYS = 30


def log(msg: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def months_ago(d: date, months: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 - months, 12)
    m += 1
    for day in (d.day, 30, 29, 28):  # ajusta fim de mês
        try:
            return date(y, m, day)
        except ValueError:
            continue
    raise ValueError(d)


def gsc_earliest() -> date:
    return months_ago(date.today(), GSC_RETENTION_MONTHS)


def ga4_earliest() -> date:
    return date.fromisoformat(str(CFG.get("ga4_earliest_date", "2015-08-14")))


# ---------------------------------------------------------------- retry
def _is_retryable(exc: Exception) -> bool:
    if isinstance(exc, HttpError):
        return exc.resp.status in (429, 500, 502, 503, 504)
    return isinstance(exc, (gexc.TooManyRequests, gexc.ResourceExhausted, gexc.InternalServerError,
                            gexc.BadGateway, gexc.ServiceUnavailable, gexc.GatewayTimeout))


def with_retry(fn, *args, **kwargs):
    retries = int(CFG.get("max_retries", 5))
    base = float(CFG.get("retry_base_seconds", 2))
    for attempt in range(retries + 1):
        try:
            result = fn(*args, **kwargs)
            time.sleep(PAUSE)
            return result
        except Exception as exc:  # noqa: BLE001
            if attempt >= retries or not _is_retryable(exc):
                raise
            wait = base * (2 ** attempt)
            print(f"    erro temporário ({type(exc).__name__}), nova tentativa em {wait:.0f}s")
            time.sleep(wait)


def daterange(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


# ---------------------------------------------------------------- GSC
def _gsc_query(service, site: str, body: dict) -> list[dict]:
    """searchanalytics.query com paginação (rowLimit 25000 + startRow)."""
    rows, start_row = [], 0
    page_size = min(int(body.get("rowLimit", 25000)), 25000)
    limit_total = body.get("rowLimit")
    while True:
        req = dict(body, rowLimit=page_size, startRow=start_row)
        resp = with_retry(service.searchanalytics().query(siteUrl=site, body=req).execute)
        batch = resp.get("rows", [])
        rows.extend(batch)
        if len(batch) < page_size or (limit_total and len(rows) >= limit_total):
            break
        start_row += page_size
    return rows[:limit_total] if limit_total else rows


def _metrics(r: dict) -> dict:
    return {"clicks": int(r.get("clicks", 0)), "impressions": int(r.get("impressions", 0)),
            "ctr": r.get("ctr"), "position": r.get("position")}


def collect_gsc(service, client: dict, start: date, end: date) -> int:
    site, cid = client["gsc_site"], client["id"]
    base = {"startDate": start.isoformat(), "endDate": end.isoformat(), "type": "web"}

    totals = _gsc_query(service, site, dict(base, dimensions=["date"]))
    n = db.upsert(db.gsc_daily, [
        {"client_id": cid, "date": date.fromisoformat(r["keys"][0]), **_metrics(r)} for r in totals])

    # Top N por dia: uma consulta por dia garante o top N de cada dia
    top_pages = int(CFG.get("gsc_top_pages", 500))
    top_queries = int(CFG.get("gsc_top_queries", 500))
    days_with_data = sorted(date.fromisoformat(r["keys"][0]) for r in totals)
    log(f"      GSC totais: {len(totals)} dias com dado; top páginas/consultas dia a dia...")
    for i, day in enumerate(days_with_data, 1):
        if i % PROGRESS_EVERY_DAYS == 0:
            log(f"      GSC {day} ({i}/{len(days_with_data)} dias, {n} linhas)")
        one_day = {"startDate": day.isoformat(), "endDate": day.isoformat(), "type": "web"}
        pages = _gsc_query(service, site, dict(one_day, dimensions=["page"], rowLimit=top_pages))
        n += db.replace_days(db.gsc_page_daily, cid, [day], [
            {"client_id": cid, "date": day, "page": r["keys"][0], **_metrics(r)} for r in pages])
        queries = _gsc_query(service, site, dict(one_day, dimensions=["query"], rowLimit=top_queries))
        n += db.replace_days(db.gsc_query_daily, cid, [day], [
            {"client_id": cid, "date": day, "query": r["keys"][0], **_metrics(r)} for r in queries])
    return n


# ---------------------------------------------------------------- GA4
GA4_METRICS = ["sessions", "engagedSessions", "totalUsers", "keyEvents", "transactions", "purchaseRevenue"]


def collect_ga4(client_api, client: dict, start: date, end: date) -> int:
    from google.analytics.data_v1beta.types import DateRange, Dimension, Metric, RunReportRequest

    rows, offset, page_size = [], 0, 100000
    while True:
        req = RunReportRequest(
            property=f"properties/{client['ga4_property_id']}",
            date_ranges=[DateRange(start_date=start.isoformat(), end_date=end.isoformat())],
            dimensions=[Dimension(name="date"), Dimension(name="sessionDefaultChannelGroup")],
            metrics=[Metric(name=m) for m in GA4_METRICS],
            limit=page_size, offset=offset, keep_empty_rows=False,
        )
        resp = with_retry(client_api.run_report, req)
        for r in resp.rows:
            d = r.dimension_values[0].value  # YYYYMMDD
            v = [m.value for m in r.metric_values]
            rows.append({
                "client_id": client["id"],
                "date": date(int(d[:4]), int(d[4:6]), int(d[6:])),
                "channel_group": r.dimension_values[1].value or "(not set)",
                "sessions": int(float(v[0] or 0)), "engaged_sessions": int(float(v[1] or 0)),
                "users": int(float(v[2] or 0)), "key_events": float(v[3] or 0),
                "transactions": int(float(v[4] or 0)), "revenue": float(v[5] or 0),
            })
        offset += page_size
        if offset >= resp.row_count:
            break
    # Substitui os dias da janela: canais que sumiram num reprocessamento não ficam como sobra
    return db.replace_range(db.ga4_daily, client["id"], start, end, rows)


# ---------------------------------------------------------------- janela
def compute_window(table, client_id: int, source: str, days: int, backfill: int | None,
                   full_history: bool = False) -> tuple[date, date]:
    end = date.today() - timedelta(days=1)
    if full_history:
        start = gsc_earliest() if source == "gsc" else ga4_earliest()
    elif backfill:
        start = date.today() - timedelta(days=backfill)
    else:
        last = db.max_date(table, client_id)
        if last is None:
            start = date.today() - timedelta(days=int(CFG.get("initial_backfill_days", 90)))
        else:
            reprocess = int(CFG.get("reprocess_days", {}).get(source, 3))
            start = min(date.today() - timedelta(days=days), last - timedelta(days=reprocess - 1))
    if source == "gsc":
        start = max(start, gsc_earliest())
    else:
        start = max(start, ga4_earliest())
    return start, end


def run(args) -> int:
    db.init_db()
    clients = db.list_clients(slugs=args.client) if args.client else db.list_clients(status="active")
    if args.client:
        missing = set(args.client) - {c["slug"] for c in clients}
        if missing:
            print(f"Cliente(s) não encontrado(s) no banco: {', '.join(sorted(missing))}")
        for c in clients:
            if c["status"] == "pending":
                print(f"{c['name']}: pendente ({db.reason_text(c['pending_reason'])}), não será coletado.")
            elif c["status"] == "inactive":
                print(f"{c['name']}: inativo, não será coletado. Reative o cliente para coletar.")
        clients = [c for c in clients if c["status"] == "active"]
    if not clients:
        print("Nenhum cliente ativo para coletar.")
        return 1

    creds = get_credentials(interactive=False)
    gsc = gsc_service(creds) if args.source in ("all", "gsc") else None
    ga4 = ga4_data_client(creds) if args.source in ("all", "ga4") else None
    errors = 0

    for idx, client in enumerate(clients, 1):
        print()
        log(f"== [{idx}/{len(clients)}] {client['name']} ({client['slug']})")
        jobs = []
        if gsc and client["gsc_site"]:
            jobs.append(("gsc", db.gsc_daily, lambda c, s, e: collect_gsc(gsc, c, s, e)))
        if ga4 and client["ga4_property_id"]:
            jobs.append(("ga4", db.ga4_daily, lambda c, s, e: collect_ga4(ga4, c, s, e)))
        if not jobs:
            print("   sem GA4/GSC configurado, pulando")
            continue

        for source, table, fn in jobs:
            start, end = compute_window(table, client["id"], source, args.days, args.backfill,
                                        args.full_history)
            log(f"   {source.upper()}: {start} a {end}")
            log_id = db.log_start(client["id"], source, start, end)
            t0 = time.time()
            try:
                n = fn(client, start, end)
                db.log_finish(log_id, "ok", rows=n)
                log(f"   {source.upper()} ok: {n} linhas ({time.time() - t0:.0f}s)")
            except Exception as exc:  # um cliente com erro não derruba os outros
                errors += 1
                msg = f"{type(exc).__name__}: {exc}"
                db.log_finish(log_id, "error", error=msg[:4000] + "\n" + traceback.format_exc()[-4000:])
                log(f"   {source.upper()} ERRO: {msg[:300]}")

    print()
    log(f"Coleta concluída: {len(clients)} clientes, {errors} erro(s).")
    # O run_daily.py roda a retenção como etapa própria (no_retention=True)
    if settings().get("retention", {}).get("enabled") and not args.client and not getattr(args, "no_retention", False):
        import retention
        if not retention.run_all():
            errors += 1
    return 1 if errors else 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--days", type=int, default=7, help="dias recentes a garantir (padrão 7)")
    parser.add_argument("--backfill", type=int, help="força a recoleta dos últimos N dias")
    parser.add_argument("--full-history", action="store_true",
                        help="histórico completo: GSC 16 meses, GA4 desde collection.ga4_earliest_date")
    parser.add_argument("--client", action="append", help="slug do cliente (pode repetir)")
    parser.add_argument("--source", choices=["all", "ga4", "gsc"], default="all")
    sys.exit(run(parser.parse_args()))


if __name__ == "__main__":
    main()
